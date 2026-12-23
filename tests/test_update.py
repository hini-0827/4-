"""업데이트: 받아서 바꾸기, 잘못된 파일 거부, 화면 알림 · 글꼴."""
import io, os, sys, tempfile, time, unittest, zipfile, shutil
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
from insu import updater as U, ui, clients as K, APP_VERSION

def pack(version, extra=None, runtime=1, drop=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("4--main/README.md", "x")
        for f in APP.rglob("*.py"):
            t = f.read_text("utf-8"); n = f.relative_to(APP).as_posix()
            if n in drop: continue
            if n == "insu/__init__.py": t = t.replace(f'"{APP_VERSION}"', f'"{version}"').replace("RUNTIME = 1", f"RUNTIME = {runtime}")
            z.writestr("4--main/app/" + n, t)
        for k, v in (extra or {}).items(): z.writestr(k, v)
    return b.getvalue()

class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()) / "프로그램"; self.app = self.d / "app"
        shutil.copytree(APP, self.app); (self.app / "app.ico").write_text("i"); (self.app / "old.txt").write_text("o")
    def ver(self): return U.parse((self.app / "insu/__init__.py").read_text("utf-8")).version
    def test_install(self):
        self.assertEqual(U.install_zip(pack("9.0.0"), self.app), "9.0.0")
        self.assertEqual(self.ver(), "9.0.0"); self.assertTrue((self.app / "app.ico").exists()); self.assertFalse((self.app / "old.txt").exists())
        self.assertEqual(sorted(p.name for p in self.d.iterdir()), ["app"])
    def test_refuse(self):
        for data in (pack(APP_VERSION), pack("9.0.0", runtime=2), pack("9.0.0", {"4--main/app/insu/bad.py": "def ("}), b"nope",
                     pack("9.0.0", {"4--main/app/../../evil.py": "1"}), pack("9.0.0", drop=("main.py",))):
            with self.assertRaises(RuntimeError): U.install_zip(data, self.app)
            self.assertEqual(self.ver(), APP_VERSION); self.assertTrue((self.app / "old.txt").exists())
    def test_ui(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication([]); app.setStyle("Fusion")
        s = K.Store(Path(tempfile.mkdtemp())); s.add_many([("(주)가나", "12345678900")]); w = ui.Main(s); w.show()
        w.on_up_info({"value": U.Info("9.0.0", 1, "예시")}); self.assertFalse(w.up_box.isHidden())
        d = ui.SettingsDialog(w); d.show(); self.assertFalse(d.up_b.isHidden())
        d.size_box.setValue(17); self.assertEqual(app.font().pixelSize(), 17); app.processEvents(); w.grab().save("/tmp/set1.png"); d.grab().save("/tmp/set2.png")
        d.reject(); self.assertEqual(app.font().pixelSize(), 13)
        d = ui.SettingsDialog(w); d.size_box.setValue(15); d.accept(); self.assertEqual(ui.Main(K.Store(s.dir)).font_cfg()[1], 15)
        got = []; QMessageBox.information = staticmethod(lambda *a: got.append(a[2])); w.busy = True; w.do_update(); self.assertFalse(w.updating); self.assertTrue(got)
        w.on_up_info({"value": U.Info(APP_VERSION, 1, "")}); self.assertEqual(w.update_state(), ("최신 버전입니다.", False))
unittest.main()
