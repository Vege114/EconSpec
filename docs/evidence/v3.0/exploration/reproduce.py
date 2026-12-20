"""Replay the registered exploration using stdlib, or solve it with EconSpec 2.6.0.

python3 -I reproduce.py                       # check the saved search and tables
python3 -I reproduce.py --solve NEW_DIRECTORY # solve interior points from scratch
"""
import argparse
import copy
import csv
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from hashlib import sha256
from importlib.metadata import version
import io
from itertools import product
import json
from math import fsum, isfinite
from pathlib import Path
import zipfile

BASE = Path(__file__).resolve().parent
CASES = ('low_base', 'low_policy', 'high_base', 'high_policy')
LEVELS = ('low', 'high')
REFS = {D('2.40'): 'g2', D('3.60'): 'g0'}
LIMIT = 32
WIDTH = D('0.00625')
EPS = 1e-5
TOL = 1e-8
FLOW = ('qo', 'qi', 'eo', 'ei')
MOMENTS = ('riders', 'out', 'back', 'peak_empty_in', 'qo', 'qi', 'peak_qo', 'peak_qi')
ARCHIVE = 'evidence.zip'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def digest(payload):
    return sha256(payload).hexdigest()


def table(rows):
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, list(dict.fromkeys(k for row in rows for k in row)),
                            lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def label(x):
    return format(x, '.5f').rstrip('0').ljust(4, '0')


def sign(delta):
    return '+' if delta > EPS else '-' if delta < -EPS else '?'


def transition(case):
    half = ['0', '1/2', '1/2']
    return [half] * 3 if case.startswith('low') else [
        half, ['0', '7/8', '1/8'], ['0', '1/8', '7/8']]


def model_at(template, x, case, attempt=1):
    model = copy.deepcopy(template)
    model['parameters']['high']['value'] = label(x)
    model['parameters']['subsidy']['value'] = '0.22' if case.endswith('policy') else '0'
    model['process']['transition'] = transition(case)
    # Retry only a failed check or solve. No model equation or parameter changes.
    if attempt > 1:
        guess = ('0.1', '0.02') if attempt == 2 else ('0.2', '0.01')
        for v in model['variables']:
            if v['id'] in FLOW:
                v['initial'] = guess[0] if v['id'][0] == 'q' else guess[1]
    return model


def compact_compile(compiled, model):
    require(compiled['model'] == model, 'compiled declaration changed')
    # Keep every node and timing. The full expressions regenerate from the declaration.
    return {**{k: compiled[k] for k in ('histories', 'diagnostics', 'states', 'terminal_payoffs')},
            'equations_sha256': digest(encode(compiled['equations'])),
            'equations': [[e['node'], e['id'], e['timing']] for e in compiled['equations']]}


def audit(model, comp, sol, verify):
    """Reconstruct all probabilities, original constraints, current-value KKT, and WTP."""
    check = sol['checks']
    require(sol['status'] == 'candidate' and sol['converged'] and check['valid'], 'candidate')
    require(verify == check, 'fresh verify_dynamic differs from the saved checks')
    require(check['tolerance'] == TOL and 0 <= check['residual'] <= TOL and
            max(map(abs, check['residuals'].values())) <= TOL, 'engine residual')
    params = {k: float(v['value']) for k, v in model['parameters'].items()}
    require({k: v for k, v in params.items() if k not in ('high', 'subsidy')} ==
            dict(fleet=1, low=1.2, back=1.4, slopeout=2.4, slopein=2, loaded=.48,
                 empty=.32, kappa=.4, beta=1), 'common parameters')
    require(model['periods'] == 5 and model['series']['run'] == [0, 1, 1, 1, 1] and
            model['process']['initial'] == 0 and model['process']['values']['peak'] == [0, 1, 0]
            and float(model['states']['x']['initial']) == .55, 'initial state or horizon')
    require(all(a['terminal'] == '0' and a['discount'] == 'beta' for a in model['agents']) and
            all(t['expression'] == '0' and t['discount'] == 1 for t in comp['terminal_payoffs']),
            'terminal value')
    history = {h['id']: h for h in comp['histories']}
    nodes = {n['id']: n for n in sol['candidate']['nodes']}
    require(len(comp['histories']) == len(sol['candidate']['nodes']) == 31 and
            nodes.keys() == history.keys() == set(range(31)), 'history set')
    timing = {(i, eq): t for i, eq, t in comp['equations']}
    require(len(timing) == len(comp['equations']) == 713, 'compiled equation count')
    probs, rows = {}, []
    mass, peak_mass = [F(0)] * 5, [F(0)] * 5
    matrix = [[F(t) for t in row] for row in model['process']['transition']]
    require(all(sum(row) == 1 for row in matrix), 'transition rows')
    for i in range(31):
        h, n = history[i], nodes[i]
        t = (i + 1).bit_length() - 1
        parent = (i - 1) // 2 if i else None
        shock = 1 if i % 2 else (2 if i else 0)
        peak = int(shock == 1)
        run = int(i != 0)
        children = [2 * i + 1, 2 * i + 2] if t < 4 else []
        require(timing[i, 'stationarity.operator.next_x'] ==
                ('conditional_expectation' if children else 'terminal'), 'Euler timing')
        require(all(timing[i, 'stationarity.operator.'+k] == 'within_period' for k in FLOW)
                and timing[i, 'operator.balance'] == timing[i, 'riders.surplus'] == 'equality',
                'quantity or accounting timing')
        require((h['parent'], h['shock'], h['period'], h['children'], h['exogenous']) ==
                (parent, shock, t, children, {'peak': peak, 'run': run}), 'tree or timing')
        prob = matrix[history[parent]['shock']][shock] if i else F(1)
        require(F(h['conditional_probability']) == prob > 0, 'edge probability')
        probs[i] = prob * (probs[parent] if i else 1)
        mass[t] += probs[i]
        peak_mass[t] += peak * probs[i]
        x = n['states']['x']
        v = n['values']
        require(x == (nodes[parent]['values']['next_x'] if i else .55), 'inheritance')
        if t == 1:
            require(abs(x - .55) <= TOL and x == nodes[1]['states']['x'], 'opening fleet')
        q, r, e, f = (v[k] for k in FLOW)
        a, b, s = params['high'] if peak else 1.2, 1.4, params['subsidy']
        po, pi = a - 2.4*q, b - 2*r
        # Independently integrate each inverse demand, subtract actual ticket payments.
        gross_o, gross_i = a*q - 2.4*q*q/2, b*r - 2*r*r/2
        out = run * (gross_o - v['po']*q)
        back = run * (gross_i - v['pi']*r)
        pay = run * peak * s * f
        revenue = (po-.48)*q + (pi-.48)*r
        cost = .32*(e+f) + .4*(e*e+f*f)/2 - s*peak*f
        slack = {**{k+'_nonnegative': v[k] for k in FLOW}, 'station': x-q-e,
                 'attraction': 1-x-r-f, 'outfare': po, 'infare': pi}
        mu = {k[len('mu_operator_'):]: v0 for k, v0 in n['multipliers'].items()
              if k.startswith('mu_operator_')}
        raw_errors = [v['next_x'] - x - run*(r+f-q-e), v['po'] - run*po, v['pi'] - run*pi,
                      v['paid'] - pay, v['receipts'] - revenue, v['cost'] - cost,
                      min(0, x, 1-x, v['next_x'], 1-v['next_x'], *slack.values())]
        if not i:
            raw_errors += [q, r, e, f, v['receipts'], v['cost'], v['cs']]
        if not children:
            raw_errors += [e, f]
        cs_errors = [out - run*2.4*q*q/2, back - run*2*r*r/2, out + back - v['cs']]
        dual_errors = [min(mu[k], z) for k, z in slack.items()]
        dual_errors.extend(mu[k]*z for k, z in slack.items())
        z, y, w = mu['balance'], mu['netreceipts'], mu['netcost']
        future = []
        for j in children:
            m = nodes[j]['multipliers']
            future.append(float(matrix[shock][history[j]['shock']]) *
                          (m['mu_operator_station'] - m['mu_operator_attraction'] +
                           m['mu_operator_balance']))
        stationarity = [
            -2*(1-run)*q + mu['qo_nonnegative'] - mu['station'] - 2.4*mu['outfare']
            - run*z + y*(a-4.8*q-.48),
            -2*(1-run)*r + mu['qi_nonnegative'] - mu['attraction'] - 2*mu['infare']
            + run*z + y*(b-4*r-.48),
            -2*(1-run)*e + mu['eo_nonnegative'] - mu['station'] - run*z + w*(.32+.4*e),
            -2*(1-run)*f + mu['ei_nonnegative'] - mu['attraction'] + run*z + w*(.32+.4*f-s*peak),
            fsum(future)-z, run-y, -run-w, 1-n['multipliers']['mu_riders_surplus']]
        errors = raw_errors + cs_errors + dual_errors + stationarity
        require(all(isfinite(err) and abs(err) <= TOL for err in errors),
                f'original equations at node {i}: {max(map(abs, errors))}')
        rows.append(dict(node=i, t=t, parent=parent, peak=peak, path_probability=str(probs[i]),
                         qo=run*q, qi=run*r, peak_qo=peak*q, peak_qi=peak*r,
                         peak_empty_in=peak*f, paid=pay, x=x, next_x=v['next_x'],
                         gross_out=run*gross_o, gross_back=run*gross_i,
                         tickets_out=run*v['po']*q, tickets_back=run*v['pi']*r,
                         out=out, back=back, logged_cs=v['cs'], profit=run*(revenue-cost),
                         stationarity=max(map(abs, stationarity)), feasibility=max(map(abs, raw_errors)),
                         complementarity=max(map(abs, dual_errors)), area_gap=max(map(abs, cs_errors))))
    require(mass == [1]*5 and peak_mass == [0]+[F(1, 2)]*4, 'peak marginal probability')
    totals = {k: fsum(float(probs[row['node']])*row[k] for row in rows[1:])
              for k in MOMENTS[1:]+('paid', 'profit', 'logged_cs')}
    utilities = sol['candidate']['utilities']
    totals['riders'] = utilities['riders']
    totals['wtp_net'] = totals['out'] + totals['back']
    for key, val in [('wtp_net', utilities['riders']), ('logged_cs', utilities['riders']),
                     ('profit', utilities['operator']), ('paid', params['subsidy']*totals['peak_empty_in'])]:
        require(abs(totals[key] - val) <= TOL, key)
    gaps = {k: max(r[k] for r in rows) for k in
            ('stationarity', 'feasibility', 'complementarity', 'area_gap')}
    gaps['utility_gap'] = abs(totals['wtp_net'] - totals['riders'])
    weak = [a for a in check['binding'] if abs(a['multiplier']) <= TOL]
    return dict(totals=totals, maxima=gaps, nodes=rows, binding=len(check['binding']),
                weak_binding=weak, peak_probability=[str(p) for p in peak_mass[1:]],
                fresh_verify_matches=True)


def run_search(archive, locked, templates, call_tool):
    """Visit two locked endpoints first, then only the points selected by the rule."""
    results, scenario_rows, rounds, attempts = {}, [], [], []
    members = []

    def save(name, payload):
        if call_tool is not None:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        else:
            require(archive.read(name) == payload, 'archive mismatch: '+name)
        members.append(name)

    def run_case(x, case, stage):
        original = REFS.get(x)
        path = f'{label(x)}/{case}'
        if original:
            mbytes, sbytes = templates[(x, case)]
            ref = locked[f'{original}_{case}']
            require(ref['model_sha256'] == digest(mbytes) and ref['solution_sha256'] == digest(sbytes),
                    'endpoint hashes')
        for attempt in range(1, 2 if original else 4):
            name = path if attempt == 1 else f'{path}.retry{attempt-1}'
            expected = model_at(template, x, case, attempt)
            if not original:
                mbytes = encode(expected)
            model = json.loads(mbytes)
            require(model == expected, 'economic or technical drift at '+name)
            save(name+'.json', mbytes)
            trial = dict(index=len(attempts)+1, A_H=label(x), case=case, stage=stage,
                         name=name, attempt=attempt, source=(original+'_'+case) if original else 'new',
                         guess={v['id']: v['initial'] for v in model['variables']},
                         state_guess=model['states']['x']['guess'], model_sha256=digest(mbytes))
            if attempt > 1:
                trial['reason'] = attempts[-1]['failure']
                trial['change'] = 'Initial values of qo, qi, eo, ei only. Previous output retained.'
            attempts.append(trial)
            row = dict(A_H=label(x), case=case, stage=stage, source=trial['source'],
                       index=trial['index'], attempt=attempt, name=name)
            if call_tool is None:
                sbytes = archive.read(name+'.solution.json')
            elif not original:
                try:
                    sbytes = encode(call_tool('solve_equilibrium', {'model': model}))
                except Exception as err:
                    sbytes = encode(dict(status='exception', error=str(err)))
            save(name+'.solution.json', sbytes)
            sol = json.loads(sbytes)
            trial.update(status=sol['status'], solution_sha256=digest(sbytes))
            row.update(status=sol['status'], residual=sol.get('checks', {}).get('residual'))
            if original:
                require(ref['status'] == row['status'] and ref['residual'] == row['residual']
                        and ref['riders'] == sol['candidate']['utilities']['riders'], 'endpoint target')
            try:
                require(sol['status'] == 'candidate', sol['status'])
                if call_tool is None:
                    comp = json.loads(archive.read(name+'.compiled.json'))
                    verify = json.loads(archive.read(name+'.verify.json'))
                else:
                    comp = compact_compile(call_tool('compile_model', {'model': model}), model)
                    verify = call_tool('verify_dynamic', {'model': model, 'candidate': sol['candidate']})
                save(name+'.compiled.json', encode(comp))
                save(name+'.verify.json', encode(verify))
                recalc = audit(model, comp, sol, verify)
            except (KeyError, ValueError, ArithmeticError) as err:
                if original:
                    raise
                trial.update(valid=False, failure=str(err))
                row.update(valid=False, failure=str(err))
                if call_tool is not None:
                    print('Failed', name, err, flush=True)
                if attempt == 3:
                    return row
                continue
            save(name+'.audit.json', encode(recalc))
            trial.update(valid=True, residual=row['residual'])
            row.update(valid=True, **recalc['totals'], **recalc['maxima'],
                       binding=recalc['binding'], weak=len(recalc['weak_binding']),
                       peak_marginals='|'.join(recalc['peak_probability']))
            return row

    def visit(x, stage):
        require(x not in results and D('2.4') <= x <= D('3.6'), 'duplicate or out of bounds')
        cases = {case: run_case(x, case, stage) for case in CASES}
        scenario_rows.extend(cases.values())
        valid = all(r['valid'] for r in cases.values())
        point = dict(A_H=label(x), stage=stage, valid=valid)
        for case, row in cases.items():
            point[case] = row.get('riders')
        for level in LEVELS:
            base, policy = cases[level+'_base'], cases[level+'_policy']
            if not base['valid'] or not policy['valid']:
                point[level+'_sign'] = 'failed'
                continue
            delta = {k: policy[k] - base[k] for k in MOMENTS+('wtp_net',)}
            gap = abs(delta['out'] + delta['back'] - delta['riders'])
            require(gap <= TOL and abs(delta['wtp_net'] - delta['riders']) <= TOL and
                    sign(delta['riders']) == sign(delta['wtp_net']), 'area delta at '+str(x))
            point.update({level+'_delta_'+k: v for k, v in delta.items()})
            point[level+'_sign'] = sign(delta['riders'])
            point[level+'_sum_gap'] = gap
        point['reversal'] = valid and {point[k+'_sign'] for k in LEVELS} == {'+', '-'}
        results[x] = point
        if call_tool is not None:
            print(stage, label(x), point['low_sign'], point['high_sign'], flush=True)

    template = json.loads(templates[(D('3.60'), 'low_base')][0])
    for x, group in REFS.items():
        visit(x, group)
    initial = [D(n)/10 for n in range(25, 36)]
    rounds.append(dict(stage='grid', selected=list(map(label, initial)), skipped=[]))
    for x in initial:
        visit(x, 'grid')
    stop = 'four_bisections'
    for n in range(1, 5):
        remaining = LIMIT - (len(results)-2)
        if not remaining:
            stop = 'budget'
            break
        ordered = sorted(results)
        intervals = []
        for a, b in zip(ordered, ordered[1:]):
            if (not results[a]['valid'] or not results[b]['valid']) or b-a <= WIDTH:
                continue
            changed = [k for k in LEVELS if results[a][k+'_sign'] != results[b][k+'_sign']]
            if changed:
                intervals.append((a, b, changed))
        ranked = sorted(intervals, key=lambda pair: (pair[0]-pair[1], pair[0]))
        mids = [(a+b)/2 for a,b,_ in ranked]
        selected = sorted(mids[:remaining])
        stage = f'bisect{n}'
        rounds.append(dict(stage=stage, snapshot=[
            [label(x), results[x]['valid'], results[x]['low_sign'], results[x]['high_sign']]
            for x in ordered], remaining=remaining,
            ranked=[dict(left=label(a), right=label(b), width=str(b-a), changed=why)
                    for a,b,why in ranked],
            selected=list(map(label, selected)), skipped=list(map(label, mids[remaining:]))))
        if not selected:
            stop = 'no_eligible_interval'
            break
        for x in selected:
            visit(x, stage)
    if call_tool is None:
        require(members == archive.namelist(), 'archive membership or order')
    return (list(results[x] for x in sorted(results)), scenario_rows,
            dict(rounds=rounds, stop=stop, attempts=attempts))


def inputs(seed, design):
    if seed:
        lock = json.loads(design.read_bytes())
        raw = {(x, case): tuple((seed/f'{group}_{case}{ext}').read_bytes()
                                 for ext in ('.json', '.solution.json'))
               for x, group in REFS.items() for case in CASES}
    else:
        lock = json.loads((BASE/'endpoints.json').read_bytes())
        with zipfile.ZipFile(BASE/ARCHIVE) as z:
            raw = {(x, case): tuple(z.read(f'{label(x)}/{case}{ext}')
                                     for ext in ('.json', '.solution.json'))
                   for x in REFS for case in CASES}
    refs = {f'{group}_{case}' for group in REFS.values() for case in CASES}
    locked = {r['scenario']: r for r in lock['observations'] if r['scenario'] in refs}
    require(set(locked) == refs, 'missing original endpoint')
    return locked, raw, encode(dict(frozen_utc=lock['frozen_utc'], observations=list(locked.values())))


def summary(points, scenarios, plan):
    """Find every adjacent strict crossing. Never bridge a failed point."""
    bands = {}
    for level in LEVELS:
        signs = [p[level+'_sign'] if p['valid'] else 'failed' for p in points]
        crosses, undecided = [], []
        for i in range(1, len(points)):
            if set(signs[i-1:i+1]) == {'+', '-'}:
                a, b = [p['A_H'] for p in points[i-1:i+1]]
                crosses.append(dict(left=a, right=b, signs=signs[i-1:i+1], width=str(D(b)-D(a))))
        i = 0
        while i < len(points):
            if signs[i] != '?':
                i += 1
                continue
            j = i
            while j < len(points) and signs[j] == '?':
                j += 1
            before = i > 0 and signs[i-1] in ('+', '-')
            after = j < len(points) and signs[j] in ('+', '-')
            undecided.append(dict(points=[p['A_H'] for p in points[i:j]],
                                  left=[points[i-1]['A_H'], signs[i-1]] if before else None,
                                  right=[points[j]['A_H'], signs[j]] if after else None,
                                  opposite=before and after and signs[i-1] != signs[j]))
            i = j
        bands[level] = dict(strict_adjacent=crosses, indeterminate=undecided)
    failed = [p['A_H'] for p in points if not p['valid']]
    blocked = [[a['A_H'], b['A_H']] for a,b in zip(points, points[1:])
               if not (a['valid'] and b['valid'])]
    reversals = [p['A_H'] for p in points if p['reversal']]
    maxima = {k: max(s[k] for s in scenarios if s['valid'])
              for k in ('residual', 'area_gap', 'utility_gap', 'stationarity', 'feasibility',
                        'complementarity')}
    maxima['direction_sum_gap'] = max(p[k+'_sum_gap'] for p in points if p['valid'] for k in LEVELS)
    maxima['wtp_delta_gap'] = max(abs(p[k+'_delta_riders'] - p[k+'_delta_wtp_net'])
                                  for p in points if p['valid'] for k in LEVELS)
    return dict(engine='2.6.0', threshold=EPS, verification_tolerance=TOL, resolution=str(WIDTH),
                points=len(points), new_points=len(points)-2, scenarios=len(scenarios),
                new_scenarios=sum(s['source']=='new' for s in scenarios),
                approved_scenarios=sum(s['valid'] for s in scenarios),
                retries=len(plan['attempts'])-len(scenarios), stop=plan['stop'],
                skipped=[x for r in plan['rounds'] for x in r['skipped']],
                failed_points=failed, blocked=blocked, bands=bands, reversals=reversals,
                example=reversals[0] if reversals else None, maxima=maxima)


def check_example(z, example):
    """Enumerate H/L strings afresh using decimal literals in the saved candidates.

    This extra check reads no compiled equations, prices, logged per-node surplus,
    original audit tables or stored path weights.
    """
    with localcontext() as ctx:
        ctx.prec = 80
        levels = {}
        for case in CASES:
            path = f'{example}/{case}.solution.json'
            raw = json.loads(z.read(path), parse_float=D)['candidate']
            values = {n['id']: n['values'] for n in raw['nodes']}
            stay = D('0.875') if case.startswith('high') else D('0.5')
            out = back = D(0)
            periods = []
            for length in range(1, 5):
                mass = high = go = ret = D(0)
                for history in product('HL', repeat=length):
                    node = 0
                    p = D('0.5')
                    for j, state in enumerate(history):
                        node = 2*node + (1 if state == 'H' else 2)
                        if j:
                            p *= stay if state == history[j-1] else 1-stay
                    mass += p
                    if state == 'H':
                        high += p
                    q, r = values[node]['qo'], values[node]['qi']
                    a, b = (D(example) if state == 'H' else D('1.20')), D('1.40')
                    po, pi = a-D('2.40')*q, b-D('2.00')*r
                    go += p*((a+po)*q/2 - po*q)
                    ret += p*((b+pi)*r/2 - pi*r)
                require(mass == 1 and high == D('.5'), 'decimal history probabilities')
                out += go
                back += ret
                periods.append(dict(period=length, peak=str(high), out=str(go), back=str(ret)))
            logged = raw['utilities']['riders']
            require(abs(out+back-logged) <= D('1e-8'), 'decimal net surplus')
            levels[case] = dict(out=str(out), back=str(back), total=str(out+back),
                                riders=str(logged), gap=str(out+back-logged), periods=periods)
        contrasts = {}
        for level in LEVELS:
            a, b = levels[level+'_base'], levels[level+'_policy']
            delta = {k: D(b[k])-D(a[k]) for k in ('out', 'back', 'total', 'riders')}
            diff = delta['total']-delta['riders']
            require(delta['out']+delta['back'] == delta['total'] and abs(diff) <= D('1e-8')
                    and sign(float(delta['total'])) == sign(float(delta['riders'])),
                    'decimal direction totals or sign mismatch')
            contrasts[level] = {k: str(v) for k,v in {**delta, 'gap': diff}.items()}
    return dict(A_H=example, cases=levels, deltas=contrasts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solve', type=Path, metavar='NEW_DIRECTORY')
    parser.add_argument('--seed', type=Path, help='only for initial run, original declarations and solutions')
    parser.add_argument('--design', type=Path, help='only for initial run, original lock')
    args = parser.parse_args()
    require(bool(args.seed) == bool(args.design) and (not args.seed or args.solve), 'seed options')
    locked, raw, endpoint = inputs(args.seed, args.design)
    tool = None
    if args.solve:
        require(version('econspec') == '2.6.0', 'requires frozen version 2.6.0')
        from econspec import call_tool
        tool = call_tool
        directory = args.solve
        directory.mkdir(parents=True, exist_ok=False)
    else:
        directory = BASE
    with zipfile.ZipFile(directory/ARCHIVE, 'x' if tool else 'r') as z:
        points, scenarios, plan = run_search(z, locked, raw, tool)
    artifacts = {'endpoints.json': endpoint, 'points.csv': table(points),
                 'scenarios.csv': table(scenarios), 'execution.json': encode(plan)}
    overview = summary(points, scenarios, plan)
    artifacts['summary.json'] = encode(overview)
    if overview['example']:
        with zipfile.ZipFile(directory/ARCHIVE) as z:
            artifacts['example.json'] = encode(check_example(z, overview['example']))
    for name, data in artifacts.items():
        if tool:
            (directory/name).write_bytes(data)
        else:
            require((directory/name).read_bytes() == data, 'saved file differs: '+name)
    print('Verified', len(points), 'points,', len(scenarios), 'scenarios,',
          'reversals:', [p['A_H'] for p in points if p['reversal']])


if __name__ == '__main__':
    main()
