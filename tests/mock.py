"""모의 EDI 두 곳. 국민연금형: 넥사크로처럼 div 표 + mousedown에 닫히는 선택창. 건강보험형: 일반 표 + 새 창 + 그림 단추."""
import http.server, io, json, threading, urllib.parse as U
import openpyxl

FIRMS = [("(주)가나", "12345678900"), ("가나상사", "22233444440"), ("다라전자", "33344555550"),
         ("마바식품", "44455666660"), ("사아물산", "55566777770")]
NO_NOTICE = {"33344555550"}          # 12월 고지 없음
LIE = {"44455666660"}                # 사이트가 엉뚱한 사업장 파일을 주는 경우
LOG = []

NPS = """<meta charset=utf-8><title>nps</title><body>
<div id=top></div><div id="mainframe.work"></div><script>
const F=%s, NO=%s; let cur=null; const Q=s=>document.getElementById(s);
function top_(){Q('top').innerHTML = sessionStorage.in ? `<span>로그아웃</span> <div id="mainframe.top.btn_change" style="display:inline-block;border:1px solid">사업장전환</div> <b>${cur?cur[0]+' '+cur[1]:'업무대행사무소'}</b>
 <div id="mainframe.top.menu" style="display:inline-block;border:1px solid">국민연금보험료 결정내역</div>` : '<button onclick="sessionStorage.in=1;top_()">로그인</button>';
 if(!sessionStorage.in) return;
 Q('mainframe.top.btn_change').onclick=()=>{let f=F; const draw=()=>{Q('mainframe.work').innerHTML=
  `<div id="mainframe.pop"><input id="mainframe.pop.edt"><div id="mainframe.pop.btn" style="display:inline-block">조회</div>`+f.map((x,i)=>
  `<div id="mainframe.pop.grd.body.gridrow_${i}"><div id="mainframe.pop.grd.body.gridrow_${i}.cell_${i}_0" style="display:inline-block;width:150px"><div>${x[0]}</div></div><div id="mainframe.pop.grd.body.gridrow_${i}.cell_${i}_1" style="display:inline-block"><div>${x[1].slice(0,3)}-${x[1].slice(3,5)}-${x[1].slice(5,10)}-${x[1][10]}</div></div></div>`).join('')+'</div>';
  let typed=''; const inp=Q('mainframe.pop.edt'); inp.addEventListener('keyup',()=>typed=inp.value);
  Q('mainframe.pop.btn').onclick=()=>{f=F.filter(x=>x[1].includes(typed.replace(/-/g,'')));setTimeout(draw,200)};
  document.querySelectorAll('[id*=gridrow_]').forEach(e=>{if(!/gridrow_\\d+$/.test(e.id))return;const i=+e.id.split('_').pop();
   e.addEventListener('pointerup',()=>{cur=f[i];Q('mainframe.work').innerHTML='';top_()})})}; draw()};
 Q('mainframe.top.menu').onclick=()=>{if(!cur){alert('사업장을 고르세요');return}
  const rows=[['2026-12-21','2차'],['2026-12-17','1차'],['2026-11-17','1차']].filter(r=>!(NO.includes(cur[1])&&r[0].startsWith('2026-12')));
  Q('mainframe.work').innerHTML=rows.map((r,i)=>`<div id="mainframe.g.body.gridrow_${i}"><div id="mainframe.g.body.gridrow_${i}.cell_${i}_0" style="display:inline-block;width:120px">${r[0]}</div><div id="mainframe.g.body.gridrow_${i}.cell_${i}_1" style="display:inline-block">${r[1]} 결정내역</div></div>`).join('')+'<div id=d></div>';
  rows.forEach((r,i)=>Q('mainframe.g.body.gridrow_'+i).onclick=()=>{Q('d').innerHTML=`<div id="mainframe.g.btn_xls" style="border:1px solid;width:90px">엑셀저장</div>`;
   Q('mainframe.g.btn_xls').onclick=()=>{location.href='/xls?no='+cur[1]+'&d='+r[0]+'&c='+U(r[1])}})}}
const U=encodeURIComponent; top_();
</script>"""

NHIS = """<meta charset=utf-8><title>nhis</title><body><div id=a></div><script>
const F=%s;
function draw(){a.innerHTML=sessionStorage.in?`<img alt="로그아웃" width=40 height=20><table>`+F.map(f=>`<tr><td>${f[0]}</td><td>${f[1]}</td><td><a href="#" onclick="window.open('/n?no=${f[1]}','_blank');return false">선택</a></td></tr>`).join('')+'</table>'
 :'<img alt="공동인증서 로그인" width=40 height=20 onclick="sessionStorage.in=1;draw()">'} draw();
</script>"""
NHIS2 = """<meta charset=utf-8><body><b>%s</b> <select name=yy><option>2025년</option><option selected>2026년</option></select>
<select name=mm>%s</select> <input type=button value="조회" onclick="r.innerHTML='<img alt=엑셀 width=60 height=20 onclick=go()>'"><div id=r></div>
<script>function go(){if(confirm('내려받으시겠습니까?'))location.href='/xls?no=%s&d=2026-'+document.querySelector('[name=mm]').value+'-01&c=h'}</script>"""


# 앞 거래처 목록이 남아 있고 [조회]를 눌러야 바뀌는 국민연금형
def nps_stale(h):
    h = h.replace("let cur=null;", "let cur=null, owner=null;")
    a = h.index("Q('mainframe.top.menu').onclick=()=>{"); b = h.index("const U=encodeURIComponent")
    body = h[a:b].replace("Q('mainframe.top.menu').onclick=()=>{if(!cur){alert('사업장을 고르세요');return}",
                          "Q('mainframe.top.menu').onclick=()=>{if(!owner)owner=cur; list()}; const list=()=>{")
    body = body.replace("cur[1]", "owner[1]").replace(
        "'<div id=d></div>';", "'<div id=d></div><div>처리기간</div><div id=\"mainframe.g.btn_q\" style=\"border:1px solid;width:60px\">조회</div>'; Q('mainframe.g.btn_q').onclick=()=>{owner=cur;setTimeout(list,300)};")
    return h[:a] + body + h[b:]


NPSB = """
const pick=()=>{let by='사업장명'; Q('mainframe.work').innerHTML=''; Q('d2').innerHTML=`<div id="mainframe.p" style="position:fixed;left:80px;top:120px;background:#fff;border:1px solid;width:600px;height:320px">
<div>업무사업장 선택</div><div id="mainframe.p.cbo_gb" style="display:inline-block;width:120px;height:24px;border:1px solid"><input id="mainframe.p.cbo_gb.comboedit:input" readonly style="width:80px" value="사업장명"><span id="mainframe.p.cbo_gb.dropbutton">v</span></div>
<input id="mainframe.p.edt"><div id="mainframe.p.btn" style="display:inline-block;border:1px solid">조회</div><div id=pl></div><div id=gg style="height:150px"></div><div id="mainframe.p.ok" style="display:inline-block;border:1px solid">선택</div></div>`;
 let v='',sel=null; const inp=Q('mainframe.p.edt'); inp.onkeyup=()=>v=inp.value;
 Q('mainframe.p.cbo_gb.dropbutton').onclick=()=>{pl.innerHTML='<div>사업장명</div><div>사업장관리번호</div>';[...pl.children].forEach(c=>c.onclick=()=>{by=c.innerText;Q('mainframe.p.cbo_gb.comboedit:input').value=by;pl.innerHTML=''})};
 Q('mainframe.p.btn').onclick=()=>{const f=F.filter(x=>by=='사업장명'?v&&x[0].includes(v):x[1]==v);
  gg.innerHTML=f.map((x,i)=>`<div id="mainframe.p.g.body.gridrow_${i}"><div id="mainframe.p.g.body.gridrow_${i}.cell_${i}_0">${x[1]}</div><div id="mainframe.p.g.body.gridrow_${i}.cell_${i}_1">${x[0]}</div></div>`).join('');
  f.forEach((x,i)=>Q('mainframe.p.g.body.gridrow_'+i).onclick=()=>sel=x)};
 Q('mainframe.p.ok').onclick=()=>{if(sel){cur=sel;Q('d2').innerHTML='';top_();Q('mainframe.top.btn_change').onclick=pick;
  if(!Q('mainframe.work').innerHTML)Q('mainframe.work').innerHTML='<ul><li>[EDI] 12월 2차 연금보험료 결정내역 발송 예상시간 안내[11:00~] 2026-12-21</li><li>[EDI] 12월 1차 연금보험료 결정내역 안내 2026-12-17</li></ul>'}}};
document.body.insertAdjacentHTML('beforeend','<div id=d2></div>');
if(!sessionStorage.in) Q('top').innerHTML='사업장 관리번호 <input> <button onclick="sessionStorage.in=1;Q(\\'top\\').innerHTML=\\'\\';pick()">로그인</button>'; else pick();"""

NHIS_A = """<meta charset=utf-8><body><div id=a></div><script>
const F=%s; let cur=null;
function notice(){a.innerHTML='<img alt="로그아웃" width=40 height=20><img alt="홈" width=40 height=20 onclick="draw()"><h3>공지사항</h3>'}
function draw(){a.innerHTML=sessionStorage.in?`<img alt="로그아웃" width=40 height=20><b id=h>${cur?cur[0]:'사무소'}</b> <a href="#" id=p>위임사업장 선택(업무대행)</a>
 <input title="서식검색"><div style="display:flex;gap:500px"><div><b>알림판</b> <img alt="전체보기" width=50 height=20 onclick="notice()"><img alt="더보기" width=50 height=20 onclick="notice()"></div>
 <div><img alt="받은문서" width=60 height=20> <img alt="전체보기" width=50 height=20 onclick="if(cur)window.open('/docs?no='+cur[1])"></div></div><div id=pop></div>`
 :'<img alt="공동인증서 로그인" width=40 height=20 onclick="sessionStorage.in=1;draw()">';
 if(window.p) p.onclick=()=>{pop.innerHTML='<select id=by><option>사업장명</option><option>사업장관리번호</option></select> <input id=kw> <button id=go>조회</button><div id=ls></div>';go.onclick=()=>{ls.innerHTML='<table><tr><th>사업장</th><th>번호</th></tr>'+F.filter(f=>kw.value&&f[by.selectedIndex].includes(kw.value)).map((f,i)=>`<tr data-i=${i}><td>${f[0]}</td><td>${f[1]}</td></tr>`).join('')+'</table>';
 pop.querySelectorAll('tr[data-i]').forEach(r=>r.onclick=()=>{cur=F.find(f=>f[1]==r.cells[1].innerText);setTimeout(draw,300)})}}} draw();
</script>"""
NHIS_D = """<meta charset=utf-8><body><b>%s</b><div>조회기간 <input value="2026-09-23"> ~ <input value="2026-12-23"> <button onclick="load()">조회</button> <button>문서내용보기</button></div>
<table id=t></table><script>const no='%s';function load(){const [a,b]=[...document.querySelectorAll('input')].map(x=>x.value);
 const R=[['2026-12-19','가입자고지 전월 변동내역'],['2026-12-19','가입자 고지(산출) 내역서(건강)'],['2026-11-19','가입자 고지(산출) 내역서(건강)'],['2026-05-19','가입자 고지(산출) 내역서(건강)']].filter(r=>r[0]>=a&&r[0]<=b);
 t.innerHTML='<tr><th>받은일자</th><th>서식명</th></tr>'+R.map(r=>`<tr ondblclick="window.open('/view?no='+no+'&d=${r[0]}&x='+(${r[1].includes('변동')}?1:0))"><td>${r[0]}</td><td>${r[1]}</td></tr>`).join('')} load();</script>"""
VIEW = """<meta charset=utf-8><body><img title="인쇄" width=20 height=20> <img title="파일변환" width=20 height=20 onclick="m.style.display='block'"><div id=m style="display:none"><div>PDF (*.pdf)</div><div onclick="location.href='/xls?no=%s&d=%s&c=%s'">Excel (*.xlsx)</div></div>"""
COM = """<meta charset=utf-8><body><div id=a></div><script>const F=%s;
if(!sessionStorage.in) a.innerHTML='<button onclick="sessionStorage.in=1;location.reload()">로그인</button>'; else {
a.innerHTML=`<a>로그아웃</a> <a href="#" id=m1>정보조회</a><div id=s></div><div id=b></div>`;
m1.onclick=()=>{s.innerHTML='<a href="#" id=m2>부과고지 보험료 조회(20209)</a>';m2.onclick=()=>{let tab='고용';
b.innerHTML=`<table><tr><th>관리번호</th><td><input id=no></td><td><select id=y><option>2025<option selected>2026</select></td><td><select id=m>${[...Array(12)].map((_,i)=>`<option>${String(i+1).padStart(2,'0')}`).join('')}</select></td></tr></table><button id=q>조회</button><div id=r></div>
<button id=z>당월보험료 부과내역조회(간편조회)</button>`;
q.onclick=()=>{const f=F.find(x=>x[1]==no.value.replace(/-/g,''));r.innerHTML=`<span>${f[0]}</span> <a href="#" id=t1>고용보험</a> <a href="#" id=t2>산재보험</a>`;t1.onclick=()=>tab='go';t2.onclick=()=>tab='sj'};
z.onclick=()=>window.open('/view?no='+no.value.replace(/-/g,'')+'&d='+y.value+'-'+m.value+'-01&x='+tab)}}}</script>"""


class H(http.server.BaseHTTPRequestHandler):
    kind = ""

    def log_message(self, *a): pass

    def do_GET(self):
        u = U.urlparse(self.path); q = dict(U.parse_qsl(u.query))
        names = {n: k for k, n in FIRMS}
        ct, extra = "text/html; charset=utf-8", {}
        if u.path == "/xls":
            LOG.append((self.kind, q["no"], q["d"], q["c"]))
            no = "12345678900" if q["no"] in LIE and self.kind.startswith("nps") else q["no"]
            wb = openpyxl.Workbook(); ws = wb.active
            ws.append(["사업장", names[no], "관리번호", no]); ws.append(["고지월", q["d"], q["c"]]); ws.append(["홍길동", 100000])
            b = io.BytesIO(); wb.save(b); body = b.getvalue()
            ct = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            extra = {"Content-Disposition": 'attachment; filename="r.xlsx"'}
        elif u.path == "/docs":
            body = (NHIS_D % (names[q["no"]], q["no"])).encode()
        elif u.path == "/view":
            body = (VIEW % (q["no"], q["d"], q["x"])).encode()
        elif self.kind == "nhisA":
            body = (NHIS_A % json.dumps(FIRMS)).encode()
        elif self.kind == "com":
            body = (COM % json.dumps(FIRMS)).encode()
        elif u.path == "/n":
            body = (NHIS2 % (names[q["no"]], "".join(f'<option value={m}>{m:02d}월</option>' for m in range(1, 13)), q["no"])).encode()
        elif self.kind == "npsB":     # 로그인 직후 사업장 고르는 창(로그아웃 글자 없음, 조회 전 빈 표, combo 조건) + 공지사항 줄
            h = nps_stale(NPS)
            h = h.replace("<b>${cur?cur[0]+' '+cur[1]:'업무대행사무소'}</b>", "<input readonly value=\"${cur?cur[0]:''}\"><input readonly value=\"${cur?cur[1]:''}\">")
            h = h.replace('<div id="mainframe.top.menu" style="display:inline-block;border:1px solid">국민연금보험료 결정내역</div>', """
<div style="position:relative;display:inline-block;width:180px" onmouseenter="Q('dd').style.height='70px'" onmouseleave="Q('dd').style.height='0'"><div>국민연금보험료 결정내역</div>
<div id=dd style="position:absolute;top:20px;left:0;height:0;overflow:hidden;background:#fff;width:200px;z-index:5"><div style="padding:6px" id="mainframe.top.menu">국민연금보험료 결정내역</div><div>결정내역 조회신청(업무대행)</div></div></div>""")
            h = h.replace("top_();\n</script>", NPSB + "\n</script>")
            body = (h % (json.dumps(FIRMS), json.dumps(list(NO_NOTICE)))).encode()
        elif self.kind == "npsA":
            body = (nps_stale(NPS) % (json.dumps(FIRMS), json.dumps(list(NO_NOTICE)))).encode()
        else:
            body = (NPS % (json.dumps(FIRMS), json.dumps(list(NO_NOTICE))) if self.kind == "nps" else NHIS % json.dumps(FIRMS)).encode()
        self.send_response(200); self.send_header("Content-Type", ct)
        for k, v in extra.items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


def serve(kind):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("H" + kind, (H,), {"kind": kind}))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]
