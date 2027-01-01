"""きんこうバスナビ（錦江町）の動作確認（Playwright）。

使い方（リポジトリの1つ上のフォルダで）:
  python3 -m http.server 8765 &
  APP_URL=http://localhost:8765/kinko-bus/ python3 kinko-bus/tools/test_app.py

地理院タイルは仮の画像で代わりに返す（作業環境から外へは出ない）。
時刻は日本時間の決まった日時に固定して確かめる。
"""
import datetime, os, re, struct, sys, zlib
from playwright.sync_api import sync_playwright

URL = os.environ.get('APP_URL', 'http://localhost:8765/kinko-bus/')
CHROME = '/usr/bin/google-chrome'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def png(rgba):
    raw = b''.join(b'\x00' + bytes(rgba) * 256 for _ in range(256))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', 256, 256, 8, 6, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw)) + ch(b'IEND', b'')

TILE = png((236, 240, 236, 255))
fails = []
def LP_ok(pg):
    return pg.evaluate("LINE_PATHS.direct.length>20&&LINE_PATHS.airport.length>20")

def check(cond, msg):
    print(('OK  ' if cond else 'NG  ') + msg)
    if not cond:
        fails.append(msg)

html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
sw = open(os.path.join(ROOT, 'sw.js'), encoding='utf-8').read()
av = re.search(r"const APP_VER='([^']+)'", html).group(1)
check(av == re.search(r"const VER='([^']+)'", sw).group(1), f'版が一致（{av}）')

def ctx_with_tiles(br, log, **kw):
    ctx = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, **kw)
    def gsi(route):
        log.append(route.request.url)
        route.fulfill(status=200, body=TILE, headers={'Content-Type': 'image/png', 'Access-Control-Allow-Origin': '*'})
    ctx.route(re.compile(r'https://cyberjapandata\.gsi\.go\.jp/.*'), gsi)
    ctx.add_init_script("try{if(!sessionStorage.getItem('t')){localStorage.setItem('bus:nbOpen','1');sessionStorage.setItem('t','1')}}catch(e){}")  # 帯は広げた状態で確かめる
    return ctx

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])

    # ---- 1. 地図と時刻（平日の朝 7:30） ----
    log = []; errs = []
    ctx = ctx_with_tiles(br, log, service_workers='block', geolocation={'latitude': 31.2448, 'longitude': 130.7880}, permissions=['geolocation'])
    pg = ctx.new_page()
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
    pg.clock.install(time=datetime.datetime.fromisoformat('2026-11-19T07:30:00+09:00'))
    pg.goto(URL); pg.wait_for_timeout(1200)
    check(pg.inner_text('#vtag') == '試作 ' + av, '見出しに版が出ている')
    check(pg.inner_text('header h1').startswith('きんこうバスナビ') and '錦江町' in pg.title() and '錦江町' in pg.get_attribute('meta[name=description]','content'), '名前はきんこうバスナビ、題名と説明文に錦江町')
    check(pg.locator('#unoff').count()==0 and '試作中の非公式' in pg.inner_text('footer'), '上部の帯なし・非公式の注意は下部に表示')
    check(any('/xyz/pale/' in u for u in log), '淡色地図を読む')
    n_lines = pg.evaluate('Object.keys(lines).length')
    check(n_lines == 6, f'6路線の線を描く（{n_lines}）')
    n_mk = pg.evaluate('Object.keys(markers).length'); n_all = pg.evaluate('ALL.length')
    check(n_mk == n_all, f'時刻表のバス停すべてに印がある（{n_mk}/{n_all}）')
    check(pg.evaluate("ALL.filter(s=>!STOP_POS[s])") == [], 'すべてのバス停に位置がある')
    check(pg.input_value('#stop') == '大根占', '開いたとき、現在地から一番近いバス停（大根占）を出す')
    pg.select_option('#stop', '田代麓'); pg.wait_for_timeout(300)
    t = pg.inner_text('#v-next')
    check('7:36' in t and 'あと6分' in t, '田代麓の次のバス（7:36・あと6分）')
    pg.screenshot(path='/tmp/kb_bus_1.png', full_page=True)

    # 地図の下の端の「次のバス」の帯（田代麓）
    bar = pg.inner_text('#nextbar')
    check('田代麓' in bar and '7:36' in bar and 'あと6分' in bar, '地図の帯に次のバス（7:36・あと6分）')
    check('最終' in bar, '地図の帯に最終便が出る')
    check('最終' in t, '下の「次のバス」にも最終便が出る')
    # 地図のバス停を押す → 帯と下の画面が変わる（吹き出しは出さない）
    pg.evaluate("markers['神川'].fire('click')"); pg.wait_for_timeout(500)
    bar = pg.inner_text('#nextbar')
    check(pg.input_value('#stop') == '神川' and '神川' in bar and '海岸線' in bar, '地図のバス停を押すと選ばれ、帯が変わる')
    check('8:35' in bar, '神川の次の鹿屋方面は 8:35')
    check(pg.locator('.leaflet-popup').count() == 0, '吹き出しは出さない')
    # 凡例は2段に折り返して、すべて画面内に収まる
    w = pg.evaluate("Math.max(...[...document.querySelectorAll('.chip')].map(c=>c.getBoundingClientRect().right))")
    check(w <= 390, f'凡例が画面からはみ出さない（右端{w:.0f}px）')
    pg.screenshot(path='/tmp/kb_bus_pop.png')

    # 現在地から一番近いバス停（大根占のそばに置いた）
    pg.click('#locate'); pg.wait_for_timeout(1000)
    check(pg.input_value('#stop') == '大根占', '現在地から一番近いバス停（大根占）を選ぶ')

    # 根占〜佐多間は v53 で外した（町長の意見）
    opts = pg.eval_on_selector_all('#stop option', 'os=>os.map(o=>o.value)')
    check('石蔵' not in opts and '大浜' not in opts and not pg.evaluate("ROUTES.some(r=>r.id==='sata')"), '根占〜佐多間は載せない（v53）')
    check(pg.get_attribute('#srcpdf','href').endswith('/587/5090104jikoku.pdf') and pg.get_attribute('#oonpdf','href').endswith('/587/5080401oonejimekomyu.pdf') and pg.get_attribute('#srcpage','href').endswith('/bus/jikokuhyo.html'), '出典：R9.1.4 の時刻表・大根占コミュニティの時刻表・町のページへのリンク（v55）')
    check(pg.get_attribute('#farepdf2','href').endswith('/b895630b63fe5da84e4bf8ef833be21b.pdf') and pg.get_attribute('#farepdf','href').endswith('/ac0da9f0815db155627cef3ed948a0e8.pdf'), '運賃表のリンク（海岸線・中央線）')
    # 大根占：詳しい画面は鹿屋方面が上
    pg.select_option('#stop', '大根占'); pg.wait_for_timeout(300)
    dn = pg.eval_on_selector_all('#v-next .grp-h .dn', 'e=>e.map(x=>x.textContent)')
    check(dn[0] == '鹿屋方面' and dn.count('鹿屋方面') == 1 and dn.count('根占方面') == 1, f'大根占：鹿屋方面が上で、海岸線・中央線を1つにまとめる（{dn}）')
    g = pg.inner_text('#v-next .grp >> nth=0')
    check('海岸線' in g and '中央線' in g, '鹿屋方面の便に路線の印が付く')
    tt = pg.eval_on_selector_all('#v-next .grp >> nth=0 >> .trip .tt', 'e=>e.map(x=>x.textContent)')
    m = [int(a)*60+int(b) for a,b in (x.split(':') for x in tt)]
    check(m == sorted(m), f'まとめた便は時刻順（{len(m)}便）')
    # 運賃：大根占から鹿屋まで 海岸線910円・中央線1,410円、コミュニティバスは無料
    pg.select_option('#stop', '大根占'); pg.wait_for_timeout(300)
    g = pg.inner_text('#v-next .grp >> nth=0')
    check('910円' in g and '1,410円' in g, '大根占→鹿屋の運賃（海岸線910円・中央線1,410円）')
    check('無料' in pg.inner_text('#v-next'), 'コミュニティバスは無料と出る')
    pg.click('#v-next .grp >> nth=0 >> .trip >> nth=2'); pg.wait_for_timeout(300)
    check('770円' not in pg.inner_text('#v-next .trip[aria-expanded=true]') and '910円' in pg.inner_text('#v-next .trip[aria-expanded=true]'), '便を開くと、先のバス停までの運賃が並ぶ（乗る前のバス停には出ない）')
    pg.click('#v-next .trip[aria-expanded=true]'); pg.wait_for_timeout(200)
    # 路線から選ぶ画面：海岸線のタブで神川を選ぶ
    pg.click('#stopbtn'); pg.wait_for_timeout(300)
    check(pg.is_visible('#sheet'), '「路線から選ぶ」を押すと選ぶ画面が出る')
    pg.click('#sheet .sh-tabs button[data-r=kaigan]'); pg.wait_for_timeout(200)
    names = pg.eval_on_selector_all('#sheet .sh-list .nm', 'e=>e.map(x=>x.textContent)')
    check(names[0] == '根占' and names[-1] == '鹿屋' and '神川' in names, f'海岸線は根占→鹿屋の順に並ぶ（{names}）')
    check('中央線' in pg.inner_text('#sheet .sh-list li:has-text("大根占")'), '乗り換えできるバス停に、ほかの路線の印')
    pg.click('#sheet .sh-list button[data-s=神川]'); pg.wait_for_timeout(300)
    check(pg.input_value('#stop') == '神川' and not pg.is_visible('#sheet') and pg.inner_text('#stopname') == '神川', '選ぶと閉じて、神川になる')
    # 鹿屋〜鹿児島空港線：鹿屋から空港行き、運賃2,500円、海岸線の便に空港への乗り継ぎ
    pg.select_option('#stop', '鹿屋'); pg.wait_for_timeout(300)
    t3 = pg.inner_text('#v-next')
    check('鹿児島空港行き' in t3 and '2,500円' in t3, '鹿屋から鹿児島空港行きと運賃2,500円')
    pg.select_option('#stop', '大根占'); pg.wait_for_timeout(300)
    pg.click('#v-next .grp >> nth=0 >> .trip >> nth=0'); pg.wait_for_timeout(300)
    check('鹿屋で空港行きへ乗り継ぎ' in pg.inner_text('#v-next .trip[aria-expanded=true]'), '鹿屋方面の便を開くと、空港行きへの乗り継ぎが出る')
    pg.click('#v-next .trip[aria-expanded=true]'); pg.wait_for_timeout(200)
    check(pg.get_attribute('#airpdf','href').endswith('/e7c442366f345c01ba3ffab7c7cdc1f2.pdf'), '空港線の出典リンク')
    # セレクトで選ぶ（中央線の壱崎）・時刻表タブ
    pg.select_option('#stop', '壱崎'); pg.wait_for_timeout(400)
    check('中央線' in pg.inner_text('#v-next'), '壱崎で中央線が出る')
    pg.click('#tab-all'); pg.click('.rsel button[data-r="kaigan"]')
    check('通過' in pg.inner_text('#v-all'), '時刻表で海岸線の「通過」が出る')
    pg.click('.rsel button[data-r="oonejime"]'); pg.click('.csel button[data-c=mon]'); ct = pg.inner_text('#v-all')
    check('段神社前' in ct and '桜原公民館前' not in ct and '13:30' in ct and pg.evaluate("[...document.querySelectorAll('#v-all .tblwrap')].every(e=>e.scrollWidth<=e.clientWidth)"), '大根占コミュニティの時刻表：選んだ曜日だけが出て、表が横にはみ出さない（v57）')
    pg.click('.csel button[data-c=wd5]'); check('巡回バス' in pg.inner_text('#v-all') and '段神社前' not in pg.inner_text('#v-all'), '大根占コミュニティの時刻表：巡回バス（v57）')
    pg.click('.chip[data-r=direct]'); pg.wait_for_timeout(500)
    z = pg.evaluate('map.getZoom()')
    check(z <= 11, f'直行バスのボタンで鹿児島市内まで見える（拡大率{z}）')
    check(pg.locator('.chip', has_text='町全体').count() == 0, '「町全体」のボタンはない')
    nf = pg.evaluate("Object.values(lines).flat().filter(p=>!p.casing&&p.l.options.dashArray==='2 10').length")
    om = pg.evaluate("[LINE_PATHS.oonejime.length,lines.oonejime.filter(p=>!p.casing&&!p.l.options.dashArray).length,LINE_MULTI.oonejime.length]")
    far = pg.evaluate("(()=>{const o=ROUTES.find(r=>r.id==='oonejime'),S=[...new Set(Object.values(o.dirs).flatMap(d=>d.stops))];return S.filter(n=>Math.min(...[...LINE_MULTI.oonejime,...LINE_MULTI_OVER.oonejime].map(c=>{let b=1e9;const p=map.project(STOP_POS[n],16);for(let i=0;i<c.length-1;i++)b=Math.min(b,L.LineUtil.pointToSegmentDistance(p,map.project(c[i],16),map.project(c[i+1],16)));return b*2.04}))>70)})()")
    check(om[0] > 500 and om[1] == om[2] and not far, f'大根占コミュニティの線は道に沿った実線で、全部のバス停のそばを通る（点{om[0]}、離れたバス停{far}）（v56）')
    check(nf == 2 and LP_ok(pg), f'点線はフェリー区間と大隅縦貫道の目安だけ（{nf}）')
    check(not errs, 'エラーが出ていない ' + ' / '.join(errs[:3]))
    ctx.close()

    # ---- 2. 土曜日（土日祝運休・土日祝のみの便） ----
    ctx = ctx_with_tiles(br, [], service_workers='block')
    pg = ctx.new_page()
    pg.clock.install(time=datetime.datetime.fromisoformat('2026-11-21T05:30:00+09:00'))
    pg.goto(URL); pg.wait_for_timeout(800)
    check(pg.input_value('#stop') == '田代麓', '位置情報が使えないときは田代麓のまま')
    pg.select_option('#stop', '根占'); pg.wait_for_timeout(300)
    t = pg.inner_text('#v-next')
    check('土日祝の時刻' in pg.inner_text('#daylbl'), '土曜は土日祝の時刻')
    check('6:12' not in t and '15:35' in t, '土日祝運休の便は出ず、土日祝のみの便は出る')
    check('中央線は、土日祝はこのバス停から鹿屋方面へ走りません' in t, '中央線は土日祝に走らないと出る')
    check('土日祝のみ' not in t and '土日祝運休' not in t, '「今日」の表示では曜日の印を出さない')
    pg.click('.seg button[data-mode="tomorrow"]')
    check('明日 11月22日（日）' in pg.inner_text('#daylbl'), '「明日」を押すと明日の日付の時刻になる（v64）')
    pg.click('.seg button[data-mode="date"]'); c0 = pg.inner_text('#daylbl'); pg.click('#cal [data-day="25"]')
    check('明日 11月22日' in c0 and not pg.is_visible('#cal'), 'カレンダーは日を1回押すだけで決まって閉じる。押すまでは表示を変えない（v68）'); pg.wait_for_timeout(200); t = pg.inner_text('#v-next')
    check('11月25日（水）平日' in pg.inner_text('#daylbl') and '6:12' in t, '日付を選ぶと、その日の時刻になる（v64）')
    order = pg.evaluate("[...document.querySelectorAll('#v-next .trip')].map(b=>[...b.querySelectorAll('.tags .b')].map(x=>x.textContent)).find(a=>a.length>=2)")
    check(order is not None and order[0] == '鹿屋工業経由' and order[1].startswith('押すと垂水'), f'印は決まった順で時刻の下に並ぶ {order}')
    ctx.close()

    # ---- 3. オフライン（サービスワーカー） ----
    log = []; errs = []
    ctx = ctx_with_tiles(br, log)
    pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(URL); pg.evaluate('navigator.serviceWorker.ready.then(()=>1)')
    pg.reload(); pg.wait_for_timeout(2000)
    info = pg.evaluate('''async()=>{const o={};for(const k of await caches.keys()){const c=await caches.open(k);const ks=await c.keys();let op=0;
        for(const r of ks){if((await c.match(r)).type==='opaque')op++}o[k]={n:ks.length,opaque:op}}return o}''')
    print('   保存の状態:', info)
    check(info.get(f'bus-shell-{av}', {}).get('n', 0) >= 5, '本体と時刻表データを保存している')
    check(info.get('bus-tiles-v1', {}).get('n', 0) > 0, '地図画像を保存している')
    check(all(v['opaque'] == 0 for v in info.values()), 'opaque で保存していない')
    check('gsi-saved-v1' not in info, '森林ナビの保存場所を空で作らない')
    ctx.set_offline(True); pg.reload(); pg.wait_for_timeout(1500)
    check(pg.evaluate('Object.keys(markers).length') == n_all and pg.is_visible('#map .leaflet-tile-loaded'), '圏外でも開いて地図とバス停が出る')
    ctx.set_offline(False)
    check(not errs, 'エラーが出ていない ' + ' / '.join(errs[:3]))
    ctx.close()

    # ---- 4. 明日の始発・年末年始・よく使うバス停（時計を決めて確かめる） ----
    import datetime as _D
    JST = _D.timezone(_D.timedelta(hours=9))
    def at(when, stop):
        c = br.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
        c.add_init_script("try{if(!sessionStorage.getItem('t')){localStorage.setItem('bus:nbOpen','1');sessionStorage.setItem('t','1')}}catch(e){}")  # 帯は広げた状態で確かめる
        p_ = c.new_page(); e_ = []; p_.on('pageerror', lambda e: e_.append(str(e)))
        p_.clock.install(time=_D.datetime(*when, tzinfo=JST))
        p_.goto(URL); p_.wait_for_timeout(800); p_.select_option('#stop', stop); p_.wait_for_timeout(300)
        return c, p_, e_
    # R9.1.4 改定（v52）：海岸線は 1/3 まで旧ダイヤ、1/4 から土曜と日祝が分かれる
    def first_kanoya(when):
        c_, p_, _ = at(when, '根占')
        t_ = p_.inner_text('#v-next'); c_.close()
        i_ = t_.find('鹿屋方面'); return t_[i_:i_+400]
    s1 = first_kanoya((2027, 1, 3, 5, 0))    # 日曜（旧ダイヤ：土日祝は 6:54 から）
    s2 = first_kanoya((2027, 1, 9, 5, 0))    # 土曜（新：6:54 から）
    s3 = first_kanoya((2027, 1, 10, 5, 0))   # 日曜（新：8:30 と 13:00 だけ）
    s4 = first_kanoya((2027, 1, 5, 15, 0))   # 平日 15時（新：15:35 が平日にも）
    check('6:54' in s1 and '8:30' not in s1, 'R9.1.4：1月3日（日）までは旧ダイヤ')
    check('6:54' in s2 and '8:30' not in s2, 'R9.1.4：1月9日（土）は土曜ダイヤ')
    check('8:30' in s3 and '6:54' not in s3 and '13:00' in s3, 'R9.1.4：1月10日（日）は日祝ダイヤ（8:30・13:00）')
    check('15:35' in s4, 'R9.1.4：平日にも 15:35 発')
    # 大根占地区コミュニティバス（v54）
    c_, p_, e8 = at((2027, 1, 11, 7, 0), '段神社前')   # 成人の日（祝日の月曜）でも走る
    t_ = p_.inner_text('#v-next'); c_.close()
    check('8:30' in t_ and '大根占医院前行き' in t_ and '無料' in t_, '大根占コミュニティ：祝日の月曜も段神社前 8:30（大根占医院前行き・無料）')
    c_, p_, e9 = at((2027, 1, 12, 10, 0), '役場前')    # 火曜：巡回 11:00 と 火曜コースの午後
    t_ = p_.inner_text('#v-next'); c_.close()
    check('11:00' in t_ and '13:16' in t_ and '桜原公民館前行き' in t_ and '段神社前行き' not in t_, '大根占コミュニティ：火曜の役場前は巡回 11:00 と火曜コース 13:16 だけ')
    c_, p_, e10 = at((2027, 1, 13, 7, 0), '段神社前')  # 水曜：月曜コースのバス停は次の月曜
    b_ = p_.inner_text('#nextbar'); c_.close()
    check('1/18（月）の始発' in b_, '大根占コミュニティ：水曜の段神社前は次の月曜の始発')
    c_, p_, e11 = at((2027, 1, 4, 12, 0), 'にしきの里'); w1 = p_.inner_text('#v-next'); c_.close()   # 冬休み中の月曜
    c_, p_, e12 = at((2027, 1, 7, 12, 0), 'にしきの里'); w2 = p_.inner_text('#v-next'); c_.close()   # 冬休みの最後の日（木曜）
    c_, p_, e13 = at((2027, 1, 8, 12, 0), 'にしきの里'); w3 = p_.inner_text('#v-next'); c_.close()   # 冬休み明けの金曜
    check('13:30' in w1 and '13:00' not in w1 and '13:30' in w2 and '13:00' not in w2 and '13:00' in w3 and '13:30' not in w3, '大根占コミュニティ：冬休み（1/7まで）は午後 13:30 発、1/8 から 13:00 発（v58）')
    FD = "(()=>{const f=focusLines.filter(p=>!p.casing);return [focusDay,f.filter(p=>!p.off).length,f.filter(p=>p.off).length,focusStops.has('段神社前'),focusStops.has('池田')]})()"
    c_, p_, e14 = at((2027, 1, 18, 12, 0), 'にしきの里'); p_.click('.chip[data-r=oonejime]'); d1 = p_.evaluate(FD)
    p_.click('.fsel button[data-c=wed]'); d2 = p_.evaluate(FD); p_.click('.fsel button[data-c=wd5]'); d3 = p_.evaluate(FD)
    p_.click('.chip[data-r=kaigan]'); d4 = p_.evaluate("[focusStops,document.querySelectorAll('.fsel').length]"); c_.close()
    check(d1[0] == 'mon' and d1[1] and d1[2] and d1[3:] == [True, False] and d2[0] == 'wed' and d2[3:] == [False, True] and d3[0] == 'wd5' and d3[1] < d1[1] and d4 == [None, 0], f'大根占コミュニティ：今日の曜日のコースだけ濃く、ボタンで切り替わる（{d1}{d2}{d3}）（v61）')
    c_, p_, e15 = at((2027, 1, 16, 12, 0), 'にしきの里'); p_.click('.chip[data-r=oonejime]'); d5 = p_.evaluate(FD); t5 = p_.inner_text('#focusbar'); c_.close()   # 土曜
    c_, p_, e16 = at((2026, 12, 31, 12, 0), 'にしきの里'); p_.click('.chip[data-r=oonejime]'); d6 = p_.evaluate(FD); t6 = p_.inner_text('#focusbar'); c_.close()   # 運休の木曜
    check(d5[:2] == [None, 0] and d6[:2] == [None, 0] and '今日は運休' in t5 and '今日は運休' in t6, '大根占コミュニティ：土日と 12/31 は「今日は運休」で全部薄く（v61）')
    def cd(when, stop):
        c_, p_, e_ = at(when, stop); p_.click('#tab-all'); p_.click('.rsel button[data-r="oonejime"]')
        return c_, p_, e_, p_.inner_text('.cday')
    c_, p_, e17, u1 = cd((2026, 12, 31, 12, 0), '池田')
    alt = p_.evaluate("[...document.querySelectorAll('#v-all table.ctab')].map(t=>[...t.querySelectorAll('tbody tr:first-child td')].map(x=>x.textContent+(x.classList.contains('alt')?'-':'+')))")
    check('今日は運休' in u1 and '水曜日' in u1 and '1/6（水）' in u1 and alt[1] == ['13:00-', '13:30+'], f'時刻表の一言：池田は水曜日だけ、次は1/6、冬休みの列が濃い（{alt}）（v62）')
    p_.click('.chip[data-r=oonejime]'); p_.click('.fsel button[data-c=tue]'); y1 = p_.get_attribute('.csel button[aria-pressed=true]', 'data-c')
    p_.click('.csel button[data-c=fri]'); y2 = p_.evaluate('focusDay'); c_.close()
    check(y1 == 'tue' and y2 == 'fri', '地図と時刻表の曜日がそろう（どちらを押しても）（v62）')
    c_, p_, e18, u2 = cd((2027, 1, 2, 12, 0), '段神社前'); c_.close()
    c_, p_, e19, u3 = cd((2027, 1, 7, 12, 0), '白井公民館前'); al3 = p_.evaluate("[...document.querySelectorAll('#v-all table.ctab')][1].querySelector('td.alt').textContent"); c_.close()
    c_, p_, e20, u4 = cd((2027, 1, 18, 12, 0), '木場バス停'); c_.close()
    c_, p_, e21, u5 = cd((2027, 1, 18, 12, 0), '役場前'); c_.close()
    check('土曜日なので運休' in u2 and '1/4（月）' in u2 and '1/8（金）' in u3 and al3 == '13:30' and '巡回バス' in u4 and '1/19（火）' in u4 and '月〜金の毎日' in u5, f'時刻表の一言：土曜・冬休みの境目・巡回・毎日停まるバス停（v62）')
    # v63：第三者の点検で見つかったところ
    TS = "[...document.querySelectorAll('#v-all .tblwrap table')].every(t=>[...t.querySelectorAll('tbody tr')].every(r=>{const v=[...r.cells].slice(1).map(x=>x.textContent).filter(x=>/^\\d/.test(x)).map(x=>{const [h,m]=x.split(':');return h*60+ +m});return v.every((x,i)=>!i||x>=v[i-1])}))"
    so = []; errs63 = []
    for w in ((2026, 12, 31, 8, 0), (2027, 1, 4, 8, 0), (2027, 1, 10, 8, 0)):
        c_, p_, ee = at(w, '大根占'); p_.click('#tab-all')
        for rid in ('tashiro', 'kaigan', 'chuo', 'airport', 'direct'):
            p_.click(f'.rsel button[data-r="{rid}"]')
            if not p_.evaluate(TS): so.append((w[1:3], rid))
        errs63 += ee; c_.close()
    check(not so, f'時刻表の便が、どの路線・どの日も時刻順に並ぶ（{so}）（v63）')
    c_, p_, ee = at((2026, 12, 31, 8, 0), '川北公民館前'); errs63 += ee
    nt = p_.is_visible('#notice'); v1 = p_.inner_text('#v-next'); b1 = p_.inner_text('#nextbar'); p_.click('#tab-go'); nt = nt and p_.is_visible('#notice')
    p_.click('#tab-all'); nt = nt and p_.is_visible('#notice'); p_.click('.rsel button[data-r="tashiro"]'); o1 = p_.inner_text('#v-all'); c_.close()
    check(nt and '今日は運休' in o1, '年末年始のお知らせが3つの画面とも出て、田代の時刻表にも運休と出る（v63）')
    check('1/8（金）' in v1 and '運休' in b1 and '終わりました' not in b1, '運休をはさんでも次の便（1/8）が出て、帯は「運休」（v63）')
    c_, p_, ee = at((2027, 1, 5, 8, 0), '段神社前'); errs63 += ee; v2 = p_.inner_text('#v-next'); b2 = p_.inner_text('#nextbar'); n2 = p_.is_visible('#notice'); c_.close()
    check('走るのは月曜日' in v2 and '平日は、' not in v2 and '今日は便がありません' in b2 and '終わりました' not in b2 and not n2, '曜日ちがいの日は「今日は走りません。走るのは月曜日」（v63）')
    # v64：実際の日付で計算・勝手に変えない・30秒ごとの描き直し
    c_, p_, ee = at((2027, 1, 12, 8, 0), '段神社前'); errs63 += ee; p_.click('#tab-go')
    ng = p_.evaluate("""(()=>{let n=0;const S=Object.values(ROUTES.find(r=>r.id==='oonejime').dirs).flatMap(d=>d.stops),U=[...new Set(S)];
      for(let k=0;k<7;k++){const d=addDays(jstNow(),k);for(const a of U.slice(0,12))for(const b of U.slice(12,26))for(const x of plans(a,b,dayCtx(d)))if(x.p.some(l=>!runs(l.t,routeHol(l.r,dayCtx(d)),d)))n++}return n})()""")
    check(ng == 0, '行き先から：その日に走らない便を組み合わせない（v64）'); c_.close()
    c_, p_, ee = at((2027, 1, 5, 12, 0), '大根占'); errs63 += ee; p_.click('#tab-go')
    pd = p_.evaluate("[document.querySelectorAll('.pastd .it.past').length,document.querySelectorAll('#v-go>.it.past').length,document.querySelector('.pastd').open]")
    check(pd[0] > 0 and pd[1:] == [0, False], f'行き先から：過ぎた便はたたむ（{pd}）（v64）')
    p_.focus('#v-go .gosel button:nth-child(1)'); p_.clock.run_for(31000); f1 = p_.evaluate("document.activeElement.dataset.d")
    p_.click('#tab-all'); p_.click('.rsel button[data-r="kaigan"]'); p_.evaluate("document.querySelector('#v-all .tblwrap').scrollLeft=150"); p_.clock.run_for(31000)
    sl = p_.evaluate("document.querySelector('#v-all .tblwrap').scrollLeft")
    check(f1 and sl > 0, f'30秒たっても、選んでいたボタンと表の横の位置が戻らない（{f1}・{sl}）（v64）')
    p_.evaluate("touched=true;navigator.geolocation.getCurrentPosition=ok=>ok({coords:{latitude:31.2715,longitude:130.7932}});locate(true)"); k1 = p_.input_value('#stop')
    p_.evaluate("touched=false;locate(true)"); k2 = p_.input_value('#stop')
    check(k1 == '大根占' and k2 != '大根占', f'操作中は、現在地が届いてもバス停を勝手に変えない（{k1}→{k2}）（v64）')
    small = p_.evaluate("[...document.querySelectorAll('.chip,.seg button,.rsel button,#bigtxt,.nb-tg')].filter(b=>b.offsetHeight<44&&b.offsetHeight>0).map(b=>b.textContent)")
    check(not small, f'おもなボタンの高さが44px以上（{small}）（v64）'); c_.close()
    # v65：日付を選んだら、大根占コミュニティの地図・時刻表もその日のコースに
    c_, p_, ee = at((2026, 12, 31, 18, 0), '池田'); errs63 += ee; p_.click('.chip[data-r=oonejime]'); p_.click('#tab-all')
    ST = "[focusDay,document.querySelector('.csel [aria-pressed=true]').dataset.c]"
    p_.click('.seg button[data-mode="date"]'); p_.click('#cal [data-mv="1"]'); p_.click('#cal [data-day="5"]'); g1 = p_.evaluate(ST); q1 = p_.inner_text('.cday')
    p_.evaluate('pickDate(2027,1,6)'); g2 = p_.evaluate(ST); p_.evaluate('pickDate(2027,1,9)'); g3 = p_.evaluate('focusDay'); q3 = p_.inner_text('#focusbar') + p_.inner_text('.cday')
    p_.evaluate('pickDate(2027,1,6)'); p_.click('#focusbar > button')
    op = p_.evaluate("(()=>{const f=d=>lines.oonejime.filter(p=>!p.casing&&p.days===d).map(p=>p.l.options.opacity);return [Math.min(...f('3')),Math.max(...f('1'))]})()")
    ms = p_.evaluate("['段神社前','笹原公民館前','役場前','大根占'].map(s=>markers[s].options.opacity)")   # 1/6（水）
    check(ms[0] < .5 and ms[1:] == [1, 1, 1], f'その日に停まらないバス停の印も薄い（{ms}）（v66）')
    rd = p_.evaluate("['笹原公民館前','段神社前','大根占'].map(s=>markers[s].options.radius)")
    p_.evaluate("map.setView(STOP_POS['笹原公民館前'],14,{animate:false})"); p_.wait_for_timeout(300)
    p_.evaluate("(()=>{const q=map.latLngToContainerPoint(STOP_POS['笹原公民館前']).add([12,8]);map.fire('click',{containerPoint:q,latlng:map.containerPointToLatLng(q)})})()"); near = p_.input_value('#stop')
    p_.select_option('#stop', '池田'); p_.wait_for_timeout(200)
    check(rd[1] < rd[0] < rd[2] and near == '笹原公民館前', f'大根占コミュニティのバス停は小さく、近くを押しても選べる（{rd}・{near}）（v67）')
    p_.click('.seg button[data-mode="auto"]'); q4 = p_.inner_text('.cday'); c_.close()
    check(g1 == ['tue', 'tue'] and '1/5（火）は「池田」に停まりません' in q1 and g2 == ['wed', 'wed'] and g3 is None and q3.count('1/9（土）は運休') == 2 and '今日は運休' in q4, f'日付を選ぶと、大根占コミュニティの地図と時刻表もその日になる（{g1}{g2}{g3}）（v65）')
    check(op[0] == 1 and op[1] < .5, f'最初の地図でも、その日に走らないコースは薄い（{op}）（v65）')
    c_, p_, ee = at((2027, 1, 5, 12, 0), '大根占'); errs63 += ee; p_.click('#tab-all'); p_.click('#stopbtn'); p_.wait_for_timeout(200)
    od = p_.evaluate("['.chip','.rsel button','.sh-tabs button'].map(q=>[...document.querySelectorAll(q)].map(b=>b.dataset.r).join())"); c_.close()
    check(set(od) == {'oonejime,tashiro,kaigan,chuo,direct,airport'}, f'路線の並びが3か所とも同じ：大根占・田代・海岸線・中央線・直行・空港（{od[0]}）（v69）')
    e4x = errs63 + e8 + e9 + e10 + e11 + e12 + e13 + e14 + e15 + e16 + e17 + e18 + e19 + e20 + e21
    check(not e4x, '大根占コミュニティでエラーが出ていない ' + ' / '.join(e4x[:3]))
    c, pg, e4 = at((2026, 11, 20, 21, 30), '大根占')
    bar = pg.inner_text('#nextbar')
    check('明日の始発' in bar and '7:05' in bar and bar.index('鹿屋方面') < bar.index('内之牧方面'), '夜：帯に明日の始発（土曜の鹿屋方面 7:05）が早い順に出る')
    fc = pg.locator('#v-next .next.first').first
    check(fc.count() == 1 and '明日 11月21日（土）の始発' in fc.inner_text() and '7:05' in fc.inner_text() and '今日の便は終わりました' in fc.inner_text(), '夜：くわしい画面に明日の始発を大きな枠で出す（v49）')
    c.close()
    c, pg, e5 = at((2026, 12, 31, 7, 0), '花瀬橋')
    bar = pg.inner_text('#nextbar'); vn5 = pg.inner_text('#v-next')
    check('年末年始で運休' in bar and '1/2（土）の始発' in bar and '年末年始のため今日は運休' in vn5, '12/31：田代地区コミュニティバスは運休、次は1/2')
    c.close()
    c, pg, e6 = at((2026, 12, 30, 7, 0), '根占')
    bar = pg.inner_text('#nextbar'); vn = pg.inner_text('#v-next')
    check('鹿屋営業所' in pg.inner_text('#notice') and '8:15発' in vn, '12/30：年末年始のお知らせ・海岸線はふだんの時刻')
    c.close()
    c, pg, e7 = at((2026, 11, 20, 9, 0), '大根占')
    pg.click('.favtg'); pg.select_option('#stop', '工業高校前'); pg.wait_for_timeout(200); pg.click('.favtg'); pg.wait_for_timeout(200)
    pg.reload(); pg.wait_for_timeout(800)
    favs = pg.eval_on_selector_all('.fav', 'e=>e.map(x=>x.textContent)')
    pg.click('.fav >> nth=0'); pg.wait_for_timeout(300)
    check(favs == ['★ 大根占', '★ 工業高校前'] and pg.input_value('#stop') == '大根占', f'よく使うバス停：登録・保存・押して切り替え {favs}')
    check(pg.evaluate("Object.keys(localStorage).every(k=>k.startsWith('bus:'))"), '端末の記録は bus: 付き')
    c.close()
    c, pg, e8 = at((2026, 11, 20, 8, 0), '霧島市役所前')
    vn = pg.inner_text('#v-next')
    check('一般道（高隈・牧之原）経由の便だけ' in vn and '9:08' in vn and '560円' in vn, '霧島市役所前：止まる便の説明と、空港まで560円')
    c.close(); e7 += e8
    c, pg, e9 = at((2026, 11, 20, 6, 0), '大根占')
    pg.click('#tab-go'); pg.click('[data-d="鹿児島空港"]'); pg.wait_for_timeout(300)
    g = pg.inner_text('#v-go')
    order = pg.evaluate("(()=>{const a=document.querySelector('#v-go [data-d]'),b=document.getElementById('gofrom');return !!(a.compareDocumentPosition(b)&Node.DOCUMENT_POSITION_FOLLOWING)})()")
    check(order and g.index('どこへ行きますか') < g.index('出発：') and pg.locator('.gohint').count() == 0, '行き先から：行き先が上、出発がその下（v48）')
    pg.click('[data-d="神川"]'); pg.wait_for_timeout(200)
    check(pg.locator('.gohint').count() == 1 and pg.locator('.gosel.qf.hl').count() == 1, '行き先から：錦江町どうしのときは「出発を変える」を目立たせる')
    pg.evaluate("goHome='大根占';store.set('goHome','大根占')")
    pg.click('[data-d="鹿児島空港"]'); pg.wait_for_timeout(200); g = pg.inner_text('#v-go')
    check('11:32 → 13:50着' in g and '8:27 → 11:00着' in g and '7:05 → 11:00着' not in g and '3,350円' in g, '行き先から：大根占→空港（同じ到着の早い便は出さない、運賃の合計）')
    pg.click('[data-d="鹿児島中央駅"]'); pg.wait_for_timeout(200); g = pg.inner_text('#v-go')
    check('11:32 → 14:32着' in g and '2,510円' in g, '行き先から：大根占→鹿児島中央駅（直行バスに乗り継ぎ、910円＋1,600円）')
    wa = pg.evaluate("[[2026,11,23,1],[2026,11,3,2],[2026,11,21,6],[2026,11,20,5],[2027,5,3,1],[2027,5,5,3]].map(([y,m,d,wd])=>weekendAdj({y,m,d,wd}))")
    check(wa == [True, False, True, False, True, True], f'直行バスの週末ダイヤ：土日につながる祝日だけ（{wa}）')
    pg.click('[data-f="鹿児島空港"]'); pg.wait_for_timeout(300); g = pg.inner_text('#v-go')
    check(pg.input_value('#stop') == '鹿児島空港' and '16:40 → 19:09着' in g and pg.get_attribute('[data-d="大根占"]', 'aria-pressed') == 'true', '行き先から：出発を空港に変えると乗るバス停も空港になり、行き先はさっきの大根占（帰り道）')
    st = pg.evaluate("planText(goPlans[goPlans.length-1])")
    check('鹿児島空港 16:40発 → 大根占 19:09着' in st and '鹿屋で乗り継ぎ' in st and 'kinko-bus' in st and pg.locator('.sendbtn').count() == len(pg.evaluate('goPlans')), f'この行き方を送る：送る文ができる（{st.splitlines()[1] if st else ""}）')
    check('norimono' not in pg.content() and 'kagoshima_kotsu/" target' in pg.inner_html('#v-go') and pg.is_hidden('#reportp'), '運行情報へのリンク・知らせる先は設定するまで出さない')
    pg.click('[data-d="田代麓"]'); pg.wait_for_timeout(200)
    check(pg.get_attribute('[data-d="田代麓"]', 'aria-pressed') == 'true' and '田代麓' in pg.inner_text('#v-go'), '行き先から：帰りの行き先を田代麓に変えられる')
    pg.select_option('#stop', '鹿児島中央駅'); pg.wait_for_timeout(300)
    check(pg.get_attribute('[data-d="田代麓"]', 'aria-pressed') == 'true' and '✓ 鹿児島中央駅 ▼' in pg.inner_text('#v-go') and '鹿児島中央駅\n→\n田代麓' in pg.inner_text('.gosum'), '鹿児島中央駅を選んでも、帰りの行き先は田代麓のまま')
    pg.select_option('#stop', '内之牧'); pg.wait_for_timeout(300); g = pg.inner_text('#v-go')
    check('乗り継ぎ2回' in g and pg.get_attribute('#tab-go', 'aria-selected') == 'true', '行き先から：内之牧→空港は乗り継ぎ2回、バス停を変えても画面はそのまま')
    c.close(); e7 += e9
    c, pg, e10 = at((2026, 11, 20, 8, 0), '大根占')
    pg.click('#bigtxt'); pg.wait_for_timeout(300); pg.reload(); pg.wait_for_timeout(800)
    big = pg.evaluate("document.body.classList.contains('big')")
    tabh = pg.evaluate("Math.max(...[...document.querySelectorAll('.tabs button')].map(b=>b.getBoundingClientRect().height))")
    check(big and pg.inner_text('#bigtxt') == '文字 小' and pg.evaluate('document.documentElement.scrollWidth') <= 390 and tabh < 70, f'文字を大きく：覚えている・横にはみ出さない・タブが1行（{tabh:.0f}px）')
    c.close(); e7 += e10
    c, pg, e11 = at((2026, 11, 23, 10, 0), '神川')
    k = pg.evaluate("(()=>{const r=ROUTES.find(x=>x.id==='kaigan'),c=ROUTES.find(x=>x.id==='chuo');const i=r.dirs.a.stops.indexOf('南大隅高校前'),j=c.dirs.b.stops.indexOf('南大隅高校前');return [r.trips[0].times[i],c.trips[1].times[j],FARES.kaigan.yen[FARES.kaigan.stops.indexOf('南大隅高校前')][FARES.kaigan.stops.indexOf('鹿屋')]]})()")
    check(k == ['6:16', '12:19', 1010], '南大隅高校前：海岸線 6:16・中央線 12:19・鹿屋まで1,010円（v50）')
    pg.click('.chip[data-r=kaigan]'); pg.wait_for_timeout(600)
    fb = pg.inner_text('#focusbar')
    op = pg.evaluate("[lines.chuo.find(p=>!p.casing).l.options.opacity, lines.kaigan.find(p=>!p.casing).l.options.opacity, focusLines.length>0]")
    check('主なバス停 10か所' in fb, '海岸線は「主なバス停」と表示（南大隅高校前を足して10か所）')
    check('海岸線' in fb and op[0] < 0.5 and op[1] == 1 and op[2] and pg.get_attribute('.chip[data-r=kaigan]', 'aria-pressed') == 'true', f'路線のボタン：選んだ路線だけ濃く、ほかは薄く、上に路線名（{op}）')
    pg.click('.chip[data-r=kaigan]'); pg.wait_for_timeout(300)
    check(pg.is_hidden('#focusbar') and pg.evaluate("lines.chuo.find(p=>!p.casing).l.options.opacity") == 1, '同じボタンをもう一度押すと全路線の表示に戻る')
    c.close(); e7 += e11
    c = br.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
    pg = c.new_page(); e12 = []; pg.on('pageerror', lambda e: e12.append(str(e)))
    pg.clock.install(time=datetime.datetime.fromisoformat('2026-11-20T08:00:00+09:00'))
    pg.goto(URL); pg.wait_for_timeout(800)
    hidden = pg.evaluate("Object.entries(markers).filter(([s,m])=>MID.has(s)).every(([s,m])=>getComputedStyle(m.getTooltip().getElement()).display==='none')")
    check(pg.evaluate('map.getZoom()') == 12 and hidden, '開いたときの拡大率では、中くらいのバス停の名前は出さない')
    pg.select_option('#stop', '大根占'); pg.wait_for_timeout(300)
    h1 = pg.evaluate("Math.round(document.getElementById('nextbar').getBoundingClientRect().height)")
    one = pg.inner_text('#nextbar')
    pg.click('#nextbar .nb-tg'); pg.wait_for_timeout(200)
    h2 = pg.evaluate("Math.round(document.getElementById('nextbar').getBoundingClientRect().height)")
    check(h1 < 60 and '大根占 から 根占方面' in one and '8:04' in one and 'ほか3方面' in one and h2 > h1 + 40 and pg.evaluate("localStorage.getItem('bus:nbOpen')") == '1', f'帯：最初は1行（{h1}px）、押すと広がり（{h2}px）覚える')
    c.close(); e7 += e12
    check(not (e4 + e5 + e6 + e7), 'エラーが出ていない（4） ' + ' / '.join((e4 + e5 + e6 + e7)[:3]))
    br.close()

print('\n結果:', 'すべてOK' if not fails else f'{len(fails)}件NG')
sys.exit(1 if fails else 0)
