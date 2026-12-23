"""등록 없이 받기: 공단 설명서에 나온 메뉴 이름을 화면에서 스스로 찾아 누른다.

위치가 아니라 글자로 찾으므로 화면 배치가 달라도 되고, 거래처와 고지월은 언제나 표의 글자로 확인한다.
못 찾으면 아무것도 짐작해서 누르지 않고 실패로 남긴다.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import js, recipes
from .base_engine import StepError, _friendly, _frames

# 공지사항 줄: "[EDI] 12월 2차 연금보험료 결정내역 발송 예상시간 안내 2026-12-21" 을 결정내역으로 보지 않게
NOT_NOTICE = re.compile(r"안내|예상\s*시간|공지|발송|이벤트|점검")
BY_NO = ("사업장관리번호", "사업장 관리번호", "관리번호")
BY_NAME = ("사업장명", "사업장명칭", "사업장 명칭", "상호", "업체명", "명칭")
KINDS = ("nexa", "tr", "role", "li")

# 글자(또는 그림 설명)가 같은 것을 찾아 번호를 붙인다. near 가 있으면 그 글자에 가까운 순서로.
FIND_JS = r"""
([texts, near, part, not]) => {
  const N = (s) => (s || '').replace(/\s+/g, '');
  const seen = (e) => { const r = e.getBoundingClientRect(); const c = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && c.visibility !== 'hidden' && c.display !== 'none' && !e.disabled; };
  const label = (e) => {
    if (e.tagName === 'INPUT') return /button|submit|image/.test(e.type) ? [e.value, e.alt, e.title] : [];
    if (/^(SCRIPT|STYLE|SELECT|OPTION|HTML|BODY|HEAD)$/.test(e.tagName)) return [];
    const t = (e.textContent || '').length <= 80 ? e.innerText || e.textContent : '';
    return [t, e.getAttribute('alt'), e.getAttribute('title'), e.getAttribute('aria-label')];
  };
  // 한 번 붙인 번호는 바꾸지 않는다 (다시 찾은 뒤에도 앞에서 찾은 것을 그대로 누를 수 있게)
  window.__wdN = window.__wdN || 0;
  const used = new Set(), no = not ? new RegExp(not) : null;
  const top = (e) => { const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return true;
    const h = document.elementFromPoint(x, y); return !!h && (h === e || e.contains(h) || h.contains(e)); };
  const all = [...document.querySelectorAll('*')];
  const mid = (e) => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
  let marks = [];
  if (near) marks = all.filter(e => label(e).some(t => N(t).includes(N(near)) && N(t).length < N(near).length + 12) && seen(e)).map(mid);
  const out = [];
  texts.forEach((want, rank) => {
    const w = N(want);
    const hit = (e) => label(e).some(t => part ? N(t).includes(w) && N(t).length < w.length + 14 : N(t) === w);
    for (const e of all) {
      if (!hit(e) || !seen(e) || [...e.children].some(c => hit(c) && seen(c)) || used.has(e)) continue;
      if (no && label(e).some(t => no.test(t || ''))) continue;
      const [x, y] = mid(e);
      let d = 0;
      if (near) {
        d = marks.length ? Math.min(...marks.map(m => Math.hypot(m[0] - x, 2.5 * (m[1] - y)))) : 1e6;
        if (d > 600) continue;                       // 그 이름 옆에 있는 것만 (공지사항 · 알림판의 '전체보기' 제외)
      }
      used.add(e);
      if (!e.hasAttribute('data-wd-auto')) e.setAttribute('data-wd-auto', String(++window.__wdN));
      out.push({i: e.getAttribute('data-wd-auto'), rank, d: Math.round(d), top: top(e), x: Math.round(x), y: Math.round(y)});
    }
  });
  return out.sort((a, b) => a.rank - b.rank || b.top - a.top || a.d - b.d);
}
"""

# 글자 넣는 칸들과 그 앞에 적힌 이름
INPUTS_JS = r"""
() => {
  document.querySelectorAll('[data-wd-in]').forEach(e => e.removeAttribute('data-wd-in'));
  const out = [];
  let i = 0;
  for (const e of document.querySelectorAll('input')) {
    const r = e.getBoundingClientRect();
    if (!/^(text|search|tel|number|)$/.test(e.getAttribute('type') || '') || r.width < 20 || r.height < 5 || e.disabled || e.readOnly) continue;
    let lab = [e.title, e.placeholder, e.name, e.getAttribute('aria-label')].join(' ');
    if (e.id) { const l = document.querySelector('label[for="' + CSS.escape(e.id) + '"]'); if (l) lab += ' ' + l.innerText; }
    let best = null, bd = 260;                       // 바로 왼쪽(같은 높이)에 적힌 글자
    for (const t of document.querySelectorAll('label,th,td,span,div,p,b,strong')) {
      if (t.contains(e) || !(t.innerText || '').trim() || t.innerText.length > 25) continue;
      const q = t.getBoundingClientRect();
      if (q.width < 1 || Math.abs((q.top + q.height / 2) - (r.top + r.height / 2)) > 16) continue;
      const d = r.left - q.right;
      if (d > -4 && d < bd) { bd = d; best = t; }
    }
    if (best) lab += ' ' + best.innerText;
    e.setAttribute('data-wd-in', String(i));
    const cond = !!document.querySelector && [...document.querySelectorAll('select')].filter(s => s.offsetWidth > 0 &&
      [...s.options].some(o => /관리번호|사업장명|상호/.test(o.text)))
      .reduce((m, s) => { const q = s.getBoundingClientRect(); return Math.min(m, Math.hypot(q.right - r.left, q.top - r.top)); }, 9999);
    out.push({i, label: lab.replace(/\s+/g, ' ').trim(), value: e.value, near: cond});
    i++;
  }
  return out;
}
"""

# 고치는 데 필요한 화면 뼈대만: 단추 · 메뉴 · 칸 이름. 표 안의 내용은 줄 모양만 남기고 숫자는 모두 #
OUTLINE_JS = r"""
() => {
  const out = [];
  const mask = (s) => (s || '').replace(/\d/g, '#').replace(/\s+/g, ' ').trim().slice(0, 40);
  const tail = (s) => { const p = (s || '').split('.'); return p.length > 4 ? '…' + p.slice(-3).join('.') : s || ''; };
  const hit = (r) => { const h = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return h; };
  const rows = {}, seenKey = new Set();
  const inRow = (e) => { for (let p = e; p && p !== document.body; p = p.parentElement)
    if (/gridrow_/.test(p.id || '') || (p.tagName === 'TR' && p.querySelectorAll('td').length > 2) || p.getAttribute('role') === 'row') return p; return null; };
  for (const e of document.querySelectorAll('a,button,input,select,img,th,label,canvas,object,iframe,[onclick],[role],[id*=btn],[id*=menu],[id*=Menu],[id*=grd],[id*=grid]')) {
    const r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const row = inRow(e);
    if (row) { const k = row.tagName + ':' + row.children.length; rows[k] = (rows[k] || 0) + 1; continue; }
    const t = e.tagName === 'INPUT' && !/button|submit|image/.test(e.type) ? '(입력칸)' : e.tagName === 'SELECT' ? '(고르는 칸)'
            : (e.children.length < 3 ? mask(e.innerText || e.value || e.alt || e.title) : '');
    const js = (e.getAttribute('href') || e.getAttribute('onclick') || '').replace(/\d{5,}/g, '#').slice(0, 70);
    if (!t && !js && !/^(INPUT|SELECT|IMG|IFRAME|CANVAS|OBJECT)$/.test(e.tagName)) continue;
    const h = hit(r), on = h && (h === e || e.contains(h) || h.contains(e)) ? '' : ' 가려짐';
    const key = t + Math.round(r.left / 12) + ',' + Math.round(r.top / 12);
    if (t && t !== '(입력칸)' && seenKey.has(key)) continue;
    seenKey.add(key);
    out.push(e.tagName.toLowerCase() + ' id=' + tail(e.id).slice(-60) + ' name=' + mask(e.getAttribute('name')) + ' [' + t + ']'
             + ' @' + Math.round(r.left) + ',' + Math.round(r.top) + on + (js ? ' → ' + js : ''));
    if (out.length > 900) break;
  }
  return out.concat(Object.entries(rows).map(([k, n]) => '표 줄 ' + k + ' x' + n)).join('\n');
}
"""

S = lambda do, **k: {"do": "auto", "act": do, **k}  # noqa: E731
AUTO = {
    "nps": [
        S("open_picker", texts=["사업장전환", "사업장 전환", "사업장 선택", "업무사업장 선택"]),
        S("client"),
        S("top_menu", texts=["국민연금보험료 결정내역", "연금보험료 결정내역", "보험료 결정내역", "결정내역"], word="결정내역",
          until=["처리기간", "처리결과 통지일", "처리결과통지일"], doc=r"[1-9]차|결정"),
        S("period"),
        S("notice", doc=r"차|결정", want=["통합저장", "엑셀저장"]),
        S("save", texts=["통합저장", "엑셀저장"]),
    ],
    "nhis": [
        S("home", texts=["위임사업장 선택(업무대행)", "위임사업장 선택", "수임사업장 선택"], home=["홈"]),
        S("open_picker", texts=["위임사업장 선택(업무대행)", "위임사업장 선택", "수임사업장 선택"]),
        S("client"),
        S("inbox", until=["문서내용보기", "서식명", "조회기간"], home=["홈"]),
        S("period"),
        S("notice", doc=r"고지|산출", skip=r"변동|정산|납부|유예|신청|연금|고용|산재",
          want=["파일변환", "파일저장", "엑셀저장", "출력", "인쇄"]),
        S("save", texts=["파일변환", "엑셀저장", "엑셀", "저장"], then=["xlsx"], pdf=True),
    ],
    "comwel": [
        S("menu", texts=["부과고지 보험료 조회", "부과고지보험료조회", "부과고지 보험료 조회(20209)"],
          via=["정보조회", "보험료정보조회", "보험료정보 조회"], until=["당월보험료 부과내역조회"], part=True),
        S("form"),
        S("tab", texts=["고용보험", "고용"]),
        S("report", texts=["당월보험료 부과내역조회(간편조회)", "당월보험료 부과내역조회"]),
        S("save", texts=["파일변환", "엑셀저장", "엑셀", "저장"], then=["xlsx"], pdf=True, name="고용"),
        S("tab", texts=["산재보험", "산재"]),
        S("report", texts=["당월보험료 부과내역조회(간편조회)", "당월보험료 부과내역조회"]),
        S("save", texts=["파일변환", "엑셀저장", "엑셀", "저장"], then=["xlsx"], pdf=True, name="산재"),
    ],
}
NAMES = {"home": "첫 화면으로", "top_menu": "결정내역 화면 열기", "inbox": "받은문서 열기", "open_picker": "거래처 고르는 창 열기", "client": "거래처 고르기", "menu": "고지내역 화면 열기",
         "period": "고지월 맞추기", "notice": "이 고지월 내역 열기", "save": "파일 저장", "form": "관리번호 · 고지월 넣고 조회",
         "tab": "고용 · 산재 나누기", "report": "부과내역 열기"}


class AutoMixin:
    """NoticeEngine 에 붙여 쓴다."""

    def _auto(self, step: dict, job, folder: Path) -> None:
        getattr(self, "_a_" + step["act"])(step, job, folder)

    # ---------------- 찾기 ----------------
    def _look(self, texts, near="", part=False, skip="", spots=False) -> list:
        """보이는 것들 [(요소, 창)] — 앞에 적은 이름 먼저, 최근 창 먼저, 가려지지 않은 것 먼저.
        spots=True 면 [(요소, 창, 눌리는 자리인지, x, y)]"""
        found = []
        for pi, page in enumerate(self._pages_newest_first()):
            for frame in _frames(page):
                try:
                    hits = frame.evaluate(FIND_JS, [list(texts), near, part, skip])
                except Exception:  # noqa: BLE001
                    continue
                found += [((h["rank"], pi, not h["top"], h["d"]), frame.locator(f'[data-wd-auto="{h["i"]}"]').first, page,
                           h["top"], h["x"], h["y"]) for h in hits]
        found.sort(key=lambda t: t[0])
        return [t[1:] for t in found] if spots else [t[1:3] for t in found]

    def _wait_look(self, texts, secs, **k) -> list:
        end = time.monotonic() + secs
        while True:
            f = self._look(texts, **k)
            if f or time.monotonic() > end:
                return f
            self._dismiss_alerts()
            self._pump(300)

    def _secs(self, n: float) -> float:
        return min(n, self.step_timeout_ms / 1000)

    def _note(self, text: str) -> None:
        """진단 파일에 남길 발자취."""
        self._trace.append(text)

    def _press(self, el, dbl: bool = False) -> None:
        try:
            b = el.bounding_box(timeout=1500) or {}
            t = el.evaluate("(e) => (e.innerText || e.value || e.alt || e.title || '').trim().slice(0, 30)")
            self._note(f"{'두 번 ' if dbl else ''}누름 [{t}] @{round(b.get('x', 0))},{round(b.get('y', 0))}")
        except Exception:  # noqa: BLE001
            self._note("누름 [?]")
        try:
            el.dblclick(timeout=5000) if dbl else el.click(timeout=5000)
        except Exception:  # noqa: BLE001
            try:
                el.dblclick(timeout=5000, force=True) if dbl else el.click(timeout=5000, force=True)
            except Exception as e:  # noqa: BLE001
                raise StepError(f"단추를 누르지 못했습니다: {_friendly(e)}") from e
        self._pump(max(self.settle_ms, 400))

    def _rows(self, ok) -> list:
        """글자가 맞는 줄 [(프레임, 종류, 번호, 글자)]"""
        out = []
        for page in self._pages_newest_first():
            for frame in _frames(page):
                for kind in KINDS:
                    try:
                        rows = frame.evaluate(js.LIST_ROWS_JS, kind)
                    except Exception:  # noqa: BLE001
                        continue
                    good = [(frame, kind, r["i"], r["text"]) for r in rows if ok(r["text"])]
                    if good:
                        out += good
                        break
            if out:
                break
        return out

    def _row_el(self, row, values):
        """줄에서 누를 곳: [선택] 단추 · 링크가 있으면 그것, 없으면 줄의 첫 글자 칸."""
        frame, kind, i, text = row
        frame.evaluate(js.LIST_ROWS_JS, kind)               # 번호 표시를 이 종류로 다시
        ok = frame.evaluate(r"""(i) => {
          document.querySelectorAll('[data-wd-hit]').forEach(e => e.removeAttribute('data-wd-hit'));
          const row = document.querySelector('[data-wd-row="' + i + '"]');
          if (!row) return false;
          const vis = (e) => e.offsetWidth > 0 && e.offsetHeight > 0;
          const b = [...row.querySelectorAll('a,button,input[type=button],input[type=radio],[onclick]')].filter(vis);
          const pickB = b.find(e => /선택|보기/.test((e.innerText || '') + (e.value || '') + (e.title || ''))) || b.find(e => e.tagName === 'A');
          const cell = [...row.querySelectorAll('td,[id*="cell_"],[role=gridcell],span,div')].find(e => vis(e) && (e.innerText || '').trim().length > 1);
          (pickB || cell || row).setAttribute('data-wd-hit', '1');
          return true;
        }""", i)
        if not ok:
            raise StepError("목록이 바뀌어 줄을 누르지 못했습니다")
        return frame.locator('[data-wd-hit="1"]').first

    def _inputs(self) -> list:
        out = []
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    out += [(frame.locator(f'[data-wd-in="{r["i"]}"]').first, r["label"], r["value"], r["near"])
                            for r in frame.evaluate(INPUTS_JS)]
                except Exception:  # noqa: BLE001
                    continue
        return out

    def _outside_text(self) -> str:
        """표와 입력칸을 뺀 화면 글자 (지금 고른 사업장 이름이 보이는 머리글)."""
        out = []
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    out.append(frame.evaluate(r"""() => {
                      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), o = [];
                      while (w.nextNode()) { const p = w.currentNode.parentElement;
                        if (p && p.offsetWidth && !p.closest('[id*=gridrow_],[role=row],option,script,style') &&
                            !(p.closest('tr') && p.closest('table').rows.length > 3)) o.push(w.currentNode.data); }
                      for (const e of document.querySelectorAll('input'))
                        if (e.offsetWidth && !/password|button|submit|image|checkbox|radio/.test(e.type) &&
                            !e.closest('[id*=gridrow_]')) o.push(e.value);     // 국민연금은 머리글의 사업장명이 입력칸
                      return o.join('\n'); }"""))
                except Exception:  # noqa: BLE001
                    continue
        return "\n".join(out)

    # ---------------- 거래처 ----------------
    def _is_client_row(self, job):
        return lambda t: recipes.row_matches(t, ["client"], job.values)

    def _a_open_picker(self, step, job, folder) -> None:
        live = [x for x in self._look(step["texts"][:2], spots=True) if x[2]]
        if not live and self._until(self._picker_open, 2):
            return                                          # 로그인하자마자 고르는 창이 떠 있는 경우
        f = self._wait_look(step["texts"], self._secs(12)) or self._look(step["texts"], part=True)
        if not f:
            raise StepError(f"'{step['texts'][0]}' 단추를 찾지 못했습니다")
        self._press(f[0][0])
        self._until(self._picker_open, 8)

    def _at_login(self) -> bool:
        """로그인 전 첫 화면: 눌러야 할 [로그인] 단추가 보이고 [로그아웃]은 없음."""
        if self._login_state() == "in":
            return False
        return bool(self._look(["로그인", "공동인증서 로그인", "브라우저인증서 로그인", "인증서 로그인"]))

    def _picker_open(self) -> bool:
        """거래처(사업장)를 고르는 창이 떠 있는지: 사업장 찾는 칸이나 제목 + [조회] · [선택] 같은 단추."""
        if self._at_login():
            return False
        if not self._look(["조회", "검색", "선택", "확인"]):
            return False
        if self._look(["업무사업장 선택", "업무사업장선택", "사업장 선택", "위탁사업장 선택", "위탁사업장 목록", "수임사업장 선택",
                       "수임사업장 목록", "위임사업장 목록", "업무대행 사업장", "사업장 전환 선택"]) \
                and any("서식" not in x[1] for x in self._inputs()):
            return True
        return any("서식" not in x[1] and (x[3] < 400 or re.search(r"관리번호|사업장\s*명|상호", x[1])) for x in self._inputs()) \
            and not self._look(["처리기간", "조회기간", "보험년도"], part=True)

    def _a_client(self, step, job, folder) -> None:
        mine = self._is_client_row(job)
        rows = self._until(lambda: self._rows(mine), 1.5)
        if not rows:                                       # 번호로 찾고, 안 되면 상호로
            v = job.values
            short = re.sub(r"\(주\)|㈜|주식회사|\(유\)|유한회사", "", v["상호"]).strip()
            for how, text in (("no", v["관리번호"]), ("no", v["사업자번호"]), ("name", v["상호"]), ("name", short)):
                if text and self._search(how, text):
                    rows = self._until(lambda: self._rows(mine), 5) or self._scroll_to(mine)
                    if rows:
                        break
        if not rows:
            rows = self._scroll_to(mine)
        if not rows:
            raise StepError(f"사업장 목록에서 {job.values['관리번호']} ({job.values['상호']})을(를) 찾지 못했습니다")
        for way in ("click", "dbl", "button"):
            rows = self._rows(mine)
            if not rows:
                break
            if way == "button":
                f = self._look(["선택", "확인", "적용"])
                if not f:
                    break
                self._press(f[0][0])
            else:
                self._press(self._row_el(rows[0], job.values), dbl=way == "dbl")
            if self._until(lambda: not self._rows(mine), 3):
                break
        if not self._until(lambda: recipes.has_client(self._outside_text(), job.values), 6):
            job.warn.append("고른 거래처가 화면에 보이는지 확인하지 못했습니다")

    def _until(self, fn, secs):
        end = time.monotonic() + self._secs(secs)
        while True:
            r = fn()
            if r or time.monotonic() > end:
                return r
            self._pump(300)

    def _condition(self, how: str) -> str:
        """찾는 조건(사업장명 · 관리번호 …)을 바꾼다. 'ok' 바꿈 · 'none' 고르는 칸이 없음 · 'no' 그 조건으로 못 바꿈"""
        words = BY_NO if how == "no" else BY_NAME
        both = BY_NO + BY_NAME
        norm = lambda t: re.sub(r"\s+", "", t or "")  # noqa: E731
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    for sel in frame.locator("select:visible").all():
                        opts = [norm(o) for o in sel.evaluate("(e) => [...e.options].map(o => o.text)")]
                        if not any(any(norm(w) in o for w in both) for o in opts):
                            continue
                        k = next((i for i, o in enumerate(opts) if any(norm(w) in o for w in words)), None)
                        if k is None:
                            return "no"
                        sel.select_option(index=k, timeout=5000)
                        self._pump(400)
                        return "ok"
                except Exception:  # noqa: BLE001
                    continue
        # 넥사크로 고르는 칸(combo): 지금 값이 다른 조건이면 눌러 펼친 뒤 고른다
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    cur = frame.evaluate(r"""() => {
                      document.querySelectorAll('[data-wd-cbo]').forEach(e => e.removeAttribute('data-wd-cbo'));
                      for (const e of document.querySelectorAll('[id*="cbo" i],[id*="combo" i]')) {
                        const r = e.getBoundingClientRect();
                        const i = e.matches('input') ? e : e.querySelector('input');
                        const t = ((i && i.value) || e.innerText || '').replace(/\s+/g, '');
                        if (r.width < 20 || r.height < 8 || r.height > 60 || !/^(사업장)?(관리번호|명|명칭)$|^상호$|^전체$/.test(t)) continue;
                        const b = e.querySelector('[id*="dropbutton"]') || e;
                        b.setAttribute('data-wd-cbo', '1');
                        return t;
                      } return ''; }""")
                except Exception:  # noqa: BLE001
                    continue
                if not cur:
                    continue
                if any(norm(w) == cur for w in words):
                    return "ok"
                self._press(frame.locator('[data-wd-cbo="1"]').first)
                f = self._wait_look(words, self._secs(2))
                if not f:
                    return "no"
                self._press(f[0][0])
                return "ok"
        f = self._look(words)                                # 동그라미(라디오)로 고르는 경우
        for el, _p in f:
            try:
                if el.evaluate("""(e) => { const l = e.closest('label') || e; const p = l.previousElementSibling;
                    const r = (l.htmlFor && document.getElementById(l.htmlFor)) || l.querySelector('input[type=radio]')
                              || (p && p.matches('input[type=radio]') ? p : null);
                    if (!r || r.type !== 'radio') return false; r.click(); return true; }"""):
                    return "ok"
            except Exception:  # noqa: BLE001
                continue
        return "none"

    def _search(self, how: str, text: str) -> bool:
        """찾는 조건을 맞추고 글자를 넣어 조회. 넣을 칸이 없거나 조건이 안 맞으면 False."""
        cond = self._condition(how)
        if cond == "no":
            return False
        is_date = lambda x: re.match(r"\d{4}\D?\d\d\D?\d\d$", (x[2] or "").strip())  # noqa: E731
        ins = [x for x in self._inputs() if "서식" not in x[1] and not is_date(x)
               and re.sub(r"\s", "", x[2] or "") not in ("관리번호", "사업장관리번호", "사업장명", "사업장명칭", "상호", "전체")]
        if not ins:
            return False
        hit = min(ins, key=lambda x: x[3]) if min(x[3] for x in ins) < 400 else None
        if hit is None:
            words = BY_NO if how == "no" else BY_NAME
            other = BY_NAME if how == "no" else BY_NO
            hit = next((x for x in ins if any(w in x[1] for w in words)), None)
            if hit is None:
                rest = [x for x in ins if not any(w in x[1] for w in other)] if cond == "none" else ins
                hit = next((x for w in ("검색", "사업장", "") for x in rest if w in x[1]), None)
        if hit is None:
            return False
        for x in ins:                                      # 앞에서 넣은 다른 칸의 글자는 비움
            if x is not hit and x[2] and any(w in x[1] for w in BY_NO + BY_NAME):
                self._type_soft(x[0], "")
        if not self._type_soft(hit[0], text):
            return False
        box = self._box(hit[0])
        near = []
        for el, _p in self._look(["조회", "검색", "찾기"]):
            b = self._box(el)
            if b and box:
                near.append((abs(b[0] - box[0]) + 2 * abs(b[1] - box[1]), len(near), el))
        if near:
            self._press(min(near)[2])
        else:
            try:
                hit[0].press("Enter", timeout=3000)
            except Exception:  # noqa: BLE001
                pass
        self._pump(600)
        return True

    def _type_soft(self, el, text: str) -> bool:
        try:
            self._type(el, text)
            return True
        except StepError:
            return False

    @staticmethod
    def _box(el):
        try:
            b = el.bounding_box(timeout=1500)
            return (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2) if b else None
        except Exception:  # noqa: BLE001
            return None

    def _scroll_to(self, ok) -> list:
        """화면에 보이는 줄만 그리는 표(넥사크로): 표 위에서 굴려 가며 찾는다."""
        last = None
        for _i in range(60):
            if self._stop.is_set():
                break
            rows = self._rows(ok)
            if rows:
                return rows
            shown = self._rows(lambda t: any(len(n) in (10, 11) for n in recipes._numbers(t)))
            now = [r[3] for r in shown]
            if not shown or now == last:
                break
            last = now
            frame, kind, i, _t = shown[-1]
            try:
                frame.evaluate(js.LIST_ROWS_JS, kind)
                frame.locator(f'[data-wd-row="{i}"]').first.hover(timeout=2000, force=True)
                frame.page.mouse.wheel(0, 240)
            except Exception:  # noqa: BLE001
                break
            self._pump(350)
        return []

    # ---------------- 고지내역 화면 ----------------
    def _a_home(self, step, job, folder) -> None:
        """거래처 고르는 단추가 있는 첫 화면에서 시작한다 (앞 거래처 때 다른 화면으로 갔을 수 있음)."""
        if self._picker_open() or self._look(step["texts"]) or self._look(step["texts"], part=True):
            return
        self._go_home(step["home"])
        self._wait_look(step["texts"], self._secs(10), part=True)

    def _go_home(self, names) -> None:
        f = self._look(names)
        if f:
            self._press(f[0][0])
            self._pump(1500)

    def _a_top_menu(self, step, job, folder) -> None:
        """마우스를 올리면 펼쳐지는 상단 메뉴: 위 메뉴에 올려 펼친 뒤 아래 메뉴를 누른다. 안 되면 메뉴검색."""
        skip = r"안내|공지|발송|신청|예상"

        def there() -> bool:
            if self._look(step["until"], part=True):
                return True
            return bool(self._rows(lambda t: recipes.any_period(t) and re.search(step["doc"], t) and not NOT_NOTICE.search(t)))

        def find():
            f = [x for x in self._look(step["texts"], skip=skip, spots=True)]
            return f or [x for x in self._look([step["word"]], part=True, skip=skip, spots=True)]
        for how in ("menu", "search"):
            if how == "search" and not self._menu_search(step["word"]):
                break
            pressed: set = set()
            end = time.monotonic() + self._secs(25)
            while time.monotonic() < end:
                todo = [x for x in find() if (round(x[3] / 12), round(x[4] / 12)) not in pressed]
                if not todo:
                    if pressed or time.monotonic() > end - self._secs(25) + self._secs(8):
                        break
                    self._pump(400)
                    continue
                # 펼쳐진 아래쪽 항목이 눌리는 상태면 그것부터, 아니면 맨 위 메뉴부터
                live = [x for x in todo if x[2]] or todo
                el, _p, _top, x, y = max(live, key=lambda t: t[4]) if pressed else min(live, key=lambda t: t[4])
                pressed.add((round(x / 12), round(y / 12)))
                try:
                    el.hover(timeout=2500, force=True)       # 올려서 펼치기
                except Exception:  # noqa: BLE001
                    pass
                self._pump(700)
                below = [t for t in find() if t[2] and t[4] > y + 12 and (round(t[3] / 12), round(t[4] / 12)) not in pressed]
                if below:
                    el, _p, _top, x, y = min(below, key=lambda t: abs(t[3] - x) + abs(t[4] - y))
                    pressed.add((round(x / 12), round(y / 12)))
                self._press(el)
                if self._until(there, 6):
                    self._pump(500)
                    return
        raise StepError("상단 메뉴에서 '국민연금보험료 결정내역'을 열지 못했습니다")

    def _menu_search(self, word: str) -> bool:
        """화면 위의 '메뉴검색' 칸으로 메뉴 찾기."""
        mark = self._look(["메뉴검색", "메뉴 검색"])
        if not mark:
            return False
        m = self._box(mark[0][0])
        best = None
        for x in self._inputs():
            b = self._box(x[0])
            if b and m and abs(b[1] - m[1]) < 25 and 0 < b[0] - m[0] < 350 and (best is None or b[0] < best[0]):
                best = (b[0], x[0])
        if best is None or not self._type_soft(best[1], word):
            return False
        self._note(f"메뉴검색 [{word}]")
        try:
            best[1].press("Enter", timeout=3000)
        except Exception:  # noqa: BLE001
            pass
        self._pump(1500)
        return True

    def _a_inbox(self, step, job, folder) -> None:
        """건강보험 첫 화면의 받은문서 → 전체보기. 그림 단추 이름이 다를 수 있어 가까운 것부터 차례로 해 본다."""
        base = set(id(p) for p in self._pages_newest_first())

        def there() -> bool:
            return bool(self._look(step["until"], part=True))
        ways = [
            dict(texts=["받은문서 전체보기", "받은문서전체보기", "받은문서 더보기", "받은문서 목록"], part=False),
            dict(texts=["전체보기", "더보기", "more"], near="받은문서"),
            dict(texts=["받은문서", "받은 문서", "받은문서함"], part=False),
            dict(texts=["보험료 고지내역서", "보험료고지내역서"], part=False),
        ]
        for w in ways:
            f = self._wait_look(w["texts"], self._secs(6 if w is ways[0] else 1.5),
                                **{k: v for k, v in w.items() if k != "texts"})
            for el, _p in f[:2]:
                self._press(el)
                if self._until(there, 7):
                    return
                for p in self._pages_newest_first():          # 다른 창이 열렸으면 닫고 다음 방법
                    if id(p) not in base:
                        try:
                            p.close()
                        except Exception:  # noqa: BLE001
                            pass
                if not self._look(["보험료 고지내역서", "위임사업장 선택(업무대행)", "위임사업장 선택"]):
                    self._go_home(step["home"])
        raise StepError("첫 화면에서 '받은문서' 전체보기를 열지 못했습니다")

    def _a_menu(self, step, job, folder) -> None:
        part = step.get("part", False)

        def there() -> bool:
            return bool(self._look(step["until"], part=True)) or bool(step.get("doc") and self._rows(
                lambda t: recipes.any_period(t) and re.search(step["doc"], t) and not NOT_NOTICE.search(t)))
        if there():                                        # 지난 거래처 때 열린 화면은 새 거래처로 다시 연다
            before = True
        else:
            before = False
        for via in [None, *step.get("via", [])]:
            if via and (v := self._look([via])):
                self._press(v[0][0])
            f = self._wait_look(step["texts"], self._secs(8 if via is None and not step.get("via") else 2),
                                near=step.get("near", ""), part=part)
            for el, _p in f[:3]:
                self._press(el)
                if self._until(there, 6):
                    return
        if before and there():
            return
        raise StepError(f"'{step['texts'][0]}' 메뉴를 찾지 못했습니다")

    def _a_period(self, step, job, folder) -> None:
        """[조회]를 눌러 이 거래처의 목록으로 새로 고치고(앞 거래처 목록이 남아 있을 수 있음),
        처음 보이는 기간(보통 최근 3개월)에 이 고지월이 없으면 기간을 바꿔 다시 조회."""
        f = self._look(["조회", "검색"])
        if f:
            self._press(f[0][0])
            self._pump(700)
        if self._until(lambda: self._rows(lambda t: recipes.has_period(t, job.values) and not NOT_NOTICE.search(t)), 3):
            return
        dates = [x for x in self._inputs() if re.fullmatch(r"\d{4}\D?\d\d\D?\d\d", (x[2] or "").strip())]
        if len(dates) >= 2:
            for (el, _l, old, _n), key in ((dates[0], "월초"), (dates[1], "월말")):
                sep = re.sub(r"\d", "", old)[:1]
                self._type(el, job.values.get(key + sep) or job.values[key])
        f = self._look(["조회", "검색"])
        if f:
            self._press(f[0][0])

    def _a_notice(self, step, job, folder) -> None:
        def ok(t):
            return (recipes.has_period(t, job.values) and re.search(step["doc"], t) and not NOT_NOTICE.search(t)
                    and not (step.get("skip") and re.search(step["skip"], t)))
        rows = self._until(lambda: self._rows(ok), 8)
        if not rows:
            self._soft = True
            raise StepError(f"{job.period_label} 고지내역이 목록에 없습니다")
        # 2차가 있으면 2차(확정), 없으면 1차
        rows.sort(key=lambda r: -max([int(x) for x in re.findall(r"(?<!\d)([1-9])차", r[3])] or [0]))
        text = rows[0][3]
        before = len(self._pages_newest_first())

        def opened():
            return len(self._pages_newest_first()) > before or self._look(step["want"])
        for dbl in (False, True):
            again = [r for r in self._rows(ok) if r[3] == text]
            if not again:
                break
            self._press(self._row_el(again[0], job.values), dbl)
            if self._until(opened, 4):
                return
        f = self._look(["문서내용보기"])
        if f:
            self._press(f[0][0])
            if self._until(opened, 6):
                return
        raise StepError("고지내역을 열지 못했습니다")

    # ---------------- 고용 · 산재 ----------------
    def _a_form(self, step, job, folder) -> None:
        hit = next((x for x in self._inputs() if "관리번호" in x[1]), None)
        if hit is None:
            raise StepError("관리번호 넣는 칸을 찾지 못했습니다")
        self._type(hit[0], job.values["관리번호"])
        v = job.values
        for page in self._pages_newest_first():
            for frame in _frames(page):
                try:
                    for sel in frame.locator("select:visible").all():
                        opts = [o.strip() for o in sel.evaluate("(e) => [...e.options].map(o => o.text)")]
                        nums = [recipes.digits(o) for o in opts]
                        if v["연도"] in nums:
                            sel.select_option(index=nums.index(v["연도"]))
                        elif len(nums) >= 12 and {"1", "12"} <= {n.lstrip("0") for n in nums}:
                            sel.select_option(index=[n.lstrip("0") for n in nums].index(v["월"].lstrip("0")))
                except Exception:  # noqa: BLE001
                    continue
        f = self._look(["조회", "검색"])
        if not f:
            raise StepError("[조회] 단추를 찾지 못했습니다")
        self._press(f[0][0])
        self._pump(1200)

    def _a_tab(self, step, job, folder) -> None:
        self._close_popups()
        f = self._wait_look(step["texts"], self._secs(5))
        if not f:
            raise StepError(f"'{step['texts'][0]}' 탭을 찾지 못했습니다")
        self._press(f[0][0])

    def _a_report(self, step, job, folder) -> None:
        f = self._wait_look(step["texts"], self._secs(6)) or self._look(step["texts"], part=True)
        if not f:
            raise StepError(f"'{step['texts'][0]}' 단추를 찾지 못했습니다")
        self._press(f[0][0])
        self._pump(1200)

    # ---------------- 저장 ----------------
    def _got(self, n: int, secs: float) -> bool:
        return bool(self._until(lambda: len(self._downloads) > n, secs))

    def _a_save(self, step, job, folder) -> None:
        self._check_screen(job)
        part = step.get("name", "")
        self._wait_look(step["texts"], self._secs(10), part=True)
        for t in step["texts"]:
            f = self._look([t]) or self._look([t], part=True)
            if not f:
                continue
            n = len(self._downloads)
            self._press(f[0][0])
            if step.get("then"):
                if not self._got(n, 1.5):
                    g = self._wait_look(step["then"], self._secs(3), part=True)
                    if g:
                        self._press(g[0][0])
            if self._got(n, 12):
                self._save_download(n, job, folder, part)
                return
            ok = self._look(["확인", "저장", "다운로드"])   # 저장 전에 한 번 더 묻는 창
            if ok and self._look(["취소", "닫기"]):
                self._press(ok[0][0])
                if self._got(n, 10):
                    self._save_download(n, job, folder, part)
                    return
        if step.get("pdf"):
            self._save_pdf(job, folder, part)
            return
        raise StepError("파일 저장 단추를 눌렀지만 파일을 받지 못했습니다" if self._look(step["texts"])
                        else f"'{step['texts'][0]}' 단추를 찾지 못했습니다")

    # ---------------- 진단 ----------------
    def outline(self, names: list[str]) -> str:
        """화면 뼈대. 표 내용 · 숫자는 빼고, 목록에 있는 상호도 지운다."""
        out = []
        for page in self._pages_newest_first():
            out.append(f"===== 창: {re.sub(chr(92) + 'd', '#', self._host(page))} =====")
            for frame in _frames(page):
                try:
                    out.append("--- 틀 ---\n" + frame.evaluate(OUTLINE_JS))
                except Exception:  # noqa: BLE001
                    continue
        return self.hide("\n".join(out), names)

    @staticmethod
    def hide(text: str, names: list[str]) -> str:
        """로그인 세션 값과 목록에 있는 상호를 지운다."""
        text = re.sub(r"(?i)(\w*session\w*|\w*token\w*)\s*[=:]\s*[^&'\"?\s)]+", r"\1=(지움)", text)
        for n in sorted(filter(None, names), key=len, reverse=True):
            text = text.replace(n, "○○")
            p = re.sub(r"\(주\)|㈜|주식회사", "", n).strip()
            if len(p) >= 2:
                text = text.replace(p, "○○")
        return text
