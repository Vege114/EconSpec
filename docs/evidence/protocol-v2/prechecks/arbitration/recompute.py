"""Private pre-distribution arbitration. Read committed JSON as data only.
Run with python3 -I -B, after checking the public verifier and commitments.
This is a partial economic recalculation, independent of both previous programs.
No imports from experiment, referee, holdout, or public verifier.
"""
from pathlib import Path
from decimal import Decimal as D, getcontext
from collections import Counter
from hashlib import sha256
import json
import re

getcontext().prec = 80
if not __debug__:
    raise RuntimeError("Checks require assertions.")
root = Path(__file__).resolve().parents[2]
bank = root / "output" / "private-holdout-v2"
manifest = root / "docs" / "evidence" / "protocol-v2" / "commitments.json"
assert sha256(manifest.read_bytes()).hexdigest() == "94384fe44c0f8793496320e00f76af26c9cca8e8c9045f67bd83be97afbff295"
index = json.loads(manifest.read_bytes())
salts = json.loads((bank / "salts.json").read_bytes())
assert len(set(salts.values())) == len(salts) == 723
assert all(re.fullmatch("[a-f0-9]{64}", s) for s in salts.values())


def read_bound(name, digest):
    path = bank / name
    assert path.is_file() and not path.is_symlink()
    raw = path.read_bytes()
    tag = b"econspec.holdout.commitments.v2\0" + name.encode("ascii") + b"\0"
    assert sha256(tag + bytes.fromhex(salts[name]) + raw).hexdigest() == digest
    return raw


for file, digest in index["artifacts"].items():
    read_bound(file, digest)

def near(x, y):
    assert abs(x-y) < D("1e-70"), (x, y)


def complete(f, parameters, t):
    if f == "c06":
        w, p, v, z, u, b = parameters
        assert 0 < p < 1 and min(w,v,z,u,b,t)>0 and u != v
        # (z+vs)(t+us) - b(w-s)[p v(t+us)+(1-p)u(z+vs)] = 0
        g = p*v*t + (1-p)*u*z
        a2 = (1+b)*u*v
        a1 = z*u + t*v - b*(w*u*v-g)
        a0 = z*t - b*w*g
        s = D(0) if a0>=0 else ((a1*a1-4*a2*a0).sqrt()-a1)/(2*a2)
        c, bad, good = w-s, z+v*s, t+u*s
        assert s>=0 and min(c,bad,good)>0
        marginal = b*(p*v/bad+(1-p)*u/good)-1/c
        if s==0:
            assert marginal<=0
        else:
            near(marginal, 0)
        if z==t:
            near(bad-z, v*s)
            near(good-z, u*s)
            near(good-bad, (u-v)*s)
        return dict(s=s,c=c,bad=bad,good=good)
    if f == "c14":
        l0, a0, l1, a1, rate, yes, no, label0, label1 = parameters
        assert (yes,no,label0,label1)==(1,0,0,1) and rate>0 and a0!=a1
        def equilibrium(l,a):
            assert l>0 and a>0
            # Put x = sqrt(l). The profit maximum is at x = a/(2*w).
            x = l.sqrt()
            w = a / (2*x)
            pi = a*a/(4*w)
            c = pi+w*l
            near((a/(2*w))**2,l)
            near(c,a*x)
            return w,pi,c
        w0,pi0,c0 = equilibrium(l0,a0)
        w1,pi1,c1 = equilibrium(l1,a1)
        gain = (c1-c0)/rate-t
        if l0==l1:
            near(gain, (a1-a0)*l0.sqrt()/rate-t)
        return dict(w0=w0,w1=w1,pi0=pi0,pi1=pi1,gain=gain,accept=yes if gain>0 else no)
    if f == "c12":
        k0, date0, a, r, date1, z, g, b, b_confirm, theta = parameters
        assert (date0,date1)==(0,1) and b==b_confirm and 0<=t<1
        wealth = a*k0**r
        bq = b*b*theta
        c0 = wealth/(1+g*(b+bq))
        k1 = wealth-c0
        y = z*k1**g
        tax = t*y
        c1 = (y-tax)*b/(b+bq)
        k2 = y-tax-c1
        assert min(c0,c1,k1,k2)>0
        near(b/c1,bq/k2)
        near(1/c0,b/c1*(1-t)*g*y/k1)
        return dict(c0=c0,k1=k1,c1=c1,k2=k2,tax=tax)
    if f == "c15":
        a,b,X,Y,U,V,k = parameters
        x,y,u,v = X-t,Y+k*t,U+t,V-k*t
        assert min(x,y,u,v)>0 and 0<a<1 and 0<b<1
        p = (Y+V-((1-a)*y+(1-b)*v))/((1-a)*x+(1-b)*u)
        I,J = p*x+y,p*u+v
        Ax,Ay,Bx,By = a*I/p,(1-a)*I,b*J/p,(1-b)*J
        assert min(p,Ax,Ay,Bx,By)>0
        near(Ax+Bx,X+U)
        near(Ay+By,Y+V)
        near(Ay-y,-p*(Ax-x))
        return dict(p=p,Ax=Ax,By=By,incomeA=I,net_y_A=Ay-y)
    if f == "c17":
        asset,w,lower,A,two,B,two2 = parameters
        assert lower==0 and two==two2==2 and A!=B and min(A,B,w)>0 and 0<t<1
        net = w*(1-t)
        x,y = net/A,net/B
        transfer = w*t*(x+y)/2
        cx,cy = asset+net*x+transfer,asset+net*y+transfer
        near(cx+cy,2*asset+w*(x+y))
        return dict(hoursA=x,hoursB=y,cA=cx,cB=cy,rebate=transfer)
    if f == "c23":
        w,p,R,y,b = parameters
        assert 0<p<1 and 0<t<1 and min(w,R,y,b)>0
        gross = R*(1-t)/p
        c = (w+y/gross)/(1+b*p)
        s = w-c
        assert 0<s<w
        d = y+gross*s
        fee = R*s-p*(d-y)
        near(fee,t*R*s)
        near(1/c,p*b*gross/d)
        return dict(c=c,d=d,s=s,gross=gross,fee=fee)
    raise ValueError(f)


def counterexamples(f,params,t,hi):
    if f=="u06":
        p0,q0,M,X,Y=params
        assert p0==q0==1 and M==X+Y and min(X,Y)>0 and t>1
        # U_sigma=[X^(1/sigma)*x^rho + Y^(1/sigma)*y^rho]/rho, rho=1-1/sigma.
        # Strictly concave and increasing on the whole nonnegative orthant.
        def bundle(p,sigma):
            x = M*X/(p*X+Y*p**sigma)
            y = M-p*x
            assert min(x,y)>0
            near(X*y,p**sigma*Y*x)
            return dict(x=x,y=y,outlay=p*x,share=p*x/M)
        for sigma in [2,3]:
            old=bundle(p0,sigma)
            near(old["x"],X)
            near(old["y"],Y)
        return [bundle(t,sigma) for sigma in [2,3]]
    if f=="u05":
        N,m,L=params
        assert N>m>0 and 0<L<t<=hi
        # Both worlds use one fixed distribution for the two thresholds.
        ans=[]
        for top in (hi+D("0.5"),4*hi):
            S=(N-m)*L+m*top
            assert top>hi
            ans.append(dict(top=top,mean=S/N,sum=S,topShare=top/S))
        return ans
    if f=="i01":
        money,=params
        assert money>0 and t>0
        return [dict(cA=money+a*t,cB=money+(1-a)*t,gap=(2*a-1)*t) for a in (D("0.4"),D("0.6"))]
    if f=="i02":
        zero,w,lb,R,one,prior,b=params
        assert zero==lb==0 and one==1 and min(w,R,prior,b)>0
        ans=[]
        for expectation in (prior,t):
            s=max(D(0),(b*w-expectation/R)/(1+b))
            c0,c1=w-s,t+R*s
            assert min(c0,c1)>0
            ans.append(dict(s=s,c0=c0,c1=c1,u=c0.ln()+b*c1.ln()))
        return ans
    if f=="i03":
        gain,=params
        assert min(gain,t)>0
        ans=[]
        for a in (D("0.2"),D("0.8")):
            welfare=a*gain-(1-a)*t
            ans.append(dict(welfare=welfare,approve=int(welfare>0),threshold=a*gain/(1-a)))
        assert ans[0]['approve']==0 and ans[1]['approve']==1
        return ans
    if f=="i04":
        liters,unit,rev=params
        tax=liters*t
        profit=rev-liters*unit-tax
        assert min(liters,unit,rev,tax)>0
        return [dict(net=profit+rebate,receipts=tax-rebate,rebate=rebate,profit=profit,tax=tax)
                for rebate in (0,tax)]
    if f=="i12":
        inputs,price,cost=params
        assert min(inputs,price,cost,t)>0
        ans=[dict(rate=k,output=k*inputs,bill=t*k*inputs,profit=((price+t)*k-cost)*inputs)
             for k in (D("0.2"),D("0.8"))]
        assert ans[0]['profit']<0<ans[1]['profit']
        return ans
    raise ValueError(f)


def evaluate(statement,base,alt):
    change = re.fullmatch(r"另一情景的 (\w+) 严格(高|低)于基准。",statement)
    if change:
        k,sign=change.groups()
        delta=alt[k]-base[k]
        return (delta if sign=="高" else -delta)
    relative = re.fullmatch(r"(\w+) 的变动绝对值(大|小)于其基准绝对值的 (\d+)%。",statement)
    assert relative,statement
    k,sign,p=relative.groups()
    diff=abs(alt[k]-base[k])-D(p)/100*abs(base[k])
    return diff if sign=="大" else -diff


def main():
    questions={}
    families=Counter()
    rubric={}
    syntax={}
    focus={"c06","c12","c14","c15","c17","c23","i01","i02","i03","i04","i12","u05","u06"}
    cases={}
    flags={"R1":[],"R2":[]}
    num=re.compile(r"(?<![a-zA-Z])\d+(?:\.\d+)?")
    for row in index["items"]:
        key=row["id"]
        assert key not in questions
        q=json.loads(read_bound("questions/"+key+".json",row["question"]))
        r=json.loads(read_bound("references/"+key+".json",row["reference"]),parse_float=D)
        assert q["id"]==r["id"]==key
        questions[key]=(q,r)
        f=r["family"]
        families[f]+=1
        assert rubric.setdefault(f,r["assumptions"])==r["assumptions"]
        if f in focus:
            assert syntax.setdefault(f,num.sub("#",q["prompt"]))==num.sub("#",q["prompt"])
    assert len(questions)==360 and len(families)==48
    all_errors=[]
    all_margins=[]
    direct_errors=[]
    direct_margins=[]
    for key,(q,r) in sorted(questions.items()):
        f=r["family"]
        if f not in focus:
            continue
        *params,lo,hi=map(D,num.findall(q["prompt"]))
        assert hi>lo
        record=cases[key]={"family":f,"input":params+[lo,hi]}
        if f.startswith("c"):
            assert r["status"]=="solved"
            if f=="c14" and params[0]==params[2]:
                flags["R1"].append(key)
                record["issue"]="R1"
            if f=="c06":
                assert params[3]!=hi
                if params[3]==lo:
                    flags["R2"].append(key)
                    record["issue"]="R2"
            base=complete(f,params,lo)
            alt=complete(f,params,hi)
            computed={prefix+"_"+k:v for run,prefix in ((base,"base"),(alt,"alt")) for k,v in run.items()}
            margins=[evaluate(statement,base,alt) for statement in q["claims"]]
            assert all(m!=0 for m in margins)
            verdicts=[m>0 for m in margins]
            assert verdicts==r["claims"] and set(q["fields"])==set(r["values"])==set(computed)
            errors=[abs(v-r["values"][k]) for k,v in computed.items()]
            assert max(errors)<D("1e-10")
            all_errors.extend(errors)
            all_margins.extend(map(abs,margins))
            if "issue" in record:
                direct_errors.extend(errors)
                direct_margins.extend(map(abs,margins))
            record.update(values=computed,claims=verdicts,claim_margins=margins,max_error=max(errors))
        else:
            assert r["status"]==("clarify" if f.startswith("i") else "unsupported")
            assert r["values"]=={} and r["claims"]==[]
            base,alt=[counterexamples(f,params,t,hi) for t in (lo,hi)]
            assert alt[0]!=alt[1]
            if f=="i02":
                assert lo==params[5] and base[0]==base[1]
            else:
                assert base[0]!=base[1]
            if f=="u05":
                assert base==alt
            record.update(base=base,alt=alt)
    assert len(flags["R1"])==1 and len(flags["R2"])==4 and len(cases)==95
    summary=dict(total_checked=len(questions),families=len(families),in_scope=len(cases),
                 family_counts={f:families[f] for f in sorted(focus)},
                 numerical_fields=len(all_errors),max_error=max(all_errors),
                 claims=len(all_margins),min_margin=min(all_margins),
                 flagged_numerical_fields=len(direct_errors),flagged_max_error=max(direct_errors),
                 flagged_claims=len(direct_margins),flagged_min_margin=min(direct_margins))
    print(json.dumps(dict(summary=summary,flags=flags,cases=cases),ensure_ascii=False,sort_keys=True,indent=2,default=str))


if __name__=="__main__":
    main()
