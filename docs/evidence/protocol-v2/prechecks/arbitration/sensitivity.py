"""Private. Post-unblinding diagnostics, with no contact with the official scorer.
The inputs are locked, complete-stratum outcomes, one row per question and system.
Each row is (family, question, system, A_pass, B_pass), with two booleans.
Calling this file as a program runs only internal synthetic checks.
"""
from fractions import Fraction as F

ISSUES = {"c14": {"H3fd1ab7ac2c654cb"},
          "c06": {"H192f72859b78c9ab", "H71db68ccbdc35d48",
                  "H7e228ce53218a26d", "H9420965a27cd7eb3"}}
FAMILIES = tuple("c%02d" % k for k in range(1, 25))
SYSTEMS = ("S1","S2")
if not __debug__:
    raise RuntimeError("Input validation requires assertions.")


def sensitivity(locked_rows):
    table = {f:{} for f in FAMILIES}
    owners = {}
    for f,key,s,a,b in locked_rows:
        assert f in table and s in SYSTEMS and isinstance(key,str) and key
        assert owners.setdefault(key,f)==f
        assert type(a) is bool and type(b) is bool
        unit = table[f].setdefault(key,{})
        assert s not in unit
        unit[s]=int(b)-int(a)
    assert len(owners)==240
    main,zero,omit = [],[],[]
    for f in FAMILIES:
        items=table[f]
        excluded=ISSUES.get(f,set())
        assert len(items)==10 and excluded<=items.keys()
        assert all(set(systems)==set(SYSTEMS) for systems in items.values())
        total=sum(v for row in items.values() for v in row.values())
        retained=sum(v for key,row in items.items() if key not in excluded for v in row.values())
        main.append(F(total,20))
        zero.append(F(retained,20))
        omit.append(F(retained,2*(10-len(excluded))))
    d,z,r=[sum(vec)/24 for vec in (main,zero,omit)]
    h=F(5,240)
    assert abs(d-z)<=h and abs(r-z)<=h and abs(d-r)<=2*h
    return dict(original=d,zero_contribution=z,omit_reweight=r,
                unconstrained_low=z-h,unconstrained_high=z+h)


def synthetic():
    def rows(mode):
        for f in FAMILIES:
            affected=sorted(ISSUES.get(f,set()))
            keys=affected+[f+"-test-"+str(i) for i in range(10-len(affected))]
            for key in keys:
                for s in SYSTEMS:
                    d=mode(f,key in affected,s)
                    yield f,key,s,d<0,d>0
    for sign in (-1,1):
        x=sensitivity(rows(lambda f,flag,s: sign*int(flag)))
        assert x["original"]==sign*F(5,240) and x["zero_contribution"]==x["omit_reweight"]==0
        x=sensitivity(rows(lambda f,flag,s: -sign if flag else sign))
        assert x["omit_reweight"]==sign and x["original"]==sign*(1-F(10,240))
        x=sensitivity(rows(lambda f,flag,s: sign*int(f=="c06" and not flag and s=="S1")))
        assert x["original"]==sign*F(6,480) and x["omit_reweight"]==sign*F(1,48)
    healthy=list(rows(lambda *_:0))
    assert sensitivity(healthy)["original"]==0
    for bad in [healthy[:-1], healthy+[healthy[0]], [(*healthy[0][:3],1,False)]+healthy[1:]]:
        try:
            sensitivity(bad)
        except AssertionError:
            continue
        raise AssertionError("Invalid synthetic data accepted")
    print("Synthetic sensitivity checks passed. No experimental responses loaded.")


if __name__=="__main__":
    synthetic()
