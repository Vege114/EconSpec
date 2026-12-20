#!/usr/bin/env python3
"""One-point offline replication. Only the eight named entries are read from the supplied ZIP."""
import argparse
import hashlib
import json
import runpy
from fractions import Fraction as Q
from pathlib import Path
from zipfile import ZipFile

SOLVER_SHA = '3e9c46137579278ef49462f12d35b2f74fda5189c7456d1b7679cf10c3c979a5'
APPROVAL_SHA = '4fe5619f9e3f291e389938d2fbb88bc3bf1802b8aae72b73cd40e68964d562fc'
POINT = '3.19375'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_solver(approval, solver):
    if sha(approval.read_bytes()) != APPROVAL_SHA or sha(solver.read_bytes()) != SOLVER_SHA:
        raise ValueError('approval or independent solver digest mismatch')
    api = runpy.run_path(str(solver))
    # In-memory alteration of the one approved parameter. No main study file is modified.
    _, back, kappa = api['GROUPS']['g0']
    api['GROUPS'].clear()
    api['GROUPS']['extra'] = (Q(POINT),back,kappa)
    return api


def solve_first(api):
    cases, pairs, joint = api['independent']()
    return ({k.removeprefix('extra_'):v for k,v in cases.items()},
            {k.removeprefix('extra_'):v for k,v in pairs.items()},joint['extra'])

# Canonical JSON hashes taken from the four G0 declarations in the locked main ZIP.
G0_MODELS = {
    'low_base':'1a8523f16146b747ff0fad2800e6f41d5df7810907b3112e90aa0864eb96c6a3',
    'low_policy':'071655e7780d45d97ca0942328f9e66808395be6c1c8eda04487d22261a09951',
    'high_base':'b4bae34cb68e97e125fba0ce1ab21def1835f512637a2d7e78243750fc01f5b5',
    'high_policy':'0f55b29f63a7c37e6c9e03695175459502d4811e7e1502a96d93a8417f7f746f',
}
# Entry hashes captured after independent solution, for subsequent exact replay.
ENTRIES = {
    'low_base.json':'c4ba362281042c6dfa6689d002d59402d8d1f5451b86bc9b8bd2e1975d105afb',
    'low_base.solution.json':'64f884bf910f94b34f450c2d5a3d5aac3510c5b00d12f6cdd0636ab1169ad567',
    'low_policy.json':'73ce564539e8b4dd57fb8a287d2652ddf88fd36739d88837bcc1edfee7d5e686',
    'low_policy.solution.json':'d7ba9b48d45d23d2b5063189048745d817c9086a59d60bca2af6c97510e2631f',
    'high_base.json':'20e68fadcf18160615a0da9d5745e81fcfa634ea79266b227541f4bd77631032',
    'high_base.solution.json':'2a00e85ceac9e0d1ceeec782f72eb824ac14ee7272f94af28de61faed76fd3ff',
    'high_policy.json':'6781bfe61331c8870872f831ee2e7a79c8f5ff5adfa02f5ffa98c990e448baa7',
    'high_policy.solution.json':'d4420ac92b5788bb9fc785ceab68a2270829accaed2adea4bf2b73f7b39875f3',
}


def read_entry(z, name):
    entry = POINT+'/'+name
    if z.namelist().count(entry) != 1:
        raise ValueError('missing or duplicate ZIP entry: '+entry)
    raw = z.read(entry)
    if sha(raw) != ENTRIES[name]:
        raise ValueError('archived entry digest mismatch: '+entry)
    return json.loads(raw, parse_float=Q)


def decimals(values):
    return {k:float(x) for k,x in values.items()}


def archive_check(api, evidence, cases, pairs, joint):
    require = api['require']
    totals, utilities, worst = {}, {}, {}
    with ZipFile(evidence) as z:
        for name, case in cases.items():
            label, tag = name.split('_')
            rho = api['RHO'][label]
            subsidy = api['SUBSIDY'] if tag=='policy' else Q(0)
            declaration = read_entry(z,name+'.json')
            api['check_model'](declaration,'extra',rho,subsidy)
            declaration['parameters']['high']['value'] = '3.60'
            normalized = json.dumps(declaration,sort_keys=True,separators=(',',':')).encode()
            require(sha(normalized)==G0_MODELS[name], 'additional change to G0: '+name)
            solution = read_entry(z,name+'.solution.json')
            totals[name],errors = api['audit_solution'](solution,case,'extra',rho,subsidy)
            utilities[name] = solution['candidate']['utilities']['riders']
            errors['engine_reported_residual'] = solution['checks']['residual']
            for k,v in errors.items():
                worst[k] = max(worst.get(k,Q(0)),v)
            case['archived_area_less_bill'] = decimals(totals[name])
            case['archived_riders'] = float(utilities[name])
            case['absolute_errors'] = decimals(errors)
            case['exact_flows'] = {h:[str(node[k]) for k in api['NAMES']]
                                   for h,node in case['nodes'].items()}
            case['by_history'] = {}
            for i,(h,node) in enumerate(case.pop('nodes').items(),1):
                v = solution['candidate']['nodes'][i]['values']
                a = Q(POINT) if h[-1]=='H' else api['AL']
                q,r = v['qo'],v['qi']
                out = a*q-api['BO']*q*q/2-v['po']*q
                inc = api['GROUPS']['extra'][1]*r-api['BI']*r*r/2-v['pi']*r
                case['by_history'][h] = dict(probability=str(node['probability']),
                    exact_out=str(node['cs_out']),exact_in=str(node['cs_in']),
                    archived_out=float(out),archived_in=float(inc),
                    archived_weighted_sum=float(node['probability']*(out+inc)))
            case['total_exact'] = {k:str(v) for k,v in case['total'].items()}
            case['total'] = decimals(case['total'])
    signs = []
    for label,row in pairs.items():
        new,old = label+'_policy',label+'_base'
        delta = {k:totals[new][k]-v for k,v in totals[old].items()}
        gap = utilities[new]-utilities[old]
        signs.append(api['sign'](delta['cs']))
        require(signs[-1]==api['sign'](gap)==row['direction'], label+' sign')
        errors = {k:abs(v-row['delta'][k]) for k,v in delta.items()}
        errors['riders'] = abs(gap-row['delta']['cs'])
        require(max(errors.values())<=api['CHECK_LIMIT'],label+' delta')
        row['archived_area_change'] = decimals(delta)
        row['archived_riders_change'] = float(gap)
        row['absolute_errors'] = decimals(errors)
        row['delta_exact'] = {k:str(v) for k,v in row['delta'].items()}
        row['delta'] = decimals(row['delta'])
    require(api['reversal'](*signs)==joint,'joint direction')
    return dict(point=POINT,approval_sha256=APPROVAL_SHA,solver_sha256=SOLVER_SHA,
                entry_sha256=ENTRIES,g0_canonical_sha256=G0_MODELS,
                monetary_unit='10000 CNY',volume_unit='100 trips',
                absolute_policy_tolerance=str(api['EPSILON']),audit_limit=str(api['CHECK_LIMIT']),
                history_order=api['HIST'],flow_order=api['NAMES'],
                cases=cases,comparisons=pairs,reversal=joint,maxima=decimals(worst))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('approval',type=Path)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('--solver',type=Path,default=Path(__file__).with_name('independent.py'))
    parser.add_argument('-o','--output',type=Path,default=Path('exploration-check.json'))
    args = parser.parse_args()
    api = load_solver(args.approval,args.solver)
    cases,pairs,joint = solve_first(api)
    result = archive_check(api,args.evidence,cases,pairs,joint)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',
                           encoding='utf-8')
    print(json.dumps({'point':POINT,'reversal':joint,'maxima':result['maxima'],
                      'comparisons':pairs},indent=2))


if __name__=='__main__':
    main()
