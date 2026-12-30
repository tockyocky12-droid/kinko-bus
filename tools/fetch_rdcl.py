"""国土地理院の道路中心線（ベクトルタイル提供実験 experimental_rdcl、z16 の GeoJSON）を、大根占コミュニティのバス停のまわりだけ取ってきて1つにまとめる。
使い方：python3 -I tools/fetch_rdcl.py data/stops.js /tmp/rdcl.json   （/tmp/rdcl_tiles に取ったタイルを残し、2回目からは取り直さない）
"""
import json,re,sys,math,os,subprocess
from concurrent.futures import ThreadPoolExecutor
stops_js,out=sys.argv[1],sys.argv[2]
here=os.path.dirname(os.path.abspath(__file__))
SP=json.loads(re.search(r'const STOP_POS=(\{.*?\});',open(stops_js,encoding='utf-8').read(),re.S).group(1))
names={n for c in json.load(open(os.path.join(here,'oonejime_courses.json'),encoding='utf-8')).values() for n in c}
P=[SP[n] for n in names];pad=0.012;n=2**16
tx=lambda lon:int((lon+180)/360*n)
ty=lambda lat:int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n)
xs=range(tx(min(p[1] for p in P)-pad),tx(max(p[1] for p in P)+pad)+1)
ys=range(ty(max(p[0] for p in P)+pad),ty(min(p[0] for p in P)-pad)+1)
cache='/tmp/rdcl_tiles';os.makedirs(cache,exist_ok=True)
def get(t):
    f=f'{cache}/{t[0]}_{t[1]}.geojson'
    if not os.path.exists(f):
        u=f'https://cyberjapandata.gsi.go.jp/xyz/experimental_rdcl/16/{t[0]}/{t[1]}.geojson'
        r=subprocess.run(['curl','-sS','-m','30','--retry','3','-o',f+'.tmp','-w','%{http_code}',u],capture_output=True,text=True)
        if r.stdout=='404':open(f,'w').write('{"features":[]}')   # 道のないタイル（海・山）
        elif r.stdout=='200':os.replace(f+'.tmp',f)
        else:return t,None
    return t,json.load(open(f,encoding='utf-8'))['features']
tiles=[(x,y) for x in xs for y in ys]
with ThreadPoolExecutor(4) as ex:res=list(ex.map(get,tiles))
bad=[t for t,f in res if f is None]
feats=[{'c':f['geometry']['coordinates'],'t':f['properties'].get('type'),'w':f['properties'].get('rnkWidth'),'k':f['properties'].get('rdCtg')} for _,fs in res if fs for f in fs if f['geometry']['type']=='LineString']
json.dump(feats,open(out,'w',encoding='utf-8'),ensure_ascii=False)
print('タイル',len(tiles),'道のあるタイル',sum(1 for _,f in res if f),'道の線',len(feats),'取れなかったタイル',bad)
