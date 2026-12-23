"""화면: 거래처 × 공단 표 하나로 고르고, 받고, 결과를 본다."""
from __future__ import annotations

import os
import sys
import threading
import time
from datetime import date
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QObject, Qt, QTimer, QTranslator, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMainWindow,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import APP_NAME, APP_VERSION, clients as K, files, recipes, updater
from .auto import AUTO
from .engine import NoticeEngine, NoticeJob
from .sites import BY_KEY, SITES

INK, SUB, LINE, BG = "#33272E", "#75646D", "#EBDDE4", "#FFFFFF"
PINK, PINK_D, TINT = "#F7C6D9", "#B8487A", "#FDF1F6"
COLORS = {"완료": "#7A4B8C", "확인 필요": "#A65F00", "실패": "#C0353F", "내역 없음": SUB, "진행 중": PINK_D}
def css(px: int = 13) -> str:
    return f"""
* {{ color: {INK}; }}
QMainWindow, QDialog, QWidget#root {{ background: {BG}; }}
QLabel#title {{ font-size: {px + 8}px; font-weight: 700; }}
QLabel#sub {{ color: {SUB}; }}
QLabel#h {{ font-weight: 700; }}
QPushButton {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 8px; padding: 7px 13px; }}
QPushButton:hover {{ background: {TINT}; }}
QPushButton:focus {{ border-color: {PINK_D}; }}
QPushButton:disabled {{ color: #BBAEB5; background: #FAF7F8; }}
QPushButton#go {{ background: {PINK}; border-color: {PINK}; font-weight: 700; padding: 8px 24px; }}
QPushButton#go:hover {{ background: #F3B3CC; }}
QPushButton#go:disabled {{ background: #F6E9EF; border-color: #F6E9EF; }}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QListWidget {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 8px;
  padding: 6px 8px; selection-background-color: {PINK}; selection-color: {INK}; }}
QLineEdit, QSpinBox {{ min-height: {px + 9}px; padding: 4px 8px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: #FFFFFF; border: 1px solid {LINE}; selection-background-color: {TINT}; selection-color: {INK}; }}
QTableWidget {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 10px; gridline-color: transparent;
  selection-background-color: {TINT}; selection-color: {INK}; }}
QTableWidget::item {{ border-bottom: 1px solid #F6EEF2; padding: 2px 6px; }}
QHeaderView::section {{ background: {TINT}; border: none; border-bottom: 1px solid {LINE}; padding: 8px 6px;
  font-weight: 700; }}
QFrame#panel {{ background: {TINT}; border: 1px solid {PINK}; border-radius: 10px; }}
QFrame#box {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 10px; }}
QProgressBar {{ background: {TINT}; border: none; border-radius: 3px; }}
QProgressBar::chunk {{ background: {PINK_D}; border-radius: 3px; }}
"""
C_NAME, C_NO, C_SITE = 0, 1, 2


DEFAULT_FONT = "Malgun Gothic" if sys.platform.startswith("win") else "Noto Sans CJK KR"


def apply_font(family: str, px: int) -> None:
    app = QApplication.instance()
    f = QFont(family or DEFAULT_FONT)
    f.setPixelSize(px)
    app.setFont(f)
    app.setStyleSheet(css(px))


def secs_text(s: float) -> str:
    s = int(round(s))
    if s < 60:
        return f"{s}초"
    if s < 3600:
        return f"{s // 60}분 {s % 60:02d}초"
    return f"{s // 3600}시간 {s % 3600 // 60:02d}분"


def lab(text: str, name: str = "") -> QLabel:
    w = QLabel(text)
    w.setObjectName(name)
    return w


def btn(text: str, fn, name: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolTip(tip)
    b.clicked.connect(lambda _c=False: fn())
    return b


class Bridge(QObject):
    event = Signal(str, object)


class AddDialog(QDialog):
    """한 줄에 한 곳씩: 상호 + 사업자번호(또는 사업장관리번호). 엑셀에서 두 칸을 복사해 붙여도 됨."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("거래처 추가")
        self.resize(500, 340)
        v = QVBoxLayout(self)
        v.addWidget(lab("한 줄에 한 곳씩, 상호와 사업자번호를 적어 주세요.", "h"))
        t = lab("엑셀에서 두 칸을 복사해 붙여 넣어도 됩니다. 사업자번호 10자리는 끝에 0을 붙여 사업장관리번호로 만듭니다. "
                "관리번호가 다른 사업장은 11자리를 그대로 적어 주세요.", "sub")
        t.setWordWrap(True)
        v.addWidget(t)
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("가나상사  123-45-67890")
        v.addWidget(self.edit, 1)
        bb = QDialogButtonBox()
        bb.addButton("추가", QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def items(self):
        return parse_lines(self.edit.toPlainText())


class SettingsDialog(QDialog):
    """글꼴 · 업데이트. 글꼴은 고르는 대로 바로 보이고, 취소하면 되돌린다."""

    def __init__(self, main: "Main"):
        super().__init__(main)
        self.main = main
        self.before = main.font_cfg()
        self.setWindowTitle("설정")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(12)
        v.addWidget(lab("글꼴", "h"))
        r = QHBoxLayout()
        self.family = QComboBox()
        fams = [f for f in QFontDatabase.families(QFontDatabase.WritingSystem.Korean)
                if not f.startswith("@") and not QFontDatabase.isPrivateFamily(f)]
        cur = self.before[0] or DEFAULT_FONT
        ko = QFont(cur).family()
        for f in fams:
            self.family.addItem(f)
        k = self.family.findText(cur)
        if k < 0:                                   # 맑은 고딕 ↔ Malgun Gothic 처럼 이름이 다르게 보이는 경우
            alias = {"Malgun Gothic": "맑은 고딕"}.get(cur, ko)
            k = self.family.findText(alias)
        if k < 0:
            self.family.insertItem(0, cur)
            k = 0
        self.family.setCurrentIndex(k)
        self.size_box = QSpinBox()
        self.size_box.setRange(11, 20)
        self.size_box.setValue(self.before[1])
        self.size_box.setFixedWidth(64)
        self.size_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.size_box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        r.addWidget(self.family, 1)
        r.addSpacing(6)
        r.addWidget(lab("크기"))
        r.addWidget(btn("−", lambda: self.size_box.stepDown(), tip="작게"))
        r.addWidget(self.size_box)
        r.addWidget(btn("+", lambda: self.size_box.stepUp(), tip="크게"))
        v.addLayout(r)
        r = QHBoxLayout()
        r.addWidget(lab("가나다 ABC 123-45-67890-0", "sub"), 1)
        r.addWidget(btn("기본 글꼴로", self.reset))
        v.addLayout(r)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {LINE};")
        v.addWidget(line)
        v.addWidget(lab("업데이트", "h"))
        self.up_text = lab("", "sub")
        self.up_text.setWordWrap(True)
        v.addWidget(self.up_text)
        r = QHBoxLayout()
        self.check_b = btn("업데이트 확인", lambda: main.check_update(True))
        self.up_b = btn("지금 업데이트", main.do_update, "go")
        r.addWidget(self.check_b)
        r.addWidget(self.up_b)
        r.addStretch(1)
        v.addLayout(r)
        v.addSpacing(6)
        r = QHBoxLayout()
        r.addStretch(1)
        r.addWidget(btn("취소", self.reject))
        r.addWidget(btn("저장", self.accept, "go"))
        v.addLayout(r)
        self.family.currentTextChanged.connect(lambda _t: self.preview())
        self.size_box.valueChanged.connect(lambda _v: self.preview())
        self.refresh()

    def value(self) -> tuple[str, int]:
        return self.family.currentText(), self.size_box.value()

    def preview(self) -> None:
        self.main.set_font(*self.value())

    def reset(self) -> None:
        for name in (DEFAULT_FONT, "맑은 고딕"):
            if self.family.findText(name) >= 0:
                self.family.setCurrentText(name)
                break
        self.size_box.setValue(13)

    def refresh(self) -> None:
        text, can = self.main.update_state()
        self.up_text.setText(f"지금 버전 {APP_VERSION}\n{text}")
        self.up_b.setVisible(can)
        self.check_b.setEnabled(not self.main.updating)
        self.up_b.setEnabled(not self.main.updating)

    def accept(self) -> None:
        fam, px = self.value()
        self.main.store.data["config"].update(font=fam, font_px=px)
        self.main.store.save()
        super().accept()

    def reject(self) -> None:
        self.main.set_font(*self.before)
        super().reject()


def parse_lines(text: str):
    import re
    out, bad = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.search(r"\d[\d-]{8,}\d", line)
        no = K.norm_no(m.group(0)) if m else ""
        name = (line[:m.start()] + " " + line[m.end():]).strip(" \t,|") if m else ""
        if no and name:
            out.append((" ".join(name.split()), no))
        else:
            bad += 1
    return out, bad


class Main(QMainWindow):
    def __init__(self, store: K.Store | None = None, engine: NoticeEngine | None = None):
        super().__init__()
        self.store = store or K.Store()
        self.recipes = recipes.RecipeStore(self.store.dir / "받는순서.json")
        self.bridge = Bridge(self)
        self.bridge.event.connect(self.on_event)
        self.engine = engine or NoticeEngine(lambda k, d: None, self.store.dir / "browser")
        self.engine.on_event = lambda k, d: self.bridge.event.emit(k, d)
        self.jobs: dict[int, NoticeJob] = {}
        self.finished = 0
        self.busy = False
        self.rec: dict | None = None
        self.loading = False
        self.new_info: updater.Info | None = None
        self.update_msg = ""
        self.updating = False
        self.settings: SettingsDialog | None = None
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1080, 760)
        self.setMinimumSize(820, 560)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(26, 20, 26, 18)
        v.setSpacing(12)

        # ---- 새 버전 알림 ----
        self.up_box = QFrame()
        self.up_box.setObjectName("panel")
        ur = QHBoxLayout(self.up_box)
        ur.setContentsMargins(16, 8, 10, 8)
        self.up_lb = QLabel()
        self.up_lb.setWordWrap(True)
        ur.addWidget(self.up_lb, 1)
        self.up_now = btn("지금 업데이트", self.do_update, "go")
        ur.addWidget(self.up_now)
        ur.addWidget(btn("나중에", self.up_box.hide))
        self.up_box.hide()
        v.addWidget(self.up_box)

        head = QHBoxLayout()
        head.addWidget(lab("4대보험 고지내역 받기", "title"))
        head.addStretch(1)
        t = date.today()
        cfg = self.store.data["config"]
        self.year, self.month = QSpinBox(), QSpinBox()
        self.year.setRange(2015, 2100)
        self.month.setRange(1, 12)
        self.year.setSuffix("년")
        self.month.setSuffix("월")
        self.year.setValue(t.year)
        self.month.setValue(t.month)
        for s in (self.year, self.month):
            s.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            s.valueChanged.connect(lambda _v: self.fill_table())
        self.prev_b = btn("‹", lambda: self.move_month(-1), tip="이전 달")
        self.next_b = btn("›", lambda: self.move_month(1), tip="다음 달")
        head.addWidget(lab("고지월", "h"))
        for x in (self.prev_b, self.year, self.month, self.next_b):
            head.addWidget(x)
        head.addSpacing(10)
        self.set_b = btn("설정", self.open_settings)
        head.addWidget(self.set_b)
        v.addLayout(head)

        # ---- 공단 ----
        sr = QHBoxLayout()
        sr.setSpacing(12)
        self.site_check: dict[str, QCheckBox] = {}
        self.site_state: dict[str, QLabel] = {}
        self.site_btn: dict[str, QPushButton] = {}
        on = cfg.get("sites", ["nps", "nhis"])
        for s in SITES:
            box = QFrame()
            box.setObjectName("box")
            h = QHBoxLayout(box)
            h.setContentsMargins(14, 9, 10, 9)
            c = QCheckBox(s.name)
            c.setChecked(s.key in on)
            c.toggled.connect(lambda _c: self.save_cfg())
            f = c.font()
            f.setBold(True)
            c.setFont(f)
            st = lab("", "sub")
            b = btn("직접 등록", lambda s=s: self.site_button(s.key),
                    tip="자동으로 안 될 때만 쓰세요. 거래처 하나로 직접 받아 보면 그 순서를 기억해 반복합니다.")
            h.addWidget(c)
            h.addWidget(st, 1)
            h.addWidget(b)
            self.site_check[s.key], self.site_state[s.key], self.site_btn[s.key] = c, st, b
            sr.addWidget(box, 1)
        v.addLayout(sr)

        # ---- 거래처 ----
        cr = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("상호 · 번호로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(260)
        self.search.textChanged.connect(lambda _t: self.fill_table())
        cr.addWidget(self.search)
        self.all_b = btn("모두 체크", lambda: self.check_all(True))
        self.none_b = btn("체크 해제", lambda: self.check_all(False))
        self.redo_b = btn("못 받은 곳만 체크", self.check_failed, tip="이 고지월에 실패 · 확인 필요였던 거래처만 체크합니다.")
        for b in (self.all_b, self.none_b, self.redo_b):
            cr.addWidget(b)
        self.count = lab("", "sub")
        cr.addWidget(self.count)
        cr.addStretch(1)
        self.xl_b = btn("엑셀에서 가져오기", self.import_excel, tip="상호와 사업자번호(또는 사업장관리번호) 칸이 있는 엑셀 파일")
        self.add_b = btn("추가", self.add_clients)
        self.del_b = btn("삭제", self.delete_clients, tip="표에서 고른 줄을 목록에서 지웁니다.")
        for b in (self.xl_b, self.add_b, self.del_b):
            cr.addWidget(b)
        v.addLayout(cr)

        self.table = QTableWidget(0, 2 + len(SITES))
        self.table.setHorizontalHeaderLabels(["상호", "사업장관리번호"] + [s.name for s in SITES])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(C_NO, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(C_NO, 170)
        self.table.itemChanged.connect(self.item_changed)
        self.table.cellDoubleClicked.connect(self.open_file)
        self.table.cellClicked.connect(self.show_detail)
        v.addWidget(self.table, 1)

        # ---- 안내 · 물음 ----
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        pv = QVBoxLayout(self.panel)
        pv.setContentsMargins(16, 12, 16, 12)
        self.panel_text = QLabel()
        self.panel_text.setWordWrap(True)
        pv.addWidget(self.panel_text)
        self.steps = QListWidget()
        self.steps.setMaximumHeight(120)
        pv.addWidget(self.steps)
        pr = QHBoxLayout()
        pr.addStretch(1)
        self.p_pdf = btn("지금 화면 PDF로 저장", lambda: self.engine.record_add({"do": "save_pdf", "name": ""}),
                         tip="엑셀 저장 단추가 없는 화면이면 이 단추로 저장 단계를 넣습니다.")
        self.p_undo = btn("마지막 단계 취소", lambda: self.engine.record_undo())
        self.p_cancel = btn("취소", self.cancel_record)
        self.p_save = btn("순서 저장", self.save_record, "go")
        self.p_ok = btn("로그인 완료", lambda: self.engine.answer("retry"), "go")
        self.p_next = btn("확인 없이 진행", lambda: self.engine.answer("next"))
        self.p_stop = btn("중지", self.stop)
        for b in (self.p_pdf, self.p_undo, self.p_cancel, self.p_next, self.p_stop, self.p_save, self.p_ok):
            pr.addWidget(b)
        pv.addLayout(pr)
        self.panel.hide()
        v.addWidget(self.panel)

        # ---- 저장 위치 · 시작 ----
        fr = QHBoxLayout()
        fr.addWidget(lab("저장 위치", "h"))
        self.root_edit = QLineEdit(cfg.get("root") or str(Path.home() / "Documents" / "4대보험 고지내역"))
        self.root_edit.setReadOnly(True)
        fr.addWidget(self.root_edit, 1)
        fr.addWidget(btn("변경", self.choose_root))
        fr.addWidget(btn("폴더 열기", self.open_root))
        self.skip_done = QCheckBox("이미 받은 곳 건너뛰기")
        self.skip_done.setChecked(cfg.get("skip_done", True))
        self.skip_done.toggled.connect(lambda _c: self.save_cfg())
        fr.addSpacing(8)
        fr.addWidget(self.skip_done)
        self.stop_b = btn("중지", self.stop)
        self.go_b = btn("받기 시작", self.start, "go")
        fr.addWidget(self.stop_b)
        fr.addWidget(self.go_b)
        v.addLayout(fr)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.time_lb = lab("", "h")
        self.time_lb.hide()
        v.addWidget(self.time_lb)
        v.addWidget(self.bar)
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.show_time)
        self.running: tuple[int, float] | None = None      # (작업, 시작한 때)
        self.spent = 0.0                                   # 끝난 건에 쓴 시간 (로그인 기다린 시간은 뺌)
        self.took: dict[str, list[float]] = {}
        self.log = lab("", "sub")
        self.log.setWordWrap(True)
        v.addWidget(self.log)
        QShortcut(QKeySequence.StandardKey.Delete, self.table, activated=self.delete_clients)
        self.set_font(*self.font_cfg())
        self.refresh_sites()
        self.fill_table()
        self.sync()
        self.up_timer = QTimer(self)                  # 켤 때 한 번, 그 뒤 3시간마다
        self.up_timer.setInterval(3 * 3600 * 1000)
        self.up_timer.timeout.connect(self.check_update)
        if not self.store.clients:
            self.log.setText("먼저 [엑셀에서 가져오기]나 [추가]로 거래처를 넣어 주세요.")

    # ================= 설정 · 업데이트 =================
    def font_cfg(self) -> tuple[str, int]:
        c = self.store.data["config"]
        try:
            px = min(20, max(11, int(c.get("font_px", 13))))
        except (TypeError, ValueError):
            px = 13
        return str(c.get("font") or DEFAULT_FONT), px

    def set_font(self, family: str, px: int) -> None:
        apply_font(family, px)
        self.table.verticalHeader().setDefaultSectionSize(px + 23)
        self.table.setColumnWidth(C_NO, px * 11 + 27)
        for s in (self.year, self.month):
            s.setFixedWidth(px * 4 + 26)
        self.search.setMaximumWidth(px * 15 + 65)
        self.steps.setMaximumHeight(px * 7 + 30)

    def open_settings(self) -> None:
        self.settings = SettingsDialog(self)
        self.settings.exec()
        self.settings = None

    def update_state(self) -> tuple[str, bool]:
        i = self.new_info
        if self.updating:
            return self.update_msg, False
        if i and i.newer:
            text = f"새 버전 {i.version}이(가) 있습니다." + (f" {i.note}" if i.note else "")
            if i.needs_full:
                return text + "\n이번 버전은 전체 압축 파일을 새로 받아야 합니다.", False
            return text + (" 받는 중에는 업데이트할 수 없습니다." if self.busy or self.rec else ""), not (self.busy or self.rec)
        return self.update_msg or "[업데이트 확인]을 누르면 새 버전이 있는지 봅니다.", False

    def _in_background(self, fn, kind: str) -> None:
        def go():
            try:
                self.bridge.event.emit(kind, {"value": fn()})
            except Exception as e:  # noqa: BLE001
                self.bridge.event.emit(kind, {"error": str(e)[:200] or e.__class__.__name__})
        threading.Thread(target=go, daemon=True).start()

    def check_update(self, asked: bool = False) -> None:
        if self.updating:
            return
        self.asked = asked
        self.update_msg = "확인하는 중…"
        self._in_background(updater.check, "up_info")
        if self.settings:
            self.settings.refresh()

    def on_up_info(self, d: dict) -> None:
        if "error" in d:
            self.update_msg = "새 버전을 확인하지 못했습니다. 인터넷 연결을 봐 주세요."
        else:
            self.new_info = d["value"]
            self.update_msg = "최신 버전입니다."
            if self.new_info.newer:
                self.up_lb.setText(self.update_state()[0])
                self.up_now.setVisible(not self.new_info.needs_full)
                self.up_box.show()
        if self.settings:
            self.settings.refresh()

    def do_update(self) -> None:
        if self.updating or not self.new_info:
            return
        if self.busy or self.rec:
            QMessageBox.information(self.settings or self, "업데이트", "고지내역을 받는 중입니다. 끝난 뒤 업데이트해 주세요.")
            return
        self.updating = True
        self.update_msg = "업데이트를 받는 중…"
        self.up_lb.setText(self.update_msg)
        self.up_now.setEnabled(False)
        self.go_b.setEnabled(False)
        if self.settings:
            self.settings.refresh()
        self._in_background(updater.install, "up_done")

    def on_up_done(self, d: dict) -> None:
        self.updating = False
        self.up_now.setEnabled(True)
        self.sync()
        if "error" in d:
            self.update_msg = d["error"]
            self.up_lb.setText(d["error"])
            QMessageBox.warning(self.settings or self, "업데이트", f"업데이트하지 못했습니다.\n{d['error']}")
            if self.settings:
                self.settings.refresh()
            return
        QMessageBox.information(self.settings or self, "업데이트", f"{d['value']} 버전으로 업데이트했습니다.\n프로그램을 다시 켭니다.")
        if self.settings:
            self.settings.accept()
        self.engine.shutdown(3)
        updater.restart()
        QApplication.quit()

    # ================= 표 =================
    @property
    def ym(self) -> str:
        return f"{self.year.value()}-{self.month.value():02d}"

    def move_month(self, d: int) -> None:
        n = self.year.value() * 12 + self.month.value() - 1 + d
        self.year.setValue(n // 12)
        self.month.setValue(n % 12 + 1)

    def show_detail(self, row: int, col: int) -> None:
        """칸을 누르면 잘린 사유를 아래 줄에 모두 보여 준다."""
        if self.busy or self.rec or col < C_SITE:
            return
        no = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        st = self.store.status(self.ym, no, SITES[col - C_SITE].key)
        if st:
            self.log.setText(f"{self.table.item(row, 0).text()} · {SITES[col - C_SITE].name}: {st.get('status')}"
                             + (f" — {st['detail']}" if st.get("detail") else ""))

    def visible(self) -> list[dict]:
        q = self.search.text().strip().lower()
        qd = recipes.digits(q)
        return [c for c in self.store.clients if not q or q in c["name"].lower() or (qd and qd in c["no"])]

    def fill_table(self) -> None:
        self.loading = True
        cs = self.visible()
        self.table.setRowCount(len(cs))
        for r, c in enumerate(cs):
            a = QTableWidgetItem(c["name"])
            a.setFlags(a.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            a.setCheckState(Qt.CheckState.Checked if c.get("on") else Qt.CheckState.Unchecked)
            a.setData(Qt.ItemDataRole.UserRole, c["no"])
            self.table.setItem(r, C_NAME, a)
            b = QTableWidgetItem(K.fmt_no(c["no"]))
            b.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, C_NO, b)
            for i, s in enumerate(SITES):
                self.table.setItem(r, C_SITE + i, self.status_item(self.store.status(self.ym, c["no"], s.key)))
        self.loading = False
        self.update_count()

    def status_item(self, st: dict) -> QTableWidgetItem:
        s, detail = st.get("status", ""), st.get("detail", "")
        more = detail if s != "완료" else (secs_text(st["secs"]) if st.get("secs") else "")
        it = QTableWidgetItem(s + (f" · {more}" if more else "") if s else "–")
        it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        it.setForeground(QColor(COLORS.get(s, "#BBAEB5")))
        tip = [x for x in (detail, *(Path(f).name for f in st.get("files", []))) if x]
        if st.get("files"):
            tip.append("두 번 누르면 파일이 열립니다")
        it.setToolTip("\n".join(tip))
        return it

    def row_of(self, no: str) -> int:
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) == no:
                return r
        return -1

    def by_no(self, no: str) -> dict | None:
        return next((c for c in self.store.clients if c["no"] == no), None)

    def item_changed(self, it: QTableWidgetItem) -> None:
        if self.loading:
            return
        no = self.table.item(it.row(), 0).data(Qt.ItemDataRole.UserRole)
        c = self.by_no(no)
        if c is None:
            return
        if it.column() == C_NAME:
            c["on"] = it.checkState() == Qt.CheckState.Checked
            c["name"] = it.text().strip() or c["name"]
        elif it.column() == C_NO:
            new = K.norm_no(it.text())
            if not new or (new != no and self.by_no(new)):
                self.log.setText("번호는 숫자 10자리(사업자번호)나 11자리(관리번호)여야 하고, 다른 거래처와 겹치면 안 됩니다.")
            else:
                c["no"] = new
            self.fill_table()
        self.store.save()
        self.update_count()

    def update_count(self) -> None:
        n = sum(1 for c in self.store.clients if c.get("on"))
        self.count.setText(f"전체 {len(self.store.clients)}곳 · 체크 {n}곳")

    def check_all(self, on: bool) -> None:
        for c in (self.visible() if on else self.store.clients):
            c["on"] = on
        self.store.save()
        self.fill_table()

    def check_failed(self) -> None:
        keys = self.sites_on()
        n = 0
        for c in self.store.clients:
            c["on"] = any(self.store.status(self.ym, c["no"], k).get("status") in ("실패", "확인 필요", "중지됨")
                          for k in keys)
            n += c["on"]
        self.store.save()
        self.fill_table()
        self.log.setText(f"못 받은 거래처 {n}곳을 체크했습니다." if n else "이 고지월에 못 받은 거래처가 없습니다.")

    def open_file(self, row: int, col: int) -> None:
        if col < C_SITE:
            return
        no = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        for f in self.store.status(self.ym, no, SITES[col - C_SITE].key).get("files", []):
            if os.path.exists(f):
                QDesktopServices.openUrl(QUrl.fromLocalFile(f))

    # ================= 거래처 넣기 =================
    def report_add(self, items, bad) -> None:
        new, dup = self.store.add_many(items)
        self.fill_table()
        msg = f"거래처 {new}곳을 넣었습니다."
        if dup:
            msg += f" 이미 있던 {dup}곳은 그대로 두었습니다."
        if bad:
            msg += f" 번호나 상호가 맞지 않는 {bad}줄은 뺐습니다."
        self.log.setText(msg)

    def import_excel(self) -> None:
        p, _f = QFileDialog.getOpenFileName(self, "거래처 엑셀 고르기", "", "엑셀 (*.xlsx *.xlsm *.xls *.csv)")
        if not p:
            return
        try:
            items, bad = K.from_rows(K.read_excel(p))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "가져오기", f"파일을 읽지 못했습니다.\n{e}")
            return
        if not items:
            QMessageBox.information(self, "가져오기", "상호와 사업자번호(또는 사업장관리번호) 칸을 찾지 못했습니다.\n"
                                                   "제목 줄에 '상호'와 '사업자번호'가 있는지 봐 주세요.")
            return
        self.report_add(items, bad)

    def add_clients(self) -> None:
        d = AddDialog(self)
        if d.exec():
            self.report_add(*d.items())

    def delete_clients(self) -> None:
        if self.busy or self.rec:
            return
        nos = {self.table.item(i.row(), 0).data(Qt.ItemDataRole.UserRole) for i in self.table.selectedIndexes()}
        if not nos:
            self.log.setText("지울 거래처 줄을 먼저 눌러 골라 주세요.")
            return
        if QMessageBox.question(self, "삭제", f"고른 {len(nos)}곳을 목록에서 지울까요?\n받은 파일은 지우지 않습니다.") \
                != QMessageBox.StandardButton.Yes:
            return
        self.store.data["clients"] = [c for c in self.store.clients if c["no"] not in nos]
        self.store.save()
        self.fill_table()

    # ================= 설정 =================
    def sites_on(self) -> list[str]:
        return [k for k, c in self.site_check.items() if c.isChecked()]

    def save_cfg(self) -> None:
        self.store.data["config"].update(sites=self.sites_on(), root=self.root_edit.text(),
                                         skip_done=self.skip_done.isChecked())
        self.store.save()

    def choose_root(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "저장 위치", self.root_edit.text())
        if d:
            self.root_edit.setText(str(Path(d)))
            self.save_cfg()

    def open_root(self) -> None:
        p = Path(self.root_edit.text())
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "폴더", f"폴더를 만들 수 없습니다.\n{e}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def refresh_sites(self) -> None:
        for k in BY_KEY:
            has = bool(self.recipes.get(k))
            self.site_state[k].setText("등록한 순서로" if has else "자동")
            self.site_btn[k].setText("자동으로" if has else "직접 등록")

    def sync(self) -> None:
        idle = not self.busy and self.rec is None
        for w in (self.go_b, self.year, self.month, self.prev_b, self.next_b, self.xl_b, self.add_b, self.del_b, self.all_b, self.none_b,
                  self.redo_b, *self.site_btn.values(), *self.site_check.values()):
            w.setEnabled(idle)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked if idle
                                   else QAbstractItemView.EditTrigger.NoEditTriggers)
        self.stop_b.setVisible(self.busy)

    def show_panel(self, text: str, *buttons, steps: bool = False) -> None:
        self.panel_text.setText(text)
        self.steps.setVisible(steps)
        for b in (self.p_pdf, self.p_undo, self.p_cancel, self.p_next, self.p_stop, self.p_save, self.p_ok):
            b.setVisible(b in buttons)
        self.panel.show()

    # ================= 순서 등록 =================
    def checked(self) -> list[dict]:
        return [c for c in self.store.clients if c.get("on")]

    def values(self, c: dict) -> dict:
        return recipes.values_for(c["name"], c["no"], self.year.value(), self.month.value())

    def site_button(self, key: str) -> None:
        if not self.recipes.get(key):
            self.start_record(key)
            return
        if QMessageBox.question(self, "자동으로", f"{BY_KEY[key].name}에 등록한 순서를 지우고 자동으로 받을까요?") \
                == QMessageBox.StandardButton.Yes:
            self.recipes.put(key, [])
            self.refresh_sites()

    def start_record(self, key: str) -> None:
        if self.busy or self.rec:
            return
        rows = {i.row() for i in self.table.selectedIndexes()}
        c = None
        if len(rows) == 1:
            c = self.by_no(self.table.item(rows.pop(), 0).data(Qt.ItemDataRole.UserRole))
        elif len(self.checked()) == 1:
            c = self.checked()[0]
        if c is None:
            QMessageBox.information(self, "순서 등록", "표에서 거래처 한 줄을 눌러 고른 뒤 [직접 등록]을 눌러 주세요.\n"
                                                    f"그 거래처의 {self.ym} 고지내역을 직접 받아 보면 순서를 기억합니다.")
            return
        self.rec = {"site": key, "client": c}
        self.steps.clear()
        self.sync()
        self.log.setText(f"{BY_KEY[key].name} 창을 여는 중…")
        self.engine.rec_begin(key, self.values(c))

    def save_record(self) -> None:
        self.p_save.setEnabled(False)
        self.engine.record_stop(True)

    def cancel_record(self) -> None:
        self.engine.record_stop(False)

    def end_record(self) -> None:
        self.rec = None
        self.p_save.setEnabled(True)
        self.panel.hide()
        self.refresh_sites()
        self.sync()

    def finish_record(self, d: dict) -> None:
        site, c = BY_KEY[self.rec["site"]], self.rec["client"]
        steps = d.get("steps") or []
        self.end_record()
        if not d.get("keep"):
            self.log.setText("순서 등록을 취소했습니다.")
            return
        problem = check_steps(steps, c)
        if problem:
            QMessageBox.warning(self, "순서 등록", problem + "\n\n저장하지 않았습니다. 다시 등록해 주세요.")
            self.log.setText("순서를 저장하지 않았습니다.")
            return
        if not recipes.uses_period(steps):
            r = QMessageBox.question(self, "순서 등록", f"고지월({self.ym})을 고르는 단계가 없습니다.\n"
                                     "이대로면 다른 달을 받을 때도 사이트가 처음 보여 주는 달을 받게 됩니다.\n\n그래도 저장할까요?")
            if r != QMessageBox.StandardButton.Yes:
                self.log.setText("순서를 저장하지 않았습니다.")
                return
        self.recipes.put(site.key, steps)
        self.refresh_sites()
        self.log.setText(f"{site.name} 순서를 저장했습니다. 처음에는 거래처 2~3곳만 체크해 받아 보고 파일을 확인해 주세요.")

    # ================= 받기 =================
    def build_jobs(self) -> tuple[list[NoticeJob], int]:
        out, skipped = [], 0
        cs = self.checked()
        names = [files.safe_part(c["name"]) for c in cs]
        for key in self.sites_on():
            site, mine = BY_KEY[key], self.recipes.get(key)
            steps = mine or AUTO[key]
            folder = Path(self.root_edit.text()) / self.ym / site.name.replace("·", "")
            for c in cs:
                st = self.store.status(self.ym, c["no"], key)
                if self.skip_done.isChecked() and st.get("status") == "완료" \
                        and all(os.path.exists(f) for f in st.get("files", [])):
                    skipped += 1
                    continue
                name = c["name"]
                if names.count(files.safe_part(name)) > 1:
                    name = f"{name}({c['no']})"         # 같은 상호가 둘 이상이면 파일 이름에 번호도
                out.append(NoticeJob(len(out) + 1, name, site.doc, steps, self.values(c), self.ym,
                                     folder=str(folder), site=key, auto=not mine))
        return out, skipped

    def start(self) -> None:
        if not self.checked():
            QMessageBox.information(self, "받기", "거래처를 체크해 주세요.")
            return
        if not self.sites_on():
            QMessageBox.information(self, "받기", "받을 공단을 체크해 주세요.")
            return
        jobs, skipped = self.build_jobs()
        if not jobs:
            self.log.setText(f"체크한 거래처는 {self.ym} 고지내역을 이미 모두 받았습니다.")
            return
        try:
            Path(self.root_edit.text()).mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "저장 위치", f"저장 위치에 폴더를 만들 수 없습니다.\n{e}")
            return
        self.jobs = {j.id: j for j in jobs}
        self.finished = 0
        self.done_ids: set[int] = set()
        self.tally: dict[str, int] = {}
        self.busy = True
        self.bar.setRange(0, len(jobs))
        self.bar.setValue(0)
        self.bar.show()
        self.sync()
        self.log.setText(f"{len(jobs)}건을 받습니다." + (f" 이미 받은 {skipped}건은 건너뜁니다." if skipped else ""))
        self.running, self.spent, self.took = None, 0.0, {}
        self.time_lb.setText(f"0 / {len(jobs)}건 · 로그인 기다리는 중")
        self.time_lb.show()
        self.tick.start()
        self.engine.known = [c["no"] for c in self.store.clients]
        self.engine.names = [c["name"] for c in self.store.clients]
        self.auto_failed: list[dict] = []
        self.engine.run(jobs, Path(self.root_edit.text()))

    def show_time(self) -> None:
        """전체 진행 · 경과 · 남은 시간, 지금 받는 칸의 시간."""
        if not self.busy or not self.jobs:
            return
        now = time.monotonic() - self.running[1] if self.running else 0.0
        text = f"{self.finished} / {len(self.jobs)}건 · 경과 {secs_text(self.spent + now)}"
        done = [t for ts in self.took.values() for t in ts]
        if len(done) >= 2 and self.finished < len(self.jobs):
            avg = sum(done) / len(done)
            rest = [j for j in self.jobs.values() if j.id not in self.done_ids]
            left = sum(sum(ts) / len(ts) if (ts := self.took.get(j.site)) else avg for j in rest) - now
            text += f" · 남은 시간 약 {secs_text(max(left, 1))}"
        self.time_lb.setText(text)
        if self.running:
            j = self.jobs[self.running[0]]
            r = self.row_of(j.values["관리번호"])
            if r >= 0:
                it = self.table.item(r, C_SITE + [s.key for s in SITES].index(j.site))
                self.loading = True
                it.setText(f"진행 중 · {secs_text(now)}")
                self.loading = False

    def stop(self) -> None:
        self.engine.stop()
        self.log.setText("중지하는 중… 지금 단계가 끝나면 멈춥니다.")

    # ================= 작업자 알림 =================
    def on_event(self, kind: str, d: dict) -> None:
        if kind == "up_info":
            self.on_up_info(d)
        elif kind == "up_done":
            self.on_up_done(d)
        elif kind == "log":
            self.log.setText(d.get("text", ""))
        elif kind == "login":
            again = "아직 로그인된 화면이 아닙니다. " if d.get("again") else ""
            many = d.get("count", 1) > 1
            how = "창을 모두 열어 두었습니다. 탭을 옮겨 가며 <b>모두</b> 로그인한 뒤" if many else "창에서 사무소 인증서로 로그인한 뒤"
            self.show_panel(f"{again}<b>{d.get('site')}</b> {how} [로그인 완료]를 눌러 주세요. "
                            "비밀번호는 저장하지 않습니다.", self.p_ok, self.p_next, self.p_stop)
        elif kind == "login_ok":
            self.panel.hide()
        elif kind == "help":
            self.show_panel(d.get("text", "직접 처리한 뒤 계속해 주세요."), self.p_next, self.p_stop)
        elif kind == "step":
            j = self.jobs.get(d.get("id"))
            if j:
                self.log.setText(f"{BY_KEY[j.site].name} · {j.client_name} — {d.get('text', '')}")
        elif kind == "item":
            self.on_item(d)
        elif kind == "auto_fail":
            self.auto_failed.append(d)
        elif kind == "rec_ready":
            s, c = BY_KEY[self.rec["site"]], self.rec["client"]
            self.log.setText("누른 순서가 위 목록에 쌓입니다. 로그인과 비밀번호는 기록하지 않습니다.")
            self.show_panel(
                f"<b>{s.name} 순서 등록 중</b> — 열린 창에서 <b>{c['name']} ({K.fmt_no(c['no'])})</b>의 "
                f"<b>{self.ym}</b> 고지내역을 평소처럼 받아 주세요.<br>{s.guide}<br>"
                "거래처를 고르는 것부터 시작하고, 파일을 받은 뒤 [순서 저장]을 누르세요.",
                self.p_pdf, self.p_undo, self.p_cancel, self.p_save, steps=True)
        elif kind == "rec_step":
            self.steps.clear()
            for i, st in enumerate(d.get("steps") or [], 1):
                self.steps.addItem(f"{i}. {recipes.describe(st)}")
            self.steps.scrollToBottom()
        elif kind == "rec_done" and self.rec:
            self.finish_record(d)
        elif kind == "rec_cancel":
            self.end_record()
            self.log.setText("순서 등록을 취소했습니다.")
        elif kind == "error":
            self.busy = False
            self.tick.stop()
            self.time_lb.hide()
            self.bar.hide()
            self.end_record()
            QMessageBox.warning(self, APP_NAME, d.get("text", ""))
        elif kind == "done":
            self.busy = False
            self.tick.stop()
            self.time_lb.hide()
            self.panel.hide()
            self.bar.hide()
            self.sync()
            parts = " · ".join(f"{k} {n}건" for k, n in self.tally.items())
            self.log.setText(("중지했습니다. " if d.get("stopped") else "끝났습니다. ") + parts
                             + (f" · 걸린 시간 {secs_text(self.spent)}" if self.spent else ""))
            QApplication.alert(self)
            if self.auto_failed:
                rows = "\n".join(f"· {BY_KEY[x['site']].name}: {x['detail']}" for x in self.auto_failed)
                r = QMessageBox.question(self, "자동으로 받지 못한 공단", rows + "\n\n고치는 데 필요한 화면 정보를 진단 파일로 "
                                         "남겼습니다. 단추와 메뉴 이름만 담고 표 내용과 숫자는 뺐습니다.\n진단 폴더를 열까요?")
                if r == QMessageBox.StandardButton.Yes:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.auto_failed[0]["path"]).parent)))

    def on_item(self, d: dict) -> None:
        j = self.jobs.get(d.get("id"))
        if j is None:
            return
        st = {"status": d["status"], "detail": d.get("detail", ""), "files": d.get("files") or []}
        no = j.values["관리번호"]
        if d["status"] == "진행 중":
            self.running = (j.id, time.monotonic())
        elif self.running and self.running[0] == j.id:
            t = time.monotonic() - self.running[1]
            self.running = None
            self.spent += t
            st["secs"] = round(t, 1)
            if d["status"] != "중지됨":
                self.took.setdefault(j.site, []).append(t)
        if d["status"] != "진행 중":
            self.done_ids.add(j.id)
            self.finished += 1
            self.bar.setValue(self.finished)
            self.tally[d["status"]] = self.tally.get(d["status"], 0) + 1
            self.store.set_status(self.ym, no, j.site, st)
        self.show_time()
        r = self.row_of(no)
        if r >= 0:
            self.loading = True
            it = self.status_item(st)
            self.table.setItem(r, C_SITE + [s.key for s in SITES].index(j.site), it)
            self.loading = False
            self.table.scrollToItem(it)

    def closeEvent(self, e) -> None:
        if self.busy and QMessageBox.question(self, "끝내기", "받는 중입니다. 멈추고 끝낼까요?") \
                != QMessageBox.StandardButton.Yes:
            e.ignore()
            return
        self.engine.shutdown(3)
        super().closeEvent(e)


def check_steps(steps: list[dict], c: dict) -> str:
    """등록한 순서에 꼭 있어야 하는 것. 문제가 없으면 ''."""
    if not recipes.saves_file(steps):
        return "파일을 받는 단계가 없습니다. 엑셀 저장 단추를 누르거나, 화면에서 [지금 화면 PDF로 저장]을 눌러 주세요."
    if not recipes.uses_client(steps):
        return (f"거래처를 고르는 단계를 찾지 못했습니다. 이대로면 모든 거래처에 '{c['name']}' 자료가 저장됩니다.\n"
                f"사업장 목록에서 관리번호({K.fmt_no(c['no'])}) 또는 상호가 적힌 줄을 눌러 골라 주세요.")
    return ""


def run() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    tr = QTranslator(app)                         # 예 · 아니요 같은 기본 단추를 한국어로
    if tr.load("qtbase_ko", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(tr)
    ico = Path(__file__).resolve().parent.parent / "app.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    w = Main()
    w.show()
    if "--selftest" in sys.argv:                 # 묶음 점검: 화면과 브라우저 구성요소가 켜지는지만 보고 끝
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            assert p.chromium
        out = sys.argv[sys.argv.index("--selftest") + 1]
        app.processEvents()
        w.grab().save(out)
        w.engine.shutdown(1)
        return 0
    QTimer.singleShot(1500, w.check_update)
    w.up_timer.start()
    return app.exec()
