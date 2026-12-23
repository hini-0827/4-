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


class H(http.server.BaseHTTPRequestHandler):
    kind = ""

    def log_message(self, *a): pass

    def do_GET(self):
        u = U.urlparse(self.path); q = dict(U.parse_qsl(u.query))
        names = {n: k for k, n in FIRMS}
        ct, extra = "text/html; charset=utf-8", {}
        if u.path == "/xls":
            LOG.append((self.kind, q["no"], q["d"], q["c"]))
            no = "12345678900" if q["no"] in LIE and self.kind == "nps" else q["no"]
            wb = openpyxl.Workbook(); ws = wb.active
            ws.append(["사업장", names[no], "관리번호", no]); ws.append(["고지월", q["d"], q["c"]]); ws.append(["홍길동", 100000])
            b = io.BytesIO(); wb.save(b); body = b.getvalue()
            ct = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            extra = {"Content-Disposition": 'attachment; filename="r.xlsx"'}
        elif u.path == "/n":
            body = (NHIS2 % (names[q["no"]], "".join(f'<option value={m}>{m:02d}월</option>' for m in range(1, 13)), q["no"])).encode()
        else:
            body = (NPS % (json.dumps(FIRMS), json.dumps(list(NO_NOTICE))) if self.kind == "nps" else NHIS % json.dumps(FIRMS)).encode()
        self.send_response(200); self.send_header("Content-Type", ct)
        for k, v in extra.items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


def serve(kind):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("H" + kind, (H,), {"kind": kind}))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]
