"""4대보험 EDI용 작업자: 로그인된 화면에서 바로 시작하고, 막히면 다음 거래처로 넘어가며, 다른 사업장 자료를 걸러 낸다."""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from . import base_engine as B
from . import inspect_file, js, recipes
from .base_engine import Engine, Job, StepError, _drain, _friendly, _frames, _SkipJob, _StopAll
from .auto import AutoMixin
from .sites import BY_KEY, SITES

# 이런 말이 든 확인 창은 자동으로 [취소] (신고 · 전송 같은 일이 저절로 되지 않게)
RISKY = ("신고", "전송", "제출", "삭제", "해지", "신청", "납부", "탈퇴", "로그아웃", "종료")
MAX_FAILS = 3


@dataclass
class NoticeJob(Job):
    site: str = ""
    auto: bool = False                    # 등록한 순서 없이 스스로 찾아 받기
    warn: list[str] = field(default_factory=list)


class NoticeEngine(AutoMixin, Engine):
    def __init__(self, *a, sites=None, **k):
        super().__init__(*a, **k)
        self.sites = {s.key: s for s in (sites or SITES)}
        self.auto_skip = True
        self.known: list[str] = []            # 목록에 있는 모든 관리번호 (남의 자료인지 볼 때)
        self.diag_dir = self.profile_dir.parent / "진단"
        self.names: list[str] = []
        self._site = None
        self._base_pages: list = []
        self._reason = ""
        self._soft = False                    # 고지내역이 없는 것처럼 사이트 문제가 아닌 실패
        self._hashes: dict[str, str] = {}
        self._trace: list[str] = []
        self._diag = self.diag_dir / "진단.txt"
        self._ready: set[str] = set()         # 이번에 로그인을 마친 공단

    # ---------------- 창 고르기: 지금 사이트의 창만 ----------------
    def _host(self, page) -> str:
        try:
            return urlparse(page.url).netloc
        except Exception:  # noqa: BLE001
            return ""

    def _is(self, page, site) -> bool:
        return self._host(page).endswith(site.host)

    def _pages_newest_first(self) -> list:
        pages = super()._pages_newest_first()
        if self._site is None:
            return pages
        others = [s for s in self.sites.values() if s.key != self._site.key]
        return [p for p in pages if not any(self._is(p, s) for s in others)]

    def _site_page(self):
        for p in reversed(self._pages_newest_first()):
            if self._is(p, self._site):
                return p
        return None

    def _close_popups(self) -> None:
        """작업 시작 뒤에 새로 열린 창만 닫는다."""
        for p in self._pages_newest_first():
            if p not in self._base_pages:
                try:
                    p.close()
                except Exception:  # noqa: BLE001
                    pass

    def _watch_page(self, page) -> None:
        page.on("dialog", self._dialog)
        page.on("download", self._on_download)
        page.on("response", self._on_response)

    def _dialog(self, d) -> None:
        try:
            msg = (d.message or "").strip().replace("\n", " ")[:80]
            if d.type in ("confirm", "prompt") and any(w in msg for w in RISKY):
                d.dismiss()
                self._log(f"확인 창에서 [취소]를 눌렀습니다: {msg}")
                return
            d.accept()
            if d.type != "beforeunload":
                self._log(f"알림: {msg}")
                self._last_alert = msg
        except Exception:  # noqa: BLE001
            pass

    def _disconnect(self) -> None:
        if self._ctx is not None:
            for p in B.Engine._pages_newest_first(self):
                for f in _frames(p):
                    try:
                        f.evaluate("() => window.__wdOff && window.__wdOff()")
                    except Exception:  # noqa: BLE001
                        pass
        super()._disconnect()
        self._base_pages = []

    # ---------------- 로그인 ----------------
    def _login_state(self) -> str:
        seen = False
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    r = frame.evaluate(js.LOGIN_STATE_JS)
                except Exception:  # noqa: BLE001
                    continue
                if r.get("out"):
                    return "in"
                seen = seen or bool(r.get("inn"))
        return "out" if seen else "?"

    def _open_site(self):
        p = self._site_page()
        if p is None:
            blanks = [x for x in self._pages_newest_first() if x.url in ("about:blank", "", "edge://newtab/")]
            p = blanks[0] if blanks else self._ctx.new_page()
            try:
                p.goto(self._site.url, wait_until="domcontentloaded", timeout=60000)
            except Exception as e:  # noqa: BLE001
                self._log(f"{self._site.name} 사이트를 여는 중 문제: {_friendly(e)}")
            self._pump(1500)
        try:
            p.bring_to_front()
        except Exception:  # noqa: BLE001
            pass
        return p

    def _signed_in(self) -> bool:
        """지금 사이트를 바로 쓸 수 있는지. 로그인을 마쳤다고 한 곳은 첫 화면의 로그인 단추가 다시 보일 때만 아니라고 본다."""
        if self._login_state() == "in" or self._picker_open():
            return True
        return self._site.key in self._ready and not self._at_login()

    def _login_all(self, keys: list[str]) -> bool:
        """시작할 때 공단 창을 모두 열어 두고 한 번에 로그인하게 한다. False = 중지."""
        self._ready = set()
        self._ensure_browser()
        left = []
        for k in keys:
            self._site = self.sites[k]
            self._open_site()
            if not self._signed_in():
                left.append(k)
        again = False
        while left:
            self._site = self.sites[left[0]]
            self._site_page().bring_to_front() if self._site_page() else None
            _drain(self._answers)
            self._emit("login", site=", ".join(self.sites[k].name for k in left), count=len(left), again=again)
            self._disconnect()
            d = ""
            while d not in ("retry", "next", "stop"):
                if self._stop.is_set():
                    return False
                try:
                    d = self._answers.get(timeout=0.3)
                except B.queue.Empty:
                    continue
            if d == "stop":
                return False
            self._ensure_browser()
            still = []
            for k in left:
                self._site = self.sites[k]
                self._open_site()
                self._pump(1200)
                if d != "next" and self._at_login() and not self._picker_open():
                    still.append(k)
                else:
                    self._ready.add(k)
            left, again = still, True
        self._ready |= set(keys)
        self._emit("login_ok", site="")
        return True

    def _login(self, force: bool = False) -> bool:
        """로그인될 때까지 기다린다. 이미 열린 화면은 새로 고치지 않는다(로그인이 풀릴 수 있음). False = 중지."""
        self._open_site()
        again = False
        while force or not self._signed_in():
            force = False
            _drain(self._answers)
            self._emit("login", site=self._site.name, again=again)
            self._disconnect()                 # 인증서 창이 평소처럼 뜨도록 연결을 끊고 기다림
            d = ""
            while d not in ("retry", "next", "stop"):
                if self._stop.is_set():
                    return False
                try:
                    d = self._answers.get(timeout=0.3)
                except B.queue.Empty:
                    continue
            if d == "stop":
                return False
            self._ensure_browser()
            self._open_site()
            self._pump(1500)
            # 로그인 직후 사업장 고르는 창만 떠 있으면 '로그아웃' 글자가 없을 수 있다.
            # 첫 화면의 로그인 단추가 그대로 있을 때만 다시 묻고, 두 번째부터는 사용자의 말을 따른다.
            if d == "next" or again or not self._at_login() or self._picker_open():
                break
            again = True
        self._emit("login_ok", site=self._site.name)
        return True

    # ---------------- 실행 ----------------
    def _cmd_run(self, jobs: list, folder: Path) -> None:
        self.busy = True
        self._state()
        stopped = False
        self._hashes = {}
        try:
            keys = list(dict.fromkeys(j.site for j in jobs))
            if not self._login_all(keys):
                stopped, keys = True, []
            for key in keys:
                self._site = self.sites[key]
                self._ensure_browser()
                if not self._login():
                    stopped = True
                    break
                self._base_pages = self._pages_newest_first()
                if not self._run_site([j for j in jobs if j.site == key], folder):
                    stopped = True
                    break
        finally:
            self.busy = False
            self._site = None
            self._disconnect()
            self._emit("done", stopped=stopped)
            self._state()

    def _run_site(self, jobs: list, folder: Path) -> bool:
        fails = good = 0
        i = 0
        while i < len(jobs):
            job = jobs[i]
            if self._stop.is_set():
                return False
            job.files, job.warn = [], []
            self._trace = []
            self._reason, self._soft, self._last_alert = "", False, ""
            self._emit("item", id=job.id, status="진행 중", detail="", files=[])
            status, detail = "완료", ""
            try:
                self._run_job(job, folder)
                if not job.files:
                    status, detail = "실패", "저장된 파일이 없습니다"
                elif job.warn:
                    status, detail = "확인 필요", " · ".join(dict.fromkeys(job.warn))
            except _StopAll:
                self._emit("item", id=job.id, status="중지됨", detail="", files=list(job.files))
                return False
            except _SkipJob:
                status, detail = ("내역 없음" if self._soft else "실패"), self._reason or "건너뜀"
            except recipes.MissingValue as e:
                status, detail = "실패", f"거래처에 {e.name}이(가) 없습니다"
                self._soft = True
            except Exception as e:  # noqa: BLE001
                status, detail = "실패", _friendly(e)
            if status == "내역 없음" and job.files:
                status, detail = "확인 필요", "일부만 받음 — " + detail
            if status == "실패" and self._last_alert:
                detail += f" (사이트 알림: {self._last_alert})"
            self._emit("item", id=job.id, status=status, detail=detail, files=list(job.files))
            if self._ctx is None:
                return False
            good += status in ("완료", "확인 필요", "내역 없음")
            if job.auto and status == "실패" and not self._soft and not good:
                self._write_diag(job, detail, first=not fails)
            stuck = job.auto and status == "실패" and not self._soft and not good and (fails or i + 1 == len(jobs))
            self._close_popups()
            if stuck:                              # 자동으로 한 곳도 안 되면 나머지를 헛돌지 않고 다음 공단으로
                self._emit("auto_fail", site=job.site, detail=detail, path=str(self._diag))
                return True
            i += 1
            fails = fails + 1 if status == "실패" and not self._soft else 0
            if fails >= MAX_FAILS and i < len(jobs):
                self._log(f"{MAX_FAILS}곳을 잇달아 받지 못해 멈췄습니다. 로그인이 풀렸거나 화면이 바뀌었는지 봐 주세요.")
                if not self._login(force=True):
                    return False
                self._base_pages = self._pages_newest_first()
                fails = 0
        return True

    def _write_diag(self, job, detail: str, first: bool = True) -> None:
        self._diag = self.diag_dir / f"진단_{self._site.name.replace('·', '')}.txt"
        try:
            self.diag_dir.mkdir(parents=True, exist_ok=True)
            from . import APP_VERSION
            steps = "\n".join(f"  {i}. {t}" for i, t in enumerate(self._trace, 1))
            head = recipes.re.sub(r"[0-9]", "#", f"{self._site.name} / 멈춘 이유: {detail}")
            head += f"\n버전 {APP_VERSION}\n지나온 순서\n" + recipes.re.sub(r"\[[^\]]*\]", lambda m: recipes.re.sub(r"[0-9]", "#", m.group(0)), steps) + "\n"
            head = self.hide(head, self.names)
            old = "" if first or not self._diag.exists() else self._diag.read_text(encoding="utf-8-sig") + "\n\n######## 두 번째 거래처 ########\n"
            self._diag.write_text(old + head + self.outline(self.names), encoding="utf-8-sig")
        except Exception as e:  # noqa: BLE001
            self._log(f"진단 파일을 만들지 못했습니다: {_friendly(e)}")

    def _ask(self, job, index: int, text: str, pause: bool = False) -> str:
        self._reason = text
        if self.auto_skip and not pause:
            return "stop" if self._stop.is_set() else "skip"
        return super()._ask(job, index, text, pause)

    @staticmethod
    def _stem(job, part: str) -> str:
        """사업장명_2026년 12월 국민연금 고지내역"""
        y, m = job.period_label.split("-")
        doc = f"{part}보험 고지내역" if part in ("고용", "산재") else job.doc_label
        return f"{B.files.safe_part(job.client_name) or '거래처'}_{y}년 {m}월 {doc}"

    # ---------------- 단계 ----------------
    def _do(self, step: dict, job, folder: Path) -> None:
        do = step.get("do")
        if do == "auto":
            self._auto(step, job, folder)
            return
        if step.get("download") or do == "save_pdf":
            self._check_screen(job)
        if do == "click" and step.get("needs"):
            el = self._find_row(step, job)
            n = len(self._downloads)
            self._click(el, True)
            if step.get("download"):
                self._save_download(n, job, folder, "")
            self._settle("click")
        elif do == "fill":
            el, _v = self._find(step)
            self._type(el, step.get("value", ""))
            self._settle("fill")
        elif do == "select" and step.get("pick"):
            self._pick_option(step, job)
            self._settle("select")
        else:
            super()._do(step, job, folder)

    def _type(self, el, value: str) -> None:
        """사람이 치듯이 넣는다 (넥사크로 입력칸은 값만 바꾸면 알아채지 못함). 안 들어가면 값으로 넣기."""
        def same() -> bool:
            got = el.input_value(timeout=3000)
            return got == value or bool(recipes.digits(value)) and recipes.digits(got) == recipes.digits(value)
        try:
            el.click(timeout=10000)
            el.press("Control+a")
            el.press("Delete")
            el.press_sequentially(value, delay=15)
            if same():
                return
        except Exception:  # noqa: BLE001
            pass
        try:
            el.fill(value, timeout=10000)
            el.dispatch_event("change")
            ok = same()
        except Exception as e:  # noqa: BLE001
            raise StepError(f"입력칸에 '{value}'을(를) 넣지 못했습니다: {_friendly(e)}") from e
        if not ok:
            raise StepError(f"입력칸에 '{value}'이(가) 제대로 들어가지 않았습니다.")

    def _find_row(self, step: dict, job):
        needs, kind = step["needs"], step.get("kind", "tr")
        deadline = time.monotonic() + self.step_timeout_ms / 1000
        while True:
            for page in self._pages_newest_first():
                for frame in _frames(page):
                    try:
                        rows = frame.evaluate(js.LIST_ROWS_JS, kind)
                    except Exception:  # noqa: BLE001
                        continue
                    for r in rows:
                        if not recipes.row_matches(r["text"], needs, job.values):
                            continue
                        try:
                            if frame.evaluate(js.MARK_IN_ROW_JS, [r["i"], step.get("inside", "")]):
                                el = frame.locator('[data-wd-hit="1"]').first
                                if el.is_visible():
                                    return el
                        except Exception:  # noqa: BLE001
                            continue
            if time.monotonic() > deadline:
                break
            self._dismiss_alerts()
            self._pump(200)
        if "client" not in needs:
            self._soft = True
            extra = "".join(" " + n for n in needs if n.endswith("차"))
            raise StepError(f"{job.period_label}{extra} 고지내역이 목록에 없습니다")
        raise StepError(f"사업장 목록에서 {job.values.get('관리번호')} ({job.values.get('상호')})을(를) 찾지 못했습니다")

    def _pick_option(self, step: dict, job) -> None:
        el, _v = self._find({"sel": step.get("sel", "")})
        v, pick = job.values, step["pick"]
        opts = el.evaluate("(e) => [...e.options].map(o => o.text.trim())")

        def ok(t: str) -> bool:
            if pick == "month":
                return recipes.digits(t).lstrip("0") == v["월"].lstrip("0")
            if pick == "year":
                return recipes.digits(t) == v["연도"]
            if pick == "period":
                return recipes.has_period(t, v)
            return recipes.has_client(t, v)
        for i, t in enumerate(opts):
            if ok(t):
                el.select_option(index=i, timeout=10000)
                return
        self._soft = pick != "client"
        raise StepError("사업장 목록에 이 거래처가 없습니다" if pick == "client"
                        else f"고를 수 있는 기간에 {job.period_label}이(가) 없습니다")

    # ---------------- 맞는 거래처 자료인지 ----------------
    def _verify_client(self, page, job) -> None:
        return                                    # 저장 전 _check_screen, 저장 뒤 _check_file 에서 본다

    def _check_screen(self, job) -> None:
        self._pump(self.settle_ms)
        text = []
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    text.append(frame.evaluate(js.PAGE_TEXT_JS) or "")
                except Exception:  # noqa: BLE001
                    continue
        self._screen_ok = recipes.has_client("\n".join(text), job.values)

    def _save_download(self, n, job, folder, part) -> None:
        super()._save_download(n, job, folder, part)
        self._check_file(job)

    def _save_pdf(self, job, folder, part) -> None:
        super()._save_pdf(job, folder, part)
        self._check_file(job)

    def _check_file(self, job) -> None:
        path = Path(job.files[-1])
        text = inspect_file.text_of(path)
        nums = set(recipes._numbers(text))
        mine = recipes.has_client(text, job.values)
        me = job.values.get("관리번호", "")
        if not mine:
            other = [k for k in self.known if k != me and k in nums]
            if other:
                path.unlink(missing_ok=True)
                job.files.pop()
                raise StepError(f"받은 파일이 다른 사업장({other[0]})의 것이라 지웠습니다")
            if not self._screen_ok:
                job.warn.append("화면과 파일에서 거래처를 확인하지 못했습니다")
        if text and not recipes.has_period(text, job.values) and recipes.any_period(text):
            job.warn.append(f"파일에 {job.period_label} 표시가 없습니다")
        if path.stat().st_size == 0:
            job.warn.append("빈 파일입니다")
        h = hashlib.sha256(path.read_bytes()).hexdigest()
        who = self._hashes.setdefault(h, job.client_name)
        if who != job.client_name:
            job.warn.append(f"'{who}' 파일과 내용이 똑같습니다")

    # ---------------- 순서 등록 ----------------
    def rec_begin(self, site: str, values: dict) -> None:
        self._stop.clear()
        _drain(self._answers)
        self._send("rec_begin", site, dict(values))

    def _cmd_rec_begin(self, site: str, values: dict) -> None:
        self._site = self.sites[site]
        self._ensure_browser()
        if not self._login():
            self._site = None
            self._disconnect()
            self._emit("rec_cancel")
            return
        self._base_pages = self._pages_newest_first()
        self._rec, self._rec_values, self._recording = [], values, True
        for p in self._pages_newest_first():      # 이미 열려 있던 화면에도 기록 스크립트
            for f in _frames(p):
                try:
                    f.evaluate(js.RECORDER_JS)
                except Exception:  # noqa: BLE001
                    pass
        self._emit("rec_ready")
        self._state()

    def _cmd_rec_undo(self) -> None:
        if self._recording and self._rec:
            self._rec.pop()
            self._emit("rec_step", steps=list(self._rec))

    def _cmd_rec_stop(self, keep: bool) -> None:
        self._pump(400)
        super()._cmd_rec_stop(keep)
        self._site = None

    def _on_record(self, source, payload) -> None:
        n = len(self._rec)
        super()._on_record(source, payload)
        if len(self._rec) > n and isinstance(payload, dict) and payload.get("type") == "click" and payload.get("row"):
            self._rec[-1].update(row=payload["row"], kind=payload.get("kind"), inside=payload.get("inside") or "")

    def _cmd_open(self, urls: list) -> None:
        self._site = None
        super()._cmd_open(urls)
