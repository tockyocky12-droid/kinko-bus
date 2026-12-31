"""大根占地区コミュニティバスの線（data/stops.js の LINE_MULTI・LINE_MULTI_OVER）を、国土地理院の道路中心線に沿って作る（v56〜）。
使い方：python3 -I tools/fetch_rdcl.py data/stops.js /tmp/rdcl.json
        python3 -I tools/route_multi.py /tmp/rdcl.json data/stops.js
・コース（バス停の並び）は tools/oonejime_courses.json。バス停の位置を直したら、上の2つを動かし直す
・徒歩道・石段・庭園路は使わない。細い道（3m未満）は遠回り扱いにして、なるべく広い道を選ぶ（実際の経路を確かめたものではない）
・コースどうしで重なる道は1回だけ描く。海岸線など、ほかの路線と重なる区間は LINE_MULTI_OVER に分ける（地図では破線で重ねる）
"""
import json,re,sys,math,heapq,os
src,stops_js=sys.argv[1],sys.argv[2]
SNAP=250                              # バス停から道までこれ以上離れていたら直線（m）
TOL=4                                 # 間引きの許容（m）
NEAR=22                               # ほかの路線の線がこれ以内なら重なりとみなす（m）
COST={'3m未満':1.8,'3m-5.5m未満':1.15}
LA=math.cos(math.radians(31.26))
xy=lambda p:(p[0]*111320*LA,p[1]*110540)
def m(a,b):
    (ax,ay),(bx,by)=xy(a),xy(b);return math.hypot(ax-bx,ay-by)
def proj(p,a,b):
    (px,py),(ax,ay),(bx,by)=xy(p),xy(a),xy(b);dx,dy=bx-ax,by-ay;L2=dx*dx+dy*dy
    t=0 if L2==0 else max(0,min(1,((px-ax)*dx+(py-ay)*dy)/L2))
    return math.hypot(px-ax-t*dx,py-ay-t*dy),t
key=lambda p:(round(p[0],6),round(p[1],6))
s=open(stops_js,encoding='utf-8').read()
SP=json.loads(re.search(r'const STOP_POS=(\{.*?\});',s,re.S).group(1))
courses=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'oonejime_courses.json'),encoding='utf-8'))
adj={}
def add(a,b,c):
    if a==b:return
    w=m(a,b)*c
    if w<adj.setdefault(a,{}).get(b,(1e18,))[0]:adj[a][b]=(w,c);adj.setdefault(b,{})[a]=(w,c)
for f in json.load(open(src,encoding='utf-8')):
    if f['t'] in ('徒歩道','石段','庭園路'):continue
    pts=[key(p) for p in f['c']]
    for a,b in zip(pts,pts[1:]):add(a,b,COST.get(f['w'],1.0))
# タイルの境目のわずかなずれ（2m以内）をつなぐ
cell=lambda p:(int(p[0]/3e-5),int(p[1]/3e-5));grid={}
for p in adj:grid.setdefault(cell(p),[]).append(p)
for p in list(adj):
    cx,cy=cell(p)
    for dx in(-1,0,1):
        for dy in(-1,0,1):
            for q in grid.get((cx+dx,cy+dy),[]):
                if q!=p and q not in adj[p] and m(p,q)<=2:add(p,q,1.0)
# バス停をいちばん近い道に載せる（細い道は少し遠く扱う）
edges=[(a,b,c) for a in adj for b,(w,c) in adj[a].items() if a<b]
snap={}
for n in sorted({n for c in courses.values() for n in c}):
    p=(SP[n][1],SP[n][0]);best=None
    for a,b,c in edges:
        if abs(a[0]-p[0])>.006 or abs(a[1]-p[1])>.006:continue
        d,t=proj(p,a,b);v=d+(25 if c>1.5 else 0)
        if best is None or v<best[0]:best=(v,d,t,a,b,c)
    v,d,t,a,b,c=best
    q=key((a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t));add(a,q,c);add(q,b,c);edges+=[(a,q,c),(q,b,c)]
    snap[n]=(q,d)
def route(s0,t0):
    dist={s0:0};prev={};h=[(0,s0)]
    while h:
        dd,u=heapq.heappop(h)
        if u==t0:break
        if dd>dist[u]:continue
        for v,(w,_) in adj[u].items():
            nd=dd+w
            if nd<dist.get(v,1e18):dist[v]=nd;prev[v]=u;heapq.heappush(h,(nd,v))
    if t0 not in dist:return None
    path=[t0]
    while path[-1]!=s0:path.append(prev[path[-1]])
    return path[::-1]
used={};bad=[];log=[];crs={}
# どのコースが通る道か（1〜5＝月〜金、6＝巡回。timetable.js の courses の順）。午後のはじめ（にしきの里→医師会立病院前）は月〜金の全部
DAY={'月':'1','月（桜原側・火）':'2','水':'3','木':'4','金':'5','巡回':'6','午後のはじめ':'12345'}
ek=lambda a,b:(a,b) if a<b else (b,a)
for cn,names in courses.items():
    for A,B in zip(names,names[1:]):
        path=route(snap[A][0],snap[B][0]) if max(snap[A][1],snap[B][1])<=SNAP else None
        if not path:path=[key(SP[A][::-1]),key(SP[B][::-1])];bad.append((A,B))
        L=sum(m(a,b) for a,b in zip(path,path[1:]));D=m(SP[A][::-1],SP[B][::-1])
        nar=sum(m(a,b) for a,b in zip(path,path[1:]) if adj.get(a,{}).get(b,(0,1))[1]>1.5)
        log.append((cn,A,B,round(D),round(L),round(nar)))
        for a,b in zip(path,path[1:]):used.setdefault(a,set()).add(b);used.setdefault(b,set()).add(a);crs.setdefault(ek(a,b),set()).update(DAY[cn])
# ほかの路線との重なり
other=[]
LP=re.search(r'const LINE_PATHS=(\{.*?\});',s,re.S);LP=json.loads(re.sub(r'([{,]\s*)([A-Za-z_]\w*)\s*:',r'\1"\2":',LP.group(1)))
for rid,pts in LP.items():
    if rid!='oonejime':other+=[((a[1],a[0]),(b[1],b[0])) for a,b in zip(pts,pts[1:])]
og={}
G=0.002
for a,b in other:
    n=max(1,int(m(a,b)/100))
    for i in range(n+1):
        x=a[0]+(b[0]-a[0])*i/n;y=a[1]+(b[1]-a[1])*i/n;og.setdefault((int(x/G),int(y/G)),set()).add((a,b))
def over(a,b):
    p=((a[0]+b[0])/2,(a[1]+b[1])/2);cx,cy=int(p[0]/G),int(p[1]/G)
    (ax,ay),(bx,by)=xy(a),xy(b);h1=math.atan2(by-ay,bx-ax)
    for dx in(-1,0,1):
        for dy in(-1,0,1):
            for c,d in og.get((cx+dx,cy+dy),()):
                if proj(p,c,d)[0]<=NEAR:
                    (cx0,cy0),(dx0,dy0)=xy(c),xy(d);h2=math.atan2(dy0-cy0,dx0-cx0)
                    if abs(math.sin(h1-h2))<.6:return True
    return False
ov={}
for a in used:
    for b in used[a]:
        if a<b:ov[(a,b)]=over(a,b)
fl=lambda a,b:ov[(a,b) if a<b else (b,a)]
# 枝分かれ・重なりの変わり目で切って、1本ずつの線にする
def isnode(p):return len(used[p])!=2 or len({(fl(p,q),''.join(sorted(crs[ek(p,q)]))) for q in used[p]})!=1
def chains():
    seen=set();E=lambda a,b:(a,b) if a<b else (b,a);out=[]
    starts=[p for p in used if isnode(p)]+list(used)
    for p in starts:
        for q in list(used[p]):
            if E(p,q) in seen:continue
            c=[p,q];seen.add(E(p,q))
            while not isnode(c[-1]):
                nx=[r for r in used[c[-1]] if r!=c[-2]][0]
                if E(c[-1],nx) in seen:break
                seen.add(E(c[-1],nx));c.append(nx)
            out.append((fl(p,q),c))
    return out
ch=chains()
# 80m に満たない短い切れはしは、となりの種類に合わせる（ちらつきを防ぐ）
for _ in range(4):
    n=0
    for f,c in ch:
        if sum(m(a,b) for a,b in zip(c,c[1:]))>=80:continue
        ends=[fl(e,q) for e,prevp in((c[0],c[1]),(c[-1],c[-2])) for q in used[e] if q!=prevp]
        if ends and all(x!=f for x in ends):
            n+=1
            for a,b in zip(c,c[1:]):ov[(a,b) if a<b else (b,a)]=not f
    if not n:break
    ch=chains()
def dp(pts):
    if len(pts)<3:return pts
    i,md=max(((i,proj(p,pts[0],pts[-1])[0]) for i,p in enumerate(pts[1:-1],1)),key=lambda x:x[1])
    if md<=TOL:return [pts[0],pts[-1]]
    return dp(pts[:i+1])[:-1]+dp(pts[i:])
res={False:[],True:[]};days={False:[],True:[]}
for f,c in ch:res[f].append([[round(y,5),round(x,5)] for x,y in dp(c)]);days[f].append(''.join(sorted(crs[ek(c[0],c[1])])))
J=lambda v:json.dumps(v,separators=(',',':'))
new='const LINE_MULTI={oonejime:'+J(res[False])+'};\nconst LINE_MULTI_OVER={oonejime:'+J(res[True])+'};\n// 上の線（LINE_MULTI、LINE_MULTI_OVER の順）を通るコース。1〜6＝timetable.js の courses の順（月火水木金・巡回）\nconst LINE_MULTI_DAYS={oonejime:'+J(days[False]+days[True])+'};\nLINE_PATHS.oonejime=[...LINE_MULTI.oonejime,...LINE_MULTI_OVER.oonejime].flat();'
s,n=re.subn(r'const LINE_MULTI=.*?LINE_PATHS\.oonejime=[^\n]*',lambda _:new,s,flags=re.S);assert n==1
open(stops_js,'w',encoding='utf-8').write(s)
print('直線のまま残った区間',len(bad),bad)
print('道から離れているバス停（15m超）',[(k,round(v[1])) for k,v in snap.items() if v[1]>15])
print('コース 区間 直線m 道のりm うち3m未満m');[print(' ',*x) for x in log]
print('線の数',len(res[False]),len(res[True]),'点',sum(map(len,res[False]+res[True])))
