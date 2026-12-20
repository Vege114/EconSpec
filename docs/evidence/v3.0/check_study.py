"""Audit the registered festival experiment from recorded candidates. No optimization."""
import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext
from fractions import Fraction as Q
import json
from pathlib import Path

getcontext().prec = 45
EPS, LIMIT = D("0.00001"), D("1e-8")
PARAMS = dict(fleet="1", low="1.20", high="3.60", back="1.40", slopeout="2.40",
              slopein="2", loaded="0.48", empty="0.32", kappa="0.40", subsidy="0", beta="1")
OVERRIDES = [{}, {"kappa": "1.20"}, {"high": "2.40"}, {"back": "2.20"},
             {"back": "0.95", "kappa": "0.15"}]
COUNTS = ("cs_out", "cs_in", "cs_total", "empty_in_peak", "loaded_out", "loaded_in",
          "loaded_out_peak", "loaded_in_peak", "empty_out", "empty_in", "paid", "profit")


def require(test, explanation):
    if not test:
        raise ValueError(explanation)


def read(file):
    return json.loads(file.read_text(encoding="utf-8"), parse_float=D)


def table(file, rows):
    with file.open("x", encoding="utf-8-sig", newline="") as out:
        w = csv.DictWriter(out, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def audit(bundle, sid, model, group, high, policy, preflight):
    comp = read(bundle / "records" / (sid + ".json"))
    require(comp["tool"] == "run_model", sid + " unexpected experiment tool")
    sol = comp["result"]["solution"]
    compiled = comp["result"]["compiled"]
    require(compiled["model"] == model == read(bundle / "models" / (sid + ".json")), sid + " inconsistent model")
    if preflight:
        require(model == read(preflight / (sid + ".json")), sid + " different preflight model")
        require(sol == read(preflight / (sid + ".solution.json")), sid + " different preflight result")
    require(sol["status"] == "candidate" and sol["converged"] and sol["checks"]["valid"], sid + " unavailable")
    require(sol["checks"]["residual"] <= LIMIT and sol["checks"]["tolerance"] == LIMIT, sid + " engine tolerance")
    require(max(map(abs, sol["checks"]["residuals"].values())) <= LIMIT, sid + " engine residual")
    require(len(compiled["equations"]) == 713 and len(compiled["unknowns_per_history"]) == 23, sid + " dimensions")
    p = {k: D(v["value"]) for k, v in model["parameters"].items()}
    wanted = {**PARAMS, **OVERRIDES[group], "subsidy": "0.22" if policy else "0"}
    require(p == {k: D(v) for k, v in wanted.items()}, sid + " parameter mismatch")
    require(model["periods"] == 5 and model["series"] == {"run": [0, 1, 1, 1, 1]}, sid + " horizon")
    require(D(model["states"]["x"]["initial"]) == D("0.55"), sid + " initial fleet")
    require(all(x["expression"] == "0" and x["discount"] == 1 for x in compiled["terminal_payoffs"])
            and len(compiled["terminal_payoffs"]) == 2, sid + " terminal or discount")
    process = model["process"]
    stay = D("0.875") if high else D("0.5")
    matrix = [[0, D("0.5"), D("0.5")], [0, stay, 1-stay], [0, 1-stay, stay]]
    require(process["initial"] == 0 and process["values"] == {"peak": [0, 1, 0]}, sid + " initial process")
    require([[Q(z) for z in row] for row in process["transition"]] == matrix, sid + " transition")
    ht = {h["id"]: h for h in compiled["histories"]}
    ns = {n["id"]: n for n in sol["candidate"]["nodes"]}
    require(set(ht) == set(ns) == set(range(31)), sid + " tree IDs")
    require(len(compiled["histories"]) == len(sol["candidate"]["nodes"]) == 31, sid + " tree count")
    wt, paths = {}, {}
    totals = {k: D(0) for k in COUNTS}
    by_date = {i: dict.fromkeys(COUNTS, D(0)) for i in range(1, 5)}
    mass, peaks = Counter(), Counter()
    binding, weak, diag, history = set(), [], Counter(), []
    residual = defaultdict(D)

    def near(tag, err):
        residual[tag] = max(residual[tag], abs(err))
        require(abs(err) <= LIMIT, f"{sid} node {i} {tag} {err}")

    def mu(index, key):
        return ns[index]["multipliers"]["mu_operator_" + key]

    for i in range(31):
        h, n = ht[i], ns[i]
        t, z, father = h["period"], h["shock"], h["parent"]
        run, peak = int(t > 0), int(z == 1)
        require(h["exogenous"] == {"run": run, "peak": peak}, sid + " information")
        if i == 0:
            require((t, z, father, h["conditional_probability"]) == (0, 0, None, 1), sid + " preparation")
            wt[i], paths[i] = D(1), ""
        else:
            require(father < i and i in ht[father]["children"] and t == ht[father]["period"] + 1,
                    sid + " edge")
            pr = matrix[ht[father]["shock"]][z]
            require(pr > 0 and pr == h["conditional_probability"], sid + " conditional probability")
            wt[i], paths[i] = wt[father] * pr, paths[father] + ("H" if peak else "L")
        children = h["children"]
        require(sorted(ht[j]["shock"] for j in children) == ([1, 2] if t < 4 else []), sid + " children")
        require(all(ht[j]["parent"] == i for j in children), sid + " parent linkage")
        mass[t] += wt[i]
        peaks[t] += peak * wt[i]
        v, x = n["values"], n["states"]["x"]
        nx, qo, qi, eo, ei = (v[k] for k in ("next_x", "qo", "qi", "eo", "ei"))
        parent_stock = D("0.55") if father is None else ns[father]["values"]["next_x"]
        require(x == parent_stock, sid + " inheritance")
        if t <= 1:
            near("initial", x - D("0.55"))
        if t == 0:
            near("preparation", max(abs(val) for key, val in v.items() if key != "next_x"))
        if t == 4:
            near("end_empty", max(abs(eo), abs(ei)))
        a, b = p["high"] if peak else p["low"], p["back"]
        bo, bi = p["slopeout"], p["slopein"]
        cq, ce, k, sub = p["loaded"], p["empty"], p["kappa"], p["subsidy"]
        fare_o, fare_i = a - bo*qo, b - bi*qi
        slacks = dict(qo_nonnegative=qo, qi_nonnegative=qi, eo_nonnegative=eo, ei_nonnegative=ei,
                      station=x-qo-eo, attraction=1-x-qi-ei, outfare=fare_o, infare=fare_i)
        for key, gap in slacks.items():
            dual = mu(i, key)
            near("primal", min(gap, D(0)))
            near("dual", min(dual, D(0)))
            near("complementarity", gap*dual)
            if abs(gap) <= LIMIT:
                binding.add((i, "operator." + key))
                if abs(dual) <= LIMIT:
                    weak.append([i, key])
        for cap, lower, other, price in (("station","qo_nonnegative","eo_nonnegative","outfare"),
                                        ("attraction","qi_nonnegative","ei_nonnegative","infare")):
            if all(abs(slacks[key]) <= LIMIT for key in (cap, other)) and min(abs(slacks[lower]), abs(slacks[price])) <= LIMIT:
                diag["potential_dependent_active"] += 1
        near("fleet_bounds", min(x, nx, 1-x, 1-nx, D(0)))
        near("station_stock", nx - (x-run*(qo+eo)+run*(qi+ei)))
        near("attraction_stock", (1-nx) - ((1-x)-run*(qi+ei)+run*(qo+eo)))
        near("fare", v["po"]-run*fare_o)
        near("fare", v["pi"]-run*fare_i)
        payment = sub*ei if peak and run else D(0)
        near("subsidy", v["paid"]-payment)
        receipts = qo*fare_o + qi*fare_i - cq*(qo+qi)
        cost = ce*(eo+ei) + k*(eo*eo+ei*ei)/2 - payment
        near("receipts", v["receipts"]-receipts)
        near("cost", v["cost"]-cost)
        profit = run*(receipts - cost)
        # Reintegrate each inverse demand, then subtract observed fare revenue.
        cs_o = run*(a*qo-bo*qo*qo/2-v["po"]*qo)
        cs_i = run*(b*qi-bi*qi*qi/2-v["pi"]*qi)
        near("cs_out", cs_o - run*bo*qo*qo/2)
        near("cs_in", cs_i - run*bi*qi*qi/2)
        near("cs_account", cs_o+cs_i-v["cs"])
        stats = dict(cs_out=cs_o, cs_in=cs_i, cs_total=cs_o+cs_i, empty_in_peak=peak*ei,
                     loaded_out=qo, loaded_in=qi, loaded_out_peak=peak*qo, loaded_in_peak=peak*qi,
                     empty_out=eo, empty_in=ei, paid=payment, profit=profit)
        if t:
            for key in COUNTS:
                totals[key] += wt[i]*stats[key]
                by_date[t][key] += wt[i]*stats[key]
        history.append(dict(scenario=sid, node=i, period=t, path=paths[i] or "D", probability=wt[i],
                            station_start=x, station_end=nx, fare_out=v["po"], fare_in=v["pi"], **stats))
        # Original company derivatives after eliminating the two book-keeping quantities.
        bal = mu(i, "balance")
        near("receipt_dual", mu(i, "netreceipts")-run)
        near("cost_dual", mu(i, "netcost")+run)
        near("account_dual", n["multipliers"]["mu_riders_surplus"]-1)
        derivatives = {
            "qo": run*(a-2*bo*qo-cq-bal)-mu(i,"station")-bo*mu(i,"outfare"),
            "qi": run*(b-2*bi*qi-cq+bal)-mu(i,"attraction")-bi*mu(i,"infare"),
            "eo": run*(-ce-k*eo-bal)-mu(i,"station"),
            "ei": run*(-ce-k*ei+peak*sub+bal)-mu(i,"attraction"),
        }
        for choice, derivative in derivatives.items():
            near("stationarity", derivative + mu(i,choice+"_nonnegative")-2*(1-run)*v[choice])
        continuation = sum(ht[j]["conditional_probability"] * (mu(j,"station")-mu(j,"attraction")+mu(j,"balance"))
                           for j in children)
        near("euler_terminal" if t == 4 else "euler", continuation-bal)

    require(len(set(paths.values())) == 31, sid + " duplicate path")
    require([mass[t] for t in range(5)] == [1]*5 and [peaks[t] for t in range(1,5)] == [D("0.5")]*4, sid + " marginals")
    require(binding == {(r["node"], r["constraint"]) for r in sol["checks"]["binding"]}, sid + " binding")
    utility = sol["candidate"]["utilities"]
    near("riders_utility", utility["riders"] - totals["cs_total"])
    near("operator_utility", utility["operator"] - totals["profit"])
    near("fiscal", totals["paid"]-sub*totals["empty_in_peak"])
    details = dict(engine=sol["checks"]["residual"], iterations=sol["solver"]["iterations"],
                   max_abs=max(residual.values()), residuals=dict(residual), binding=len(binding),
                   weak=weak, potential_dependent_active=diag["potential_dependent_active"],
                   peak_probability=[peaks[t] for t in range(1,5)])
    summary = dict(scenario=sid, recorded_cs=utility["riders"], **totals)
    dates = [dict(scenario=sid, period=t, **values) for t,values in by_date.items()]
    return summary, dates, history, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight", type=Path)
    args = parser.parse_args()
    contents, report = read(args.bundle / "study.json"), read(args.bundle / "results.json")
    scenarios = {s["id"]: s["model"] for s in contents["scenarios"]}
    claims = {c["id"]: c for c in report["claims"]}
    require(len(contents["scenarios"]) == len(scenarios) == 20 and len(report["claims"]) == len(claims) == 10,
            "scenario or claim count")
    require(report["econspec_version"] == "2.6.0" and not report["formal_proof"], "version or evidence")
    totals, periods, nodes, comparisons, diagnostics = [], [], [], [], {}
    for g in range(5):
        for regime in ("low","high"):
            key = f"g{g}_{regime}"
            for policy in (False,True):
                sid = key + ("_policy" if policy else "_base")
                full, dates, hist, detail = audit(args.bundle, sid, scenarios[sid], g, regime=="high",
                                                  policy, args.preflight)
                totals.append(full)
                periods.extend(dates)
                nodes.extend(hist)
                diagnostics[sid] = detail
            base, treated = totals[-2:]
            delta = {name: treated[name]-base[name] for name in ("recorded_cs",)+COUNTS}
            d = delta["recorded_cs"]
            sign = "positive" if d>EPS else "negative" if d<-EPS else "ambiguous"
            expected = {"positive":"candidate_supported", "negative":"candidate_refuted",
                        "ambiguous":"undetermined"}[sign]
            claim = claims[key+"_increase"]
            require(claim["op"]=="gt" and D(claim["tolerance"])==EPS and claim["status"]==expected
                    and Q(claim["difference"])==Q(d) and claim["evidence"]=="first_order_candidate"
                    and not claim["formal_proof"], key + " exact contrast")
            for hand, source in (("left", treated), ("right", base)):
                observed = claim[hand]
                require(observed["scenario"]==source["scenario"] and observed["path"]==["utilities","riders"]
                        and D(observed["value"])==source["recorded_cs"], key + " coordinate")
                refs = [r for r in claim["equations"] if r["scenario"]==source["scenario"]]
                require(len({r["reference"] for r in refs})==23 and all(len(r["locations"])==31 for r in refs),
                        key + " references")
            require(abs(d-delta["cs_total"])<=LIMIT, key + " contrast crosscheck")
            comparisons.append(dict(group=f"G{g}", rho="0" if regime=="low" else "3/4",
                                    status=claim["status"], sign=sign, **delta))
    out = args.output
    out.mkdir()
    table(out/"summary.csv", totals)
    table(out/"effects.csv", comparisons)
    table(out/"periods.csv", periods)
    table(out/"history.csv", nodes)
    summary = dict(scenarios=len(totals), pairs=len(comparisons), histories=len(nodes),
                   engine_max=max(r["engine"] for r in diagnostics.values()),
                   audit_max=max(r["max_abs"] for r in diagnostics.values()),
                   binding=sum(r["binding"] for r in diagnostics.values()),
                   weak=sum(len(r["weak"]) for r in diagnostics.values()),
                   operational_weak=sum(i!=0 for r in diagnostics.values() for i,_ in r["weak"]),
                   potential_dependent_active=sum(r["potential_dependent_active"] for r in diagnostics.values()),
                   preflight_equality=bool(args.preflight))
    (out/"audit.json").write_text(json.dumps(dict(summary=summary,diagnostics=diagnostics),
                                             indent=2, default=str)+"\n",encoding="utf-8")
    print(json.dumps(summary, default=str))
    for r in comparisons:
        print(r["group"], r["rho"], r["sign"],
              " ".join(f"{k}={r[k]:+.8f}" for k in ("cs_out","cs_in","recorded_cs","empty_in_peak",
                                                        "loaded_out","loaded_in","loaded_out_peak","loaded_in_peak")))


if __name__ == "__main__":
    main()
