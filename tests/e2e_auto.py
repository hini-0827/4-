import sys, tempfile, time, json, threading, asyncio
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app")); sys.path.insert(0, str(Path(__file__).parent))
import mock
from dataclasses import replace
from insu import sites, ui, clients as K, engine as E
P = {"nps": mock.serve("npsB"), "nhis": mock.serve("nhisA"), "comwel": mock.serve("com")}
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

# 등록 없이 자동으로: 로그인만 사람이
for c in w.site_check.values(): c.setChecked(True)
answered = 0
def logins():
    global answered
    n = [d for k, d in ev if k == "login"]
    if len(n) > answered:
        answered = len(n); ks = [{s.name: s.key for s in new}[x] for x in n[-1]["site"].split(", ")]
        print("로그인 요청:", n[-1]["site"], "| 열린 탭:", [k for k in ks]); w.grab().save("/tmp/login.png")
        human(lambda c: [page(c, k).locator("button:has-text('로그인'), img").first.click() for k in ks]); w.p_ok.click()
_pump = pump
shots = set()
def shot():
    if w.finished == 6 and "a" not in shots and w.running: shots.add("a"); w.show_time(); w.grab().save("/tmp/run.png"); print("표시:", w.time_lb.text())
def pump(cond, t=60): _pump(lambda: (logins(), shot(), cond())[2], t)
def human(f, _h=human):
    global pump
    p, pump = pump, _pump
    try: _h(f)
    finally: pump = p
def run(label):
    mock.LOG.clear(); n = sum(1 for k, _ in ev if k == "done"); t = time.time(); w.start()
    pump(lambda: sum(1 for k, _ in ev if k == "done") > n, 400)
    print(f"\n== {label} {time.time()-t:.0f}s |", w.log.text())
    for r in range(w.table.rowCount()): print("  ", [w.table.item(r, c).text() for c in range(5)])
    print("   요청:", mock.LOG)

import os
if not os.environ.get("ONLY_FAIL"):
    w.check_all(True); run("자동 12월")
    import openpyxl
    for f in sorted((tmp / "out").rglob("*.*")):
        if f.suffix == ".xlsx": a = openpyxl.load_workbook(f).active; print("  ", f.relative_to(tmp / "out"), "<-", a["B1"].value, a["B2"].value, a["C2"].value)
        elif f.is_file(): print("   ??", f)
    print("msgs", msgs)
    w.site_check["nps"].setChecked(False); w.site_check["comwel"].setChecked(False); w.month.setValue(5); run("자동 5월 (기간 바꾸기, 건강보험)")
else: w.check_all(True); w.site_check["nps"].setChecked(False); w.site_check["comwel"].setChecked(False)
# 화면이 전혀 다를 때: 두 곳만 해 보고 멈추고 진단 파일
w.month.setValue(10); ui.AUTO["nhis"][1]["texts"] = ["없는단추"]; run("메뉴를 못 찾는 경우")
print(msgs[-1]); d = next((tmp / "진단").glob("*.txt")).read_text("utf-8-sig"); print(d[:1800]); print("개인정보:", any(x in d for f in mock.FIRMS for x in (f[0], f[1])))
w.grab().save("/tmp/auto.png"); w.close(); w.engine._kill_profile_browsers()
