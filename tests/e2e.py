import sys, tempfile, time, json, threading, asyncio
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app")); sys.path.insert(0, str(Path(__file__).parent))
import mock
from dataclasses import replace
from insu import sites, ui, clients as K, engine as E
P = {k: mock.serve(k) for k in ("nps", "nhis")}
new = [replace(s, url=f"http://127.0.0.1:{P[s.key]}/", host=f"127.0.0.1:{P[s.key]}") if s.key in P else s for s in sites.SITES]
sites.SITES[:] = new; sites.BY_KEY.update({s.key: s for s in new})
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication([]); app.setStyle("Fusion"); f = app.font(); f.setFamily("Noto Sans CJK KR"); f.setPixelSize(13); app.setFont(f); app.setStyleSheet(ui.css())
msgs = []
for n in ("warning", "information"): setattr(QMessageBox, n, staticmethod(lambda *a: msgs.append(a[2])))
QMessageBox.question = staticmethod(lambda *a: (msgs.append(a[2]), QMessageBox.StandardButton.Yes)[1])
tmp = Path(tempfile.mkdtemp()); st = K.Store(tmp)
st.add_many(mock.FIRMS)
w = ui.Main(st, E.NoticeEngine(lambda *_: None, tmp / "browser", step_timeout_ms=3000, sites=new)); w.show()
w.root_edit.setText(str(tmp / "out")); w.year.setValue(2026); w.month.setValue(12)
ev = []; orig = w.on_event
w.bridge.event.connect(lambda k, d: ev.append((k, d)))
def pump(cond, t=60):
    e = time.time() + t
    while time.time() < e:
        app.processEvents(); time.sleep(.02)
        if cond(): return
    raise SystemExit(f"TIMEOUT msgs={msgs} log={w.log.text()} last={ev[-5:]}")
def human(js_steps):
    """사람 역할: 별도 연결로 진짜 마우스·키보드 입력"""
    err = []
    def go():
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as p:
                b = p.chromium.connect_over_cdp(f"http://127.0.0.1:{w.engine._port}")
                js_steps(b.contexts[0]); time.sleep(.6); b.close()
        except Exception as x: err.append(x)
    t = threading.Thread(target=go); t.start(); pump(lambda: not t.is_alive()); 
    if err: raise err[0]
page = lambda c, k: [p for p in c.pages if str(P[k]) in p.url][0]
seen = lambda kind, n=0: (lambda: sum(1 for k, _ in ev if k == kind) > n)

# --- 국민연금 순서 등록
w.table.selectRow(0); w.start_record("nps"); pump(seen("login"))
human(lambda c: page(c, "nps").click("text=로그인")); w.p_ok.click(); pump(seen("rec_ready"))
w.grab().save("/tmp/rec.png")
def nps(c):
    p = page(c, "nps")
    p.get_by_text("사업장전환").click(); p.locator("input").click(); p.keyboard.type("12345678900"); p.get_by_text("조회", exact=True).click(); time.sleep(.5)
    p.get_by_text("(주)가나", exact=True).click(); time.sleep(.6)
    p.get_by_text("국민연금보험료 결정내역").click(); p.get_by_text("2026-12-17").click()
    p.get_by_text("엑셀저장").click(); time.sleep(1)
human(nps); pump(lambda: w.steps.count() >= 7, 10); w.grab().save("/tmp/rec2.png"); w.save_record(); pump(seen("rec_done"))
for s in w.recipes.get("nps"): print(ui.recipes.describe(s), {k: v for k, v in s.items() if k in ("needs", "inside", "kind")})
print("msgs", msgs)
# --- 건강보험 순서 등록
w.table.selectRow(0); w.start_record("nhis"); pump(seen("login", 1))
human(lambda c: page(c, "nhis").click("img")); w.p_ok.click(); pump(seen("rec_ready", 1))
def nhis(c):
    p = page(c, "nhis"); p.get_by_text("선택").first.click(); time.sleep(1.2)
    q = [x for x in c.pages if "/n?" in x.url][0]
    q.select_option("[name=yy]", label="2025년"); q.select_option("[name=yy]", label="2026년"); q.select_option("[name=mm]", "11"); q.select_option("[name=mm]", "12"); q.click("text=조회"); q.on("dialog", lambda d: None); q.click("img", no_wait_after=True); time.sleep(1.5)
human(nhis); w.save_record(); pump(seen("rec_done", 1))
for s in w.recipes.get("nhis"): print(ui.recipes.describe(s), s.get("pick"), s.get("needs"))
print("msgs", msgs); print("관리번호 유출:", "1234567890" in (tmp / "받는순서.json").read_text())
# --- 받기: 12월
def run(label):
    mock.LOG.clear(); n = sum(1 for k, _ in ev if k == "done"); t = time.time(); w.start()
    pump(lambda: sum(1 for k, _ in ev if k == "done") > n, 120)
    print(f"\n== {label} {time.time()-t:.0f}s |", w.log.text())
    for r in range(w.table.rowCount()): print("  ", [w.table.item(r, c).text() for c in range(5)])
    print("   요청:", mock.LOG)
w.check_all(True); run("12월 전체")
w.grab().save("/tmp/done.png")
for f in sorted((tmp / "out").rglob("*.xlsx")):
    import openpyxl; a = openpyxl.load_workbook(f).active; print("  ", f.relative_to(tmp / "out"), "<-", a["B1"].value, a["B2"].value)
run("다시(받은 곳 건너뛰기)")
w.month.setValue(11); run("11월")
# 순서 없음/거래처 없는 순서는 거부
print(ui.check_steps([{"do": "save_pdf"}], st.clients[0])[:30])
w.close(); w.engine._kill_profile_browsers()
