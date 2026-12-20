#!/usr/bin/env python3
"""Independent replication of the frozen tourism study, using only Python's standard library.

Inputs below are transcribed from study/study.json, sources proposal and approval.
The optimizer does not import EconSpec, execute bundle code or read original solutions.
All optimization and own economic accounting use fractions. Floats are for display
and for comparisons with the archived floating point outputs only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import itertools
import json
import zipfile
from fractions import Fraction as Q
from pathlib import Path

ARCHIVE = 'b64c0b2ddfdb9e8d90b79d7af6ae9d9bf7d22c16687432ef0919dffea87fa1de'
PINS = {
    'study/manifest.json': 'd73a30cd0ce97d30d81ac4ed235e8bea2935d7182e8703ce115cff7b93914d39',
    'research_package.py': '5a93c527f5fd42fffd284cda5e3d1b4eef9ed2f6052f3cabae3fc28c4b5073ac',
    'econspec-2.6.0-py3-none-any.whl': 'e8aa7fd124f57ebb9d7a2a63083670803999c87727023fbbea7788053e1cf6d3',
}
FLEET, X0, T, P = Q(1), Q('0.55'), 4, Q(1, 2)
AL, BO, BI, CQ, CE = map(Q, ['1.20', '2.40', '2.00', '0.48', '0.32'])
SUBSIDY, EPSILON = Q('0.22'), Q('0.00001')
RHO = {'low': Q(0), 'high': Q(3, 4)}
# A_H, B, kappa. G4 changes two components jointly.
GROUPS = {f'g{i}': tuple(map(Q, triple)) for i, triple in enumerate([
    ('3.60', '1.40', '0.40'), ('3.60', '1.40', '1.20'),
    ('2.40', '1.40', '0.40'), ('3.60', '2.20', '0.40'),
    ('3.60', '0.95', '0.15')])}
NAMES = ('qo', 'qi', 'eo', 'ei')
SIGNS = (-1, 1, -1, 1)
HIST = tuple(''.join(seq) for t in range(1, T+1)
             for seq in itertools.product('HL', repeat=t))
OFFSET = {h: 4*i for i, h in enumerate(HIST)}


def require(test, message):
    if not test:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_archive(z):
    files = {entry.filename for entry in z.infolist() if not entry.is_dir()}
    require(len(z.namelist()) == len(set(z.namelist())), 'duplicate ZIP names')
    for name, digest in PINS.items():
        require(sha(z.read(name)) == digest, name)
    rows = [s.split(None, 1) for s in z.read('SHA256SUMS').decode().splitlines()]
    require({n for _, n in rows} == files - {'SHA256SUMS'} and
            len(rows) == len(files)-1, 'checksum list coverage')
    for digest, name in rows:
        require(sha(z.read(name)) == digest, name)
    manifest = json.loads(z.read('study/manifest.json'))
    require(manifest['tool_sha256'] == PINS['research_package.py'], 'tool digest')
    require({'study/'+name for name in manifest['files']} ==
            {n for n in files if n.startswith('study/')} - {'study/manifest.json'},
            'study manifest coverage')
    for name, spec in manifest['files'].items():
        data = z.read('study/'+name)
        require(sha(data) == spec['sha256'] and len(data) == spec['bytes'], name)
    return dict(zip_sha256=ARCHIVE, registered_sha256=PINS,
                verified_files=len(rows), manifest_entries=len(manifest['files']))


def weights(rho):
    w = {'': Q(1)}
    for h in HIST:
        prev = h[:-1]
        prob_h = P if not prev else (P+rho*(1-P) if prev[-1]=='H' else P*(1-rho))
        w[h] = w[prev]*(prob_h if h[-1]=='H' else 1-prob_h)
        require(w[h] > 0, h)
    for t in range(1, T+1):
        require(sum(w[h] for h in HIST if len(h)==t) == 1, 'total probability')
        require(sum(w[h] for h in HIST if len(h)==t and h[-1]=='H') == P, 'marginal')
    return w


def build(group, rho, subsidy):
    """Minimize sum_i d[i] y[i]^2 / 2 - a[i] y[i], with l <= y <= u, A y <= b.

    Each history has exactly four independent decision coordinates. Eliminate
    station inventory via the net flows of its proper prefixes only. Capacity
    rows have sparse coefficients of +1/-1. Fare bounds are separate upper bounds.
    """
    ah, back, kappa = GROUPS[group]
    w = weights(rho)
    a, d, upper, rows, rhs = [], [], {}, {}, {}
    for h, j in OFFSET.items():
        peak = h[-1]=='H'
        intercept = ah if peak else AL
        a.extend(w[h]*v for v in (intercept-CQ, back-CQ, -CE, subsidy*peak-CE))
        d.extend(w[h]*v for v in (2*BO, 2*BI, kappa, kappa))
        upper[j], upper[j+1] = intercept/BO, back/BI
        # x_h = x0 + sum_k prefix[k] y[k].
        prefix = {OFFSET[h[:t]]+l: s for t in range(1, len(h))
                  for l, s in enumerate(SIGNS)}
        station, attraction = h+'.station', h+'.attraction'
        rows[station] = {k: -s for k, s in prefix.items()} | {j: 1, j+2: 1}
        rows[attraction] = prefix | {j+1: 1, j+3: 1}
        rhs[station], rhs[attraction] = X0, FLEET-X0
    require(all(v > 0 for v in d), 'objective must have positive curvature in minimization')
    return a, d, upper, rows, rhs


def linear_solve(mat, rhs):
    """Exact Gaussian elimination for the small Gram system of active capacity rows."""
    n = len(rhs)
    for k in range(n):
        require(mat[k][k] > 0, 'dependent active rows')
        for i in range(k+1, n):
            if not mat[i][k]:
                continue
            r = mat[i][k] / mat[k][k]
            for j in range(k+1, n):
                mat[i][j] -= r*mat[k][j]
            rhs[i] -= r*rhs[k]
    for i in reversed(range(n)):
        rhs[i] = (rhs[i] - sum(mat[i][j]*rhs[j] for j in range(i+1, n))) / mat[i][i]
    return rhs


def dot(row, y):
    return sum(s*y[k] for k, s in row.items())


def solve(group, rho, subsidy):
    """Active sets propose candidates. An exact KKT check is mandatory before return.

    On a fixed face, bound coordinates are substituted into the capacity
    equalities. Eliminating remaining flows leaves A_free D_free^-1 A_free^T.
    A repeated face or a dependent basis is reported as a failure, never as
    a statement that the economic problem has no solution.
    """
    a, d, upper, rows, b = build(group, rho, subsidy)
    n = len(d)
    inv = [1/v for v in d]
    u = [x/y for x, y in zip(a, d)]
    bounds = {i: Q(0) for i in range(n) if u[i] < 0}
    active, seen = [], set()
    for it in range(1, 1001):
        key = (tuple(sorted(bounds.items())), tuple(sorted(active)))
        require(key not in seen, 'repeated active set')
        seen.add(key)
        y = [bounds.get(i, v) for i, v in enumerate(u)]
        gram, diff = [], []
        for name in active:
            r = rows[name]
            coeff = [(k, s*inv[k]) for k, s in r.items() if k not in bounds]
            gram.append([sum((v*rows[t][k] for k, v in coeff if k in rows[t]), Q(0))
                         for t in active])
            diff.append(dot(r, y)-b[name])
        lam = dict(zip(active, linear_solve(gram, diff)))
        adj = [Q(0)]*n
        for t, val in lam.items():
            for k, s in rows[t].items():
                adj[k] += val*s
        for i in range(n):
            if i not in bounds:
                y[i] -= adj[i]*inv[i]
        mu = {i: (d[i]*v - a[i] + adj[i]) * (1 if v == 0 else -1)
              for i, v in bounds.items()}
        negative = [(v, t) for t, v in lam.items() if v < 0]
        negative += [(v, i) for i, v in mu.items() if v < 0]
        if negative:
            _, bad = min(negative, key=lambda x: x[0])
            if isinstance(bad, int):
                del bounds[bad]
            else:
                active.remove(bad)
            continue
        violated = [(dot(row, y)-b[t], t, None) for t, row in rows.items()]
        violated.extend((-v, i, Q(0)) for i, v in enumerate(y))
        violated.extend((y[i]-v, i, v) for i, v in upper.items())
        gap, bad, value = max(violated, key=lambda x: x[0])
        if gap > 0:
            if isinstance(bad, int):
                bounds[bad] = value
            else:
                active.append(bad)
            continue
        # Separate pass over all 240 inequalities with omitted multipliers zero.
        multipliers = {k: lam.get(k, Q(0)) for k in rows}
        grad = [v*z-c for v, z, c in zip(d, y, a)]
        for k, row in rows.items():
            v, slack = multipliers[k], b[k]-dot(row, y)
            require(v >= 0 and slack >= 0 and v*slack == 0, 'capacity KKT')
            for i, s in row.items():
                grad[i] += v*s
        lower_mu = {i: mu[i] for i in bounds if bounds[i] == 0}
        upper_mu = {i: mu[i] for i in bounds if bounds[i] != 0}
        for i, v in enumerate(y):
            lo, hi = lower_mu.get(i, Q(0)), upper_mu.get(i, Q(0))
            require(v >= 0 and lo >= 0 and v*lo == 0, 'lower KKT')
            if i in upper:
                require(upper[i] >= v and hi >= 0 and (upper[i]-v)*hi == 0, 'upper KKT')
            else:
                require(hi == 0, 'no upper bound on empty flow')
            require(grad[i]-lo+hi == 0, 'stationarity')
        profit = sum((c-v*z/2)*z for c,v,z in zip(a,d,y))
        # Dual upper bound for the concave maximization, attaining the same value.
        dual = (sum(v*b[t] for t, v in lam.items()) +
                sum(v*upper[i] for i, v in upper_mu.items()) +
                sum(v*z*z/2 for v,z in zip(d,y)))
        require(profit == dual, 'duality gap')
        return y, dict(iterations=it, exact_profit=str(profit), exact_dual=str(dual),
                       stationarity=0, primal_violation=0, dual_violation=0,
                       complementarity=0, duality_gap=0,
                       capacity_multipliers={k:str(v) for k,v in lam.items() if v},
                       lower_multipliers={str(i):str(v) for i,v in sorted(lower_mu.items()) if v},
                       upper_multipliers={str(i):str(v) for i,v in sorted(upper_mu.items()) if v})
    raise ArithmeticError('active-set iteration limit')


def account(group, rho, subsidy, y):
    """Forward check of stock, timing, pricing and expenditure independent of the QP rows."""
    ah, back, kappa = GROUPS[group]
    w = weights(rho)
    nodes, total = {}, {}
    for h, j in OFFSET.items():
        peak = h[-1]=='H'
        a = ah if peak else AL
        x = nodes[h[:-1]]['next_x'] if len(h)>1 else X0
        qo, qi, eo, ei = y[j:j+4]
        require(min(qo, qi, eo, ei) >= 0 and qo+eo <= x and qi+ei <= FLEET-x, h)
        nx = (x-qo-eo)+(qi+ei)
        require(0 <= nx <= FLEET, h)
        po, pi = a-BO*qo, back-BI*qi
        require(min(po, pi) >= 0, h)
        # Area below inverse demand minus the actual bill, not triangle arithmetic alone.
        out = (a+po)*qo/2 - po*qo
        inc = (back+pi)*qi/2 - pi*qi
        require(out == BO*qo**2/2 and inc == BI*qi**2/2, h)
        paid = subsidy*peak*ei
        receipts = po*qo+pi*qi-CQ*(qo+qi)
        cost = CE*(eo+ei)+kappa*(eo*eo+ei*ei)/2-paid
        if len(h) == T:
            require(eo == ei == 0, 'last period empty flow')
        values = dict(qo=qo, qi=qi, eo=eo, ei=ei, cs_out=out, cs_in=inc,
                      cs=out+inc, paid=paid, profit=receipts-cost,
                      peak_ei=peak*ei, peak_qo=peak*qo, peak_qi=peak*qi)
        nodes[h] = dict(values, x=x, next_x=nx, po=po, pi=pi, cost=cost,
                        receipts=receipts, probability=w[h])
        for key, val in values.items():
            total[key] = total.get(key, Q(0))+w[h]*val
    require(total['cs'] == total['cs_out']+total['cs_in'], 'accounting')
    require(total['paid'] == subsidy*total['peak_ei'], 'subsidy eligibility')
    return nodes, total


def sign(d):
    return 'positive' if d > EPSILON else 'negative' if d < -EPSILON else 'undetermined'


def reversal(low, high):
    if 'undetermined' in (low, high):
        return 'undetermined'
    return 'reversal' if low != high else 'same_sign'


def independent():
    scenarios, pairs, judgments = {}, {}, {}
    for group in GROUPS:
        signs = []
        for label, rho in RHO.items():
            prefix = group+'_'+label
            for tag, subsidy in [('base', Q(0)), ('policy', SUBSIDY)]:
                name = prefix+'_'+tag
                y, cert = solve(group, rho, subsidy)
                nodes, total = account(group, rho, subsidy, y)
                require(total['profit'] == Q(cert['exact_profit']), name+' accounting')
                scenarios[name] = dict(total=total, nodes=nodes, certificate=cert)
            base = scenarios[prefix+'_base']['total']
            policy = scenarios[prefix+'_policy']['total']
            delta = {k: policy[k]-v for k,v in base.items()}
            signs.append(sign(delta['cs']))
            pairs[prefix] = dict(delta=delta, direction=signs[-1])
        judgments[group] = reversal(*signs)
    return scenarios, pairs, judgments


EQ_IDS = (['stationarity.operator.'+v for v in (*NAMES,'next_x','receipts','cost')] +
          ['stationarity.riders.cs'] +
          ['operator.'+v+'_nonnegative' for v in NAMES] +
          ['operator.'+v for v in ('station','attraction','outfare','infare','balance',
                                   'netreceipts','netcost')] +
          ['riders.surplus','system.fareout','system.farein','system.payment'])
CHECK_LIMIT = Q('1e-10')


def check_model(model, group, rho, subsidy):
    ah, back, kappa = GROUPS[group]
    expected = dict(fleet=FLEET, low=AL, high=ah, back=back, slopeout=BO, slopein=BI,
                    loaded=CQ, empty=CE, kappa=kappa, subsidy=subsidy, beta=Q(1))
    require({k:Q(v['value']) for k,v in model['parameters'].items()} == expected, 'parameters')
    require(model['periods'] == T+1 and Q(model['states']['x']['initial']) == X0 and
            model['series'] == {'run':[0]+[1]*T}, 'calendar')
    process = model['process']
    require(process['initial'] == 0 and process['values'] == {'peak':[0,1,0]}, 'shock')
    matrix = [[Q(x) for x in line] for line in process['transition']]
    require(matrix == [[0,p,1-p] for p in [P,P+rho*(1-P),P*(1-rho)]], 'transition')
    require([a['terminal'] for a in model['agents']] == ['0','0'], 'terminal')
    require([a['discount'] for a in model['agents']] == ['beta','beta'], 'discount')
    return {k:v for k,v in model.items() if k not in ('parameters','process')}


def audit_solution(solution, exact, group, rho, subsidy, histories=None):
    """Audit the archived decimal fields as exact decimals, including the original KKT."""
    ah, back, kappa = GROUPS[group]
    w = weights(rho)
    candidate = solution['candidate']
    nodes = candidate['nodes']
    require(solution['status']=='candidate' and solution['converged'] and
            solution['checks']['valid'] and len(nodes)==31, 'archived candidate')
    paths = ('',)+HIST
    ids = {h:i for i,h in enumerate(paths)}
    errors = {}
    def record(key, *vals):
        errors[key] = max(errors.get(key,Q(0)), *(abs(v) for v in vals))
    totals = {}
    for i, h in enumerate(paths):
        run = int(bool(h))
        peak = int(h.endswith('H'))
        a = ah if peak else AL
        kids = [ids[h+c] for c in 'HL'] if len(h)<T else []
        parent = ids[h[:-1]] if h else None
        if histories is not None:
            prob = w[h]/w[h[:-1]]
            require(histories[i] == dict(id=i,period=len(h),shock=2-peak if h else 0,
                    conditional_probability=prob,parent=parent,children=kids,
                    exogenous=dict(run=run,peak=peak)), 'compiled tree')
        node = nodes[i]
        require(i == node['id'], 'node numbering')
        v, m = node['values'], node['multipliers']
        x = node['states']['x']
        qo, qi, eo, ei = [v[k] for k in NAMES]
        po, pi = v['po'], v['pi']
        nx = v['next_x']
        true = exact['nodes'][h] if h else {'x':X0, 'next_x':X0}
        record('stock', x-true['x'], nx-true['next_x'])
        record('flow', *(v[k]-true.get(k,0) for k in NAMES))
        record('bookkeeping', *(v[k]-true.get(k,0) for k in ('po','pi','cs','paid','cost','receipts')))
        record('inheritance', x-(nodes[parent]['values']['next_x'] if h else X0))
        record('balance', nx-x-run*(qi+ei-qo-eo))
        record('fare', po-run*(a-BO*qo), pi-run*(back-BI*qi))
        record('payment', v['paid']-run*subsidy*peak*ei)
        record('receipt_cost', v['receipts']-(a-BO*qo-CQ)*qo-(back-BI*qi-CQ)*qi,
               v['cost']-CE*(eo+ei)-kappa*(eo**2+ei**2)/2+subsidy*peak*ei)
        out = run*(a*qo-BO*qo**2/2-po*qo)
        inc = run*(back*qi-BI*qi**2/2-pi*qi)
        record('node_cs', out+inc-v['cs'])
        for k,val in dict(cs_out=out, cs_in=inc, cs=out+inc, paid=v['paid'], qo=qo, qi=qi,
                          peak_qo=peak*qo, peak_qi=peak*qi, peak_ei=peak*ei).items():
            totals[k] = totals.get(k,Q(0))+w[h]*val*run
        mu = {k.removeprefix('mu_operator_'):val for k,val in m.items()}
        slacks = {k+'_nonnegative':v[k] for k in NAMES}
        slacks.update(station=x-qo-eo, attraction=FLEET-x-qi-ei, outfare=a-BO*qo, infare=back-BI*qi)
        for k, slack in slacks.items():
            record('feasibility', min(slack,0), min(nx,0), min(FLEET-nx,0))
            record('dual_feasibility', min(mu[k],0))
            record('complementarity', mu[k]*slack)
        gradient = (mu['netreceipts']*(a-2*BO*qo-CQ)-BO*mu['outfare'],
                    mu['netreceipts']*(back-2*BI*qi-CQ)-BI*mu['infare'],
                    mu['netcost']*(CE+kappa*eo), mu['netcost']*(CE+kappa*ei-subsidy*peak))
        for k,g,s in zip(NAMES, gradient, SIGNS):
            record('stationarity', g-2*(1-run)*v[k]+mu[k+'_nonnegative']-
                   mu['station' if s==-1 else 'attraction']+run*s*mu['balance'])
        cont = Q(0)
        for j in kids:
            mk = nodes[j]['multipliers']
            cont += w[paths[j]]/w[h]*(mk['mu_operator_station']-mk['mu_operator_attraction']+
                                       mk['mu_operator_balance'])
        record('stationarity', cont-mu['balance'],run-mu['netreceipts'],
               -run-mu['netcost'], 1-m['mu_riders_surplus'])
        if not kids:
            record('terminal', eo,ei,cont,mu['balance'])
    for k,v in totals.items():
        record('total_'+k, v-exact['total'][k])
    record('cs_vs_riders', totals['cs']-candidate['utilities']['riders'])
    record('riders_vs_exact', candidate['utilities']['riders']-exact['total']['cs'])
    record('operator_vs_exact', candidate['utilities']['operator']-exact['total']['profit'])
    require(max(errors.values()) <= CHECK_LIMIT, 'archived solution discrepancy: '+str(errors))
    return totals,errors


def read_json(z, name):
    return json.loads(z.read(name), parse_float=Q)


def archive_comparison(z, cases, pairs):
    study = read_json(z,'study/study.json')
    results = read_json(z,'study/results.json')
    required = ['a'+str(i) for i in range(1,11)]
    require(results['decisions'] == dict.fromkeys(required,'confirmed'), 'decisions')
    require(study['confirmations'][-1]['status']=='confirmed' and
            study['confirmations'][-1]['assumptions']==required, 'approval')
    require(len(study['scenarios']) == len(results['scenarios']) == len(cases) == 20, 'scenarios')
    require(len(study['claims']) == len(results['claims']) == len(pairs) == 10, 'claims')
    template = None
    worst, details, utilities = {}, {}, {}
    def note(k, value, name):
        if k not in worst or value > worst[k]['value']:
            worst[k] = dict(value=value, case=name)
    for name, decl, row in zip(cases,study['scenarios'],results['scenarios']):
        require(name==decl['id']==row['id'] and row['status']=='candidate' and
                row['assumptions']==required and not row['formal_proof'], name)
        group, label, tag = name.split('_')
        rho, subsidy = RHO[label], SUBSIDY if tag=='policy' else Q(0)
        model = read_json(z,'study/models/'+name+'.json')
        record = read_json(z,'study/records/'+name+'.json')
        compiled = record['result']['compiled']
        solution = record['result']['solution']
        require(model == decl['model'] == record['arguments']['model'] == compiled['model'], name+' model')
        structure = check_model(model, group, rho, subsidy)
        if template is None:
            template = structure
        require(template==structure, 'inconsistent equations')
        require(len(compiled['histories'])==31 and len(compiled['equations'])==713, 'compiled size')
        for j, eq in enumerate(compiled['equations']):
            require(eq['node']==j//23 and eq['id']==EQ_IDS[j%23], 'equation order')
        totals, err = audit_solution(solution, cases[name], group, rho, subsidy, compiled['histories'])
        err['engine_reported_residual'] = solution['checks']['residual']
        utilities[name] = solution['candidate']['utilities']['riders']
        for k,v in err.items():
            note(k,v,name)
        details[name] = dict(area_minus_fare={k:float(v) for k,v in totals.items()},
                             absolute_errors={k:float(v) for k,v in err.items()})
    csv_rows = list(csv.DictReader(io.StringIO(z.read('study/claims.csv').decode('utf-8-sig'))))
    require(len(csv_rows)==10, 'CSV rows')
    for prefix, decl, claim, csvrow in zip(pairs,study['claims'],results['claims'],csv_rows):
        require(csvrow['id']==claim['id'] and csvrow['status']==claim['status'] and
                csvrow['numeric_status']==claim['numeric_status'] and
                csvrow['difference']==claim['difference'] and
                csvrow['left_value']==claim['left']['value'] and
                csvrow['right_value']==claim['right']['value'] and
                json.loads(csvrow['equations'])==claim['equations'], 'CSV comparison')
        require(claim['id']==decl['id']==prefix+'_increase' and claim['op']==decl['op']=='gt'
                and Q(claim['tolerance'])==Q(decl['tolerance'])==EPSILON, prefix)
        require(claim['assumptions']==decl['assumptions']==required and
                not claim['formal_proof'] and claim['evidence']=='first_order_candidate', prefix)
        sides = [prefix+'_policy',prefix+'_base']
        for side,name in zip(('left','right'),sides):
            require(claim[side]['scenario']==name and claim[side]['path']==['utilities','riders']
                    and Q(claim[side]['value'])==utilities[name], prefix+' endpoint')
        require(len(claim['equations'])==46 and
                {(r['scenario'],r['reference']) for r in claim['equations']}==
                set(itertools.product(sides,EQ_IDS)), prefix+' references')
        for ref in claim['equations']:
            offset = EQ_IDS.index(ref['reference'])
            require(ref['locations']==[['equations',23*j+offset] for j in range(31)],'locations')
        gap = Q(claim['difference'])
        require(gap == utilities[sides[0]]-utilities[sides[1]], prefix+' identity')
        require(sign(gap) == pairs[prefix]['direction'], prefix+' sign')
        numeric = 'supported' if sign(gap)=='positive' else 'refuted'
        require(sign(gap)!='undetermined' and claim['numeric_status']==numeric and
                claim['status']=='candidate_'+numeric, prefix+' status')
        error = abs(gap-pairs[prefix]['delta']['cs'])
        require(error <= CHECK_LIMIT, prefix+' gap')
        pairs[prefix]['archived_claim'] = dict(id=claim['id'], status=claim['status'],
                                                delta=float(gap), absolute_error=float(error))
        note('policy_difference',error,prefix)
    return dict(cases=details, maxima={k:dict(case=v['case'],value=float(v['value']))
                                      for k,v in worst.items()},
                equation_references=10*46*31, equations_by_offset=EQ_IDS)


def public_results(cases,pairs,judgments,provenance,comparison):
    for v in cases.values():
        v['total_exact'] = {k:str(x) for k,x in v['total'].items()}
        v['total'] = {k:float(x) for k,x in v['total'].items()}
        v['flows_exact'] = {h:[str(row[k]) for k in NAMES] for h,row in v.pop('nodes').items()}
    for v in pairs.values():
        v['delta_exact'] = {k:str(x) for k,x in v['delta'].items()}
        v['delta'] = {k:float(x) for k,x in v['delta'].items()}
    return dict(provenance=provenance, algorithm='exact rational active sets and KKT certificates',
                flow_order=NAMES, history_order=HIST, monetary_unit='10000 CNY', volume_unit='100 trips',
                absolute_policy_tolerance=str(EPSILON), audit_limit=str(CHECK_LIMIT),
                cases=cases, comparisons=pairs, reversal=judgments, archive_audit=comparison)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path,help='original portable.zip')
    parser.add_argument('-o','--output',type=Path,default=Path('independent.json'))
    args = parser.parse_args()
    payload = args.archive.read_bytes()
    require(sha(payload)==ARCHIVE, 'archive SHA-256 mismatch')
    cases,pairs,judgments = independent()
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        provenance = check_archive(z)
        comparison = archive_comparison(z,cases,pairs)
    result = public_results(cases,pairs,judgments,provenance,comparison)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps({'verified_cases':len(cases),'comparisons':len(pairs),
                      'maxima':comparison['maxima'],'reversal':judgments},indent=2))


if __name__=='__main__':
    main()
