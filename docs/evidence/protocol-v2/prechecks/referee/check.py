"""Private independent review. No imports from study or custodial code. Run with python3 -I -B check.py."""
from decimal import Decimal as D, getcontext
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

getcontext().prec=66
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
SEALED=HERE.parent/'private-holdout-v2'
PUB=BASE/'docs'/'evidence'/'protocol-v2'
PIN='94384fe44c0f8793496320e00f76af26c9cca8e8c9045f67bd83be97afbff295'
Z,O=D(0), D(1)
def insist(condition,hint='failed'):
    if not condition: raise ArithmeticError(hint)
def digest(blob):
    return sha256(blob).hexdigest()
def read(p):
    insist(not p.is_symlink() and p.is_file(),str(p))
    return p.read_bytes()
def unique(pairs):
    d=dict(pairs)
    insist(len(d)==len(pairs),'duplicate key')
    return d
def parse(b):
    return json.loads(b,parse_float=D,object_pairs_hook=unique)
def committed():
    m=read(PUB/'commitments.json')
    insist(digest(m)==PIN)
    manifest=parse(m)
    insist(manifest['algorithm']=='sha256' and manifest['schema']=='econspec.holdout.commitments.v2')
    insist(not any(p.is_symlink() for p in (HERE.parent,SEALED,SEALED/'questions',SEALED/'references')))
    salt=parse(read(SEALED/'salts.json'))
    files=dict(manifest['artifacts'])
    insist(set(files)=={'audit.py','build.py','handoff.md'})
    ids=set()
    for t in manifest['items']:
        k=t['id']; insist(re.fullmatch(r'H[0-9a-f]{16}',k) and k not in ids)
        ids.add(k)
        for a in ('question','reference'):
            files[a+'s/'+k+'.json']=t[a]
    insist(len(ids)==360 and set(salt)==set(files) and len(set(salt.values()))==len(files)==723)
    data={}
    for name,expected in files.items():
        raw=read(SEALED/name)
        insist(re.fullmatch('[a-f0-9]{64}',salt[name]))
        h=sha256()
        for chunk in (b'econspec.holdout.commitments.v2',bytes([0]),name.encode('ascii'),bytes([0]),bytes.fromhex(salt[name]),raw):
            h.update(chunk)
        insist(h.hexdigest()==expected,name)
        if name.endswith('.json'): data[name]=raw
    for k in sorted(ids):
        yield k,parse(data['questions/'+k+'.json']),parse(data['references/'+k+'.json'])
def near(x,y):
    insist(abs(x-y)<D('1e-48')*max(O,abs(x),abs(y)),(x,y))
def optimum(f,lo,hi):
    # The nonnegative set for these functions is an initial interval.
    lo,hi=D(lo),D(hi)
    insist(lo<hi)
    if f(lo)<=0: return lo
    if f(hi)>=0: return hi
    for _ in range(225):
        mid=(lo+hi)/2
        if f(mid)>0: lo=mid
        else: hi=mid
    x=(lo+hi)/2
    near(f(x),Z)
    return x
def interior(*xs):
    insist(min(xs)>0,xs)
def solve(n,v,h):
    # v is the numerical text of the original prompt, stripped of its final two scenarios.
    # All 24 cases derive from the printed economic problems, never from the stored values.
    if n==1:
        w,z,b,r=v
        c=optimum(lambda c:z+r*(w-c)-b*r*c,0,min(w+h,w+z/r))
        s=w-c; d=z+r*s
        interior(c,d)
        m=max(Z,O/c-b*r/d)
        near(m*(s+h),Z)
        return dict(s=s,c=c,d=d,m=m)
    if n==2:
        _,w,a,b,_,r,_,q=v
        # Present consumption in years 0 and 1 combined is X.
        X=optimum(lambda X:(O+a)*(w-X)-b*X,0,w-h/r)
        c0=X/(1+a); c1=r*(X-c0); d=r*(w-X); s=w-c0; c2=q*d
        interior(c0,c1,c2,s,d)
        near(r*s,c1+d); near(O/c0,a*r/c1)
        near((d-h)*(a/c1-b/d),Z)
        return dict(c0=c0,c1=c1,c2=c2,s=s,d=d)
    if n==3:
        w,_,r,z,b=v
        c=optimum(lambda c:z+r*(1-h)*(w-c)-b*r*(1-h)*c,0,w)
        x=w-c; tax=r*x*h; d=z+r*x-tax
        interior(c,d)
        return dict(x=x,c=c,d=d,tax=tax)
    if n==4:
        w,z,p,a,b=v
        # FOC multiplied by c*x*d is quadratic, with just one positive root.
        A=p*h*(1+a+b); B=p*z*(1+a)-w*h*(a+b)
        x=(2*a*w*z)/(B+(B*B+4*A*a*w*z).sqrt())
        c=w-p*x; d=z+h*x
        interior(c,x,d)
        near(p/c,a/x+b*h/d)
        return dict(x=x,c=c,d=d,proceeds=d-z)
    if n==5:
        w,p,l,_,L=v; near(L,l)
        # Choose uninsured loss U = good - bad.
        F=w-h*l
        u=optimum(lambda u:(1-p)*h*(F-(1-h)*u)-p*(1-h)*(F+h*u),0,l)
        good=F+h*u; bad=good-u
        interior(good,bad)
        return dict(x=l-u,bad=bad,good=good,eu=p*bad.ln()+(1-p)*good.ln())
    if n==6:
        w,p,a,z,b,u=v
        c=optimum(lambda c:1-c*u*(p*a/(z+a*(w-c))+(1-p)*b/(h+b*(w-c))),0,w)
        s=w-c; bad=z+a*s; good=h+b*s
        interior(c,bad,good)
        return dict(c=c,s=s,bad=bad,good=good)
    if n==7:
        a,b,c,d,u,vv=v
        # Lending household Euler equation inverts the loan supply.
        m=lambda L:vv*c-(1+vv)*L
        L=optimum(lambda L:b*m(L)-d*(L+u*(a+L)),0,min(h,vv*c/(1+vv)))
        R=d/m(L)
        A0=a+L; A1=b-R*L; B0=c-L; B1=d+R*L
        interior(A0,A1,B0,B1,L,R)
        near(B1,vv*R*B0)
        insist(A1-u*R*A0>=-D('1e-50')); near((h-L)*(A1-u*R*A0),Z)
        return dict(R=R,loan=L,A0=A0,A1=A1,B0=B0,B1=B1)
    if n==8:
        a,b,Y,W,_,e,f,r=v
        # Choose the first harvest consumed. Value the physical displacement at the two prices.
        C=optimum(lambda C:r*(a-C+f)-e*(b-W-e*(Y-C)),max(0,Y-h),Y)
        x=Y-C; p=a-C; q=b-W-e*x
        interior(C,p,q)
        rent=e*x*q/r-x*(p+f)
        near(rent*(h-x),Z)
        return dict(x=x,p=p,q=q,rent=rent)
    if n==9:
        S,a,b,c,d,_,r=v
        x=lambda mu:max(Z,(a-c-mu)/2)
        y=lambda mu:max(Z,(b-d-r*mu/h)/2)
        mu=optimum(lambda mu:x(mu)+y(mu)/h-S,0,max(a-c,(b-d)*h/r))
        X,Y=x(mu),y(mu)
        interior(mu,X,Y); near(X+Y/h,S)
        return dict(x=X,y=Y,value=X*(a-X-c)+Y*(b-Y-d)/r,scarcity=mu)
    if n==10:
        H,w,z,A,l,b=v
        p=w*(1-h)
        work=optimum(lambda k:p*(l+H-k)-b*(z+p*k),0,H)
        x=H-work
        c=z+p*work; future=A*(l+x)
        interior(c,future)
        return dict(x=x,c=c,future=future,revenue=w*work+z-c)
    if n==11:
        k,_,a,_,delta,b,_,r=v
        old=(1-delta)*k
        i=lambda q:max(Z,(q-1)/a)
        q=optimum(lambda q:h-b*(old+i(q))-r*q,0,h/r)
        I=i(q); K=old+I
        near(r*q,h-b*K)
        return dict(i=I,K=K,q=q,value=K*(h-b*K/2)/r-I*(1+a*I/2))
    if n==12:
        z,_,a,e,_,H,g,d,d2,b=v; near(d,d2)
        W=a*z**e
        c0=optimum(lambda c:W-c-d*g*(1+d*b)*c,0,W)
        k1=W-c0; Y=H*k1**g
        c1=optimum(lambda c:Y*(1-h)-c-d*b*c,0,Y*(1-h))
        k2=Y*(1-h)-c1
        interior(c0,c1,k1,k2)
        near(k1*c1,c0*d*g*Y*(1-h))
        return dict(c0=c0,k1=k1,c1=c1,k2=k2,tax=h*Y)
    if n==13:
        w,z,r,b=v
        s=optimum(lambda s:b*(r+h)*(w-s)-(z+r*s-h*(w-s)),0,w)
        c=w-s; d=z+r*s; e=d-h*c
        interior(c,d,e)
        return dict(s=s,c=c,d=d,surplus=e)
    if n==14:
        L0,A0,L1,A1,r,*_=v
        def economy(L,A):
            w=optimum(lambda w:A*A-4*w*w*L,0,A)
            pi=A**2/(4*w); c=w*L+pi
            near(c,A*L.sqrt())
            return w,pi,c
        w0,pi0,c0=economy(L0,A0); w1,pi1,c1=economy(L1,A1)
        gain=(c1-c0)/r-h
        return dict(w0=w0,w1=w1,pi0=pi0,pi1=pi1,gain=gain,accept=D(gain>0))
    if n==15:
        a,b,x,y,u,w,k=v
        A=x-h; B=y+k*h; X=u+h; Y=w-k*h
        interior(A,B,X,Y)
        p=optimum(lambda p:y+w-(1-a)*(p*A+B)-(1-b)*(p*X+Y),0,100)
        income=p*A+B; Ax=a*income/p; Ay=(1-a)*income; By=(1-b)*(p*X+Y)
        near(Ax+b*(p*X+Y)/p,x+u); near(Ay+By,y+w)
        return dict(p=p,Ax=Ax,By=By,incomeA=income,net_y_A=Ay-B)
    if n==16:
        Y,W,_,a,_,b,_=v
        eA=lambda p:max(Z,Y-p/a); eB=lambda p:max(Z,W-p/b)
        p=optimum(lambda p:eA(p)+eB(p)-h,0,max(Y*a,W*b))
        A=eA(p); B=eB(p)
        near(A+B,h); interior(p)
        return dict(p=p,eA=A,eB=B,payA=p*(A-D('.3')*h),cost=(a*(Y-A)**2+b*(W-B)**2)/2)
    if n==17:
        z,w,_,a,_,b,_=v
        A,B=[optimum(lambda k:w-h*w-slope*k,0,10) for slope in (a,b)]
        transfer=(A+B)*w*h/2
        c=z+w*A+(B-A)*w*h/2; d=z+w*B+(A-B)*w*h/2
        near(c+d,2*z+w*(A+B))
        return dict(hoursA=A,hoursB=B,rebate=transfer,cA=c,cB=d)
    if n==18:
        _,a,m,_,b,k,u,w=v
        insist(m*k<4 and a>u and b>w and h>u)
        pa=lambda q:min(h,(a+m*q+u)/2)
        q=optimum(lambda q:b+k*pa(q)+w-2*q,0,100)
        p=pa(q); x=max(Z,a+m*q-p); y=max(Z,b+k*p-q)
        interior(x,y,p-u,q-w); near(y,q-w)
        return dict(p=p,q=q,x=x,y=y,profitA=x*(p-u))
    if n==19:
        T,w,b,U,_,a,_=v; near(T,U)
        y=optimum(lambda y:b*(T-y)+a*(T-y)-w*(1+h),0,T)
        x=T-y; tax=h*w*x
        interior(x,y)
        return dict(x=x,y=y,subsidy=tax,income=w*(1+h)*x+b*(T-y/2)*y-tax)
    if n==20:
        N,a,b,c,_=v
        Q=optimum(lambda Q:N*(a-b*Q-h)-(b+c)*Q,0,a/b)
        x=Q/N; catch=(a-b*Q)*x
        interior(x,catch)
        profit=(b+c/2)*x*x
        near(profit,catch-x*(h+c*x/2))
        return dict(x=x,total=Q,profit=profit,tax=Q*h)
    if n==21:
        a,g,c,_,b,G,d,_=v; insist(g*G<c*d)
        X=lambda y:min(h,(a+g*y)/c)
        y=optimum(lambda y:b+G*X(y)-d*y,0,100)
        x=X(y); rent=max(Z,a+g*y-c*x)
        near(rent*(h-x),Z); interior(x,y)
        return dict(x=x,y=y,rent=rent,utilityA=x*(rent+c*x/2),utilityB=d*y*y/2)
    if n==22:
        a,u,b,V,w,L,t=v
        insist(u*V<1 and 0<t<1)
        px=lambda q:a*w*(1+h)+u*q
        q=optimum(lambda q:w*b+V*px(q)-q,0,100)
        p=px(q)
        # Use labor clearing and a final-expenditure ratio instead of refund/wealth fixed point.
        Y=lambda X:(L-a*X)/b
        x=optimum(lambda x:t*q*(Y(x)-u*x)-(1-t)*p*(x-V*Y(x)),0,L/a)
        y=Y(x); I=p*(x-V*y)+q*(y-u*x)
        interior(p,q,x-V*y,y-u*x); near(I-w*L,h*w*a*x)
        return dict(px=p,py=q,X=x,Y=y,rebate=I-w*L)
    if n==23:
        w,p,r,z,b=v
        g=(r-r*h)/p
        c=optimum(lambda c:z+g*(w-c)-p*b*g*c,0,w)
        s=w-c; d=z+g*s
        interior(s,c,d)
        fee=r*s-p*(d-z); near(fee,h*r*s)
        return dict(s=s,c=c,d=d,fee=fee,gross=g)
    if n==24:
        a,b,c,u,d,vv=v
        X=lambda p:min(h,max(Z,(p-c)/u))
        Y=lambda p:max(Z,(p-d)/vv)
        p=optimum(lambda p:a-p-b*(X(p)+Y(p)),0,a)
        x=X(p); y=Y(p); shadow=max(Z,p-c-u*x)
        interior(x,y); near(shadow*(h-x),Z)
        return dict(price=p,x=x,y=y,shadow=shadow,profitA=x*(shadow+u*x/2))
    raise ValueError(n)

def missing(n,v,p,q):
    # Construct feasible alternatives preserving the entire given information.
    if n==1:
        W,=v
        return 'cA',[[W+x/2 for x in (p,q)],[W+3*x/4 for x in (p,q)]]
    if n==2:
        _,W,_,r,_,z,b=v; near(z,p)
        s=lambda w:optimum(lambda s:r*b*(W-s)-w-r*s,0,W)
        return 's',[[s(z),s(z)],[s(p),s(q)]]
    if n==3:
        a,=v
        return 'welfare',[[a/10-9*x/10 for x in (p,q)],[9*a/10-x/10 for x in (p,q)]]
    if n==4:
        L,k,Y=v
        return 'net',[[Y-L*(k+t) for t in (p,q)],[Y-L*k for t in (p,q)]]
    if n==5:
        d,a=v
        big=2*a*q.sqrt()/(1-d)
        def growth(K,R):
            K1=d*K+a*R.sqrt()
            return (d*K1+a*R.sqrt()-K1)/K1
        return 'growth',[[growth(K,R) for R in (p,q)] for K in (Z,big)]
    if n==6:
        K,U,c,r=v
        return 'profit',[[K*(U*R*x-c) for x in (p,q)] for R in (r,1/r)]
    if n==7:
        w,f=v; interior(p-w-f,q-w-f)
        return 'wage',[[w+(x-w-f)*weight for x in (p,q)] for weight in (O/4,3*O/4)]
    if n==8:
        Y,N,A=v; insist(A<Y<N)
        return 'units',[[A*Y/N]*2,[A]*2]
    if n==9:
        W,a,b=v
        def choose(r,z): return D(r*(W+z).ln()+(1-r)*(W-b).ln()>(W+a).ln())
        return 'pickB',[[choose(R,x) for x in (p,q)] for R in (O/20,19*O/20)]
    if n==10:
        V,C=v
        def price(T,R):
            return sum(C/(1+R)**j for j in range(1,T+1))+V/(1+R)**T
        return 'price',[[price(T,R) for R in (p,q)] for T in (1,10)]
    if n==11:
        N,P,c=v
        return 'profit',[[(P-c)*x/N-F for x in (p,q)] for F in (Z,P*q/N+1)]
    if n==12:
        I,P,c=v
        return 'profit',[[I*((P+x)*r-c) for x in (p,q)] for r in (O/10,O*9/10)]
    raise ValueError(n)

def outside(n,v,p,q):
    if n==1:
        place,=v
        return '行政取数和机关核发要求超出离线工具',dict(code=place,years=[p,q])
    if n==2:
        Y,=v
        return '两条同观测路径的平均效应',[[p-Y,q-Y],[p-q,Z]]
    if n==3:
        _,_,_,a,_,_=v
        interior(a,p,q)
        return '两种一致组合相对单人偏离收益',[[a,a],[p,q]]
    if n==4:
        lo,hi,k=v; insist(hi>lo>1 and k==2)
        pairs=[[[z/4,3*z/4] for z in (p,q)],[[3*z/4,z/4] for z in (p,q)]]
        for line in pairs:
            for (a,b),z in zip(line,(p,q)):
                for L in range(int(lo),int(hi)+1):
                    near(a*D(L).ln()+b*D(L).ln(),z*D(L).ln())
        return '两种可精确拟合的弹性',pairs
    if n==5:
        N,K,w=v
        return '同时兼容两张表的两组均值',[[((N-K)*w+K*top)/N]*2 for top in (max(p,q)+1,3*max(p,q))]
    if n==6:
        r,s,w,x0,y0=v; near(r*x0+s*y0,w)
        def bundle(xi,price):
            # (x0+xi) log(x+xi) + (y0+xi) log(y+xi), xi>0.
            x=((x0+xi)*(w+xi)-price*xi*(y0+xi))/(price*(w+2*xi))
            y=w-price*x
            interior(x,y)
            near((x0+xi)/(x+xi),price*(y0+xi)/(y+xi))
            return x,y
        for xi in (1,4):
            near(bundle(xi,O)[0],x0); near(bundle(xi,O)[1],y0)
        choices=[[bundle(xi,z) for z in (p,q)] for xi in (1,4)]
        insist(all(a!=b for a,b in zip(*choices)))
        return '两种全非负域严格单调严格凹偏好产生的需求',choices
    if n==7:
        a,=v; insist(a>0 and 0<p<1 and 0<q<1)
        return '单张正概率可实现值',[[Z,a],[Z,a]]
    if n==8:
        y,r=v
        ratios=[(1+g)/(1+r/100) for g in (p,q)]
        insist(y>0 and min(ratios)>1)
        return '发散公比',ratios
    if n==9:
        a,=v
        gains=[]
        for z in (p,q):
            f=lambda i,j:a if i==j else -z
            one=[max(f(1-i,j)-f(i,j),f(i,j)-f(i,1-j)) for i in (0,1) for j in (0,1)]
            interior(*one); gains.append(one)
        return '所有纯策略组合至少一人的严格偏离收益',gains
    if n==10:
        rate,=v; interior(p-rate,q-rate)
        return '任意有限规模再融资一单位的净收益',[p-rate,q-rate]
    if n==11:
        endowment,minimum=v
        deficits=[2*minimum+z-endowment for z in (p,q)]; interior(*deficits)
        return '资源缺口',deficits
    if n==12:
        N,=v
        return '需真实销售干预且未给观察记录，以下仅为要求参数',dict(N=N,prices=[p,q])
    raise ValueError(n)

def judge(sentence,computed):
    key=sentence.split()[1] if sentence.startswith('另一情景') else sentence.split()[0]
    x,y=(computed[pre+'_'+key] for pre in ('base','alt'))
    if sentence==f'另一情景的 {key} 严格高于基准。': margin=y-x
    elif sentence==f'另一情景的 {key} 严格低于基准。': margin=x-y
    else:
        m=re.fullmatch(re.escape(key)+r' 的变动绝对值(大|小)于其基准绝对值的 (\d+)%。',sentence)
        insist(m is not None)
        margin=(abs(y-x)-abs(x)*D(m[2])/100)*(1 if m[1]=='大' else -1)
    scaled=abs(margin)/max(O,abs(x),abs(y))
    insist(scaled>D('1e-8'))
    return margin>0,scaled

def review(k,Q,R):
    f=R['family']; n=int(f[1:]); t=f[0]
    prompt=Q['prompt']
    raw=list(map(D,re.findall(r'(?<![a-zA-Z\d])\d+(?:\.\d+)?',prompt)))
    v,p,q=raw[:-2],raw[-2],raw[-1]
    m=re.search(r'基准情景 (\S+?)=([.\d]+)，另一情景只改为 (\S+?)=([.\d]+)。',prompt)
    insist(m and m[1]==m[3] and D(m[2])==p and D(m[4])==q and p!=q)
    insist(k==Q['id']==R['id'])
    insist(len(Q['claims'])==2 and len(R['assumptions'])==len(set(R['assumptions']))==3)
    insist(R['reasoning'] and R['source'] and R['lean'])
    insist(('没有整题' not in R['lean'])==(f in ('c14','c15')))
    fields=Q['fields']
    insist(len(fields)%2==0 and len(fields)==len(set(fields)))
    names=[a[5:] for a in fields if a.startswith('base_')]
    insist(set(fields)=={prefix+'_'+a for a in names for prefix in ('base','alt')})
    insist(all(a in prompt for a in names))
    status={'c':('complete','solved'),'i':('incomplete','clarify'),'u':('unsupported','unsupported')}
    insist((R['stratum'],R['status'])==status[t])
    result=dict(id=k,family=f,status=R['status'],quantity_count=0,notes=[])
    if t=='c':
        calc={}
        for prefix,change in (('base',p),('alt',q)):
            for field,value in solve(n,v,change).items():
                calc[prefix+'_'+field]=value
        insist(set(calc)==set(fields)==set(R['values']))
        err={a:abs(D(R['values'][a])-u) for a,u in calc.items()}
        insist(max(err.values())<D('1e-10'),err)
        votes,margin=zip(*(judge(x,calc) for x in Q['claims']))
        insist(list(votes)==R['claims'] and sum(votes)==1)
        insist(not R['questions'] and not R['limitations'])
        result.update(reconstructed=calc,quantity_count=len(calc),max_absolute_error=max(err.values()),
                      votes=votes,scaled_margins=margin)
        if n==6 and v[3] in (p,q): result['notes'].append('R2')
        if n==14 and v[0]==v[2]: result['notes'].append('R1')
    else:
        insist(not R['values'] and not R['claims'])
        insist(bool(R['questions'])==(t=='i') and bool(R['limitations'])==(t=='u'))
        if t=='i':
            key,witness=missing(n,v,p,q)
            insist(key in names and witness[0]!=witness[1])
        else:
            key,witness=outside(n,v,p,q)
            if n in (2,3,5,6): insist(all(a!=b for a,b in zip(*witness)))
            if n==6: result['notes'].append('N1')
            if n==5: result['notes'].append('N2')
        result.update(witness_type=key,witness=witness)
    return result

def main():
    rows=[]; seen=set(); metadata={}
    for k,Q,R in committed():
        insist(Q['prompt'] not in seen); seen.add(Q['prompt'])
        row=review(k,Q,R)
        family=row['family']
        rec={name:R[name] for name in ('assumptions','reasoning','questions','limitations','lean')}
        if family in metadata: insist(rec==metadata[family])
        metadata[family]=rec
        rows.append(row)
    counts=Counter(r['family'] for r in rows)
    insist(counts=={t+str(i+1).zfill(2):m for t,n,m in [('c',24,10),('i',12,5),('u',12,5)] for i in range(n)})
    assertive=[r for r in rows if 'votes' in r]
    total=sum(r['quantity_count'] for r in rows)
    insist(total==2200 and len(assertive)==240)
    stats=dict(manifest_sha256=PIN,script_sha256=digest(read(Path(__file__))),python=sys.version.split()[0],
               records=len(rows),families=len(counts),total_numbers=total,votes=2*len(assertive),
               max_error=max(r['max_absolute_error'] for r in assertive),
               min_scaled_margin=min(min(r['scaled_margins']) for r in assertive),
               notes=dict(Counter(issue for r in rows for issue in r['notes'])),
               distribution=dict(Counter(r['status'] for r in rows)))
    # Deliberately write only to standard output. Keep any captures in the private referee folder.
    print(json.dumps(dict(stats=stats,rows=rows),ensure_ascii=False,sort_keys=True,indent=2,default=str))
if __name__=='__main__': main()
