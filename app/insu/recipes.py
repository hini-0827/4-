"""받는 순서(단계)의 저장, 거래처 · 고지월에 따라 바뀌는 값 다루기.

한 거래처로 한 번 받아 본 순서를 저장해 두고, 거래처마다 달라지는 값은 {관리번호} 같은 변수로 바꿔 반복한다.
표에서 고른 줄은 '몇 번째 줄'이 아니라 '이 거래처가 적힌 줄 · 이 고지월이 적힌 줄'로 기억한다.
"""
from __future__ import annotations

import calendar
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

LOGIN_MARKERS = ("login", "xwup", "dscert", "anysign", "magicline")
SECRET_TEXT = "비밀번호 입력칸 — 직접 입력한 뒤 [계속]을 눌러 주세요."
LOGIN_TEXTS = {"로그인", "로그아웃", "공동인증서", "공동인증서 로그인", "브라우저인증서 로그인"}

CLIENT_VARS = ["관리번호", "관리번호-", "사업자번호", "사업자번호-", "상호"]
PERIOD_VARS = ["월초-", "월말-", "월초.", "월말.", "월초", "월말", "연월-", "연월.", "연월/", "연월한글", "연월", "연도", "월"]
ALL_VARS = set(CLIENT_VARS) | set(PERIOD_VARS)
_VAR = re.compile(r"\{([^{}]+)\}")


class MissingValue(Exception):
    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


def digits(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def plain_name(s: str) -> str:
    """'(주)가나' · '주식회사 가나' · '가나' 를 같은 이름으로."""
    s = re.sub(r"\(주\)|㈜|주식회사|\(유\)|유한회사|\(합\)|합자회사", "", str(s or ""))
    return re.sub(r"[\s()\[\]·.,_-]", "", s).lower()


def values_for(name: str, mgmt_no: str, year: int, month: int) -> dict[str, str]:
    n = digits(mgmt_no)
    last = calendar.monthrange(year, month)[1]
    v = {"상호": name.strip(), "관리번호": n, "사업자번호": n[:10]}
    if len(n) >= 10:
        v["사업자번호-"] = f"{n[:3]}-{n[3:5]}-{n[5:10]}"
    if len(n) == 11:
        v["관리번호-"] = v["사업자번호-"] + "-" + n[10]
    y, m = str(year), f"{month:02d}"
    v.update({"연도": y, "월": m, "연월": y + m, "연월-": f"{y}-{m}", "연월.": f"{y}.{m}", "연월/": f"{y}/{m}",
              "연월한글": f"{y}년 {m}월"})
    for sep in ("", "-", "."):
        v["월초" + sep] = sep.join((y, m, "01"))
        v["월말" + sep] = sep.join((y, m, str(last)))
    return v


# ---------------- 글자에서 거래처 · 고지월 알아보기 ----------------
def _numbers(text: str) -> list[str]:
    """글자 속 번호들 (하이픈은 붙여서 한 번호로)."""
    return [digits(x) for x in re.findall(r"\d[\d-]*", text or "")]


def has_client(text: str, values: dict[str, str], name_ok: bool = True) -> bool:
    n, b = values.get("관리번호", ""), values.get("사업자번호", "")
    nums = _numbers(text)
    if len(n) >= 10 and n in nums:
        return True
    if len(n) == 11 and any(x.startswith(b) and len(x) == 11 for x in nums):
        return False                      # 같은 사업자의 다른 사업장(끝자리만 다름)
    if len(b) == 10 and b in nums:
        return True
    if not name_ok:
        return False
    name = plain_name(values.get("상호", ""))
    if len(name) < 2:
        return False
    # 이름은 칸(낱말 묶음) 전체가 같을 때만: '가나' 가 '가나상사' 줄에 걸리지 않게
    flat = re.sub(r"\(주\)|㈜|주식회사|\(유\)|유한회사", " ", text or "")
    words = [plain_name(w) for w in re.split(r"[\s|/]+", flat)]
    words = [w for w in words if w]
    for i in range(len(words)):
        s = ""
        for w in words[i:i + 6]:
            s += w
            if s == name:
                return True
            if len(s) >= len(name):
                break
    return False


def has_period(text: str, values: dict[str, str]) -> bool:
    y, m = values.get("연도", ""), values.get("월", "")
    if not y:
        return False
    t = text or ""
    if re.search(rf"(?<!\d){y}\s*[-./년]\s*0?{int(m)}(?!\d)", t):
        return True
    return bool(re.search(rf"(?<!\d){y}{m}(?:\d\d)?(?!\d)", t))


def any_period(text: str) -> bool:
    return bool(re.search(r"(?<!\d)20\d\d\s*[-./년]\s*(?:0?[1-9]|1[0-2])(?!\d)|(?<!\d)20\d\d(?:0[1-9]|1[0-2])(?:\d\d)?(?!\d)",
                          text or ""))


def row_needs(text: str, values: dict[str, str]) -> list[str]:
    """기록할 때 누른 줄이 무엇으로 골라진 줄인지."""
    out = []
    if has_client(text, values):
        out.append("client")
    if has_period(text, values):
        out.append("period")
    if out:
        out += sorted(set(re.findall(r"(?<!\d)[1-9]차", text)))
    return out


def row_matches(text: str, needs: list[str], values: dict[str, str]) -> bool:
    for n in needs:
        if n == "client":
            if not has_client(text, values):
                return False
            b = values.get("사업자번호", "")          # 상호는 같은데 번호가 다른 업체 줄은 제외
            nums = [x for x in _numbers(text) if len(x) in (10, 11) and x[0] != "0"]
            if nums and not any(x.startswith(b) for x in nums):
                return False
        elif n == "period":
            if not has_period(text, values):
                return False
        elif not re.search(rf"(?<!\d){re.escape(n)}", text):
            return False
    return True


# ---------------- 기록 → 단계 ----------------
def is_login_step(s: dict) -> bool:
    sel = (s.get("sel") or "").lower()
    if any(m in sel for m in LOGIN_MARKERS):
        return True
    if s.get("do") == "click" and (s.get("text") or "").strip() in LOGIN_TEXTS:
        return True
    return s.get("do") == "pause" and s.get("text") == SECRET_TEXT


def _to_var(val: str, values: dict[str, str]) -> Optional[str]:
    val = (val or "").strip()
    if not val:
        return None
    for n in CLIENT_VARS + PERIOD_VARS:
        if len(values.get(n, "")) >= 2 and val == values[n]:
            return "{" + n + "}"
    if re.fullmatch(r"[\d\s-]{10,}", val):
        for n in ("관리번호", "사업자번호", "월초", "월말"):
            if values.get(n) and digits(val) == values[n]:
                return "{" + n + "}"
    return None


def templatize(steps: list[dict], values: dict[str, str], _kind: str = "") -> list[dict]:
    out = []
    for s in steps:
        if is_login_step(s):
            continue
        s = dict(s)
        row = s.pop("row", "")
        do = s.get("do")
        if do == "click":
            needs = row_needs(row, values) if row else []
            if needs:
                s["needs"] = needs
                s["sel"] = ""
                s["text"] = "" if _to_var(s.get("text", ""), values) else s.get("text", "")
                if has_client(s["text"], values) or has_period(s["text"], values):
                    s["text"] = ""
            else:
                s.pop("kind", None)
                s.pop("inside", None)
                v = _to_var(s.get("text", ""), values)
                if v:
                    s["text"], s["sel"] = v, ""
        elif do == "fill":
            s["value"] = _to_var(s.get("value", ""), values) or s.get("value", "")
        elif do == "select":
            y, m = values.get("연도", ""), values.get("월", "")
            text = s.get("text", "")
            v = _to_var(text, values) or _to_var(s.get("value", ""), values)
            if m and re.fullmatch(rf"0?{int(m)}\s*월", text):
                s["pick"] = "month"
            elif y and re.fullmatch(rf"{y}\s*년?", text):
                s["pick"] = "year"
            elif has_period(text, values):
                s["pick"] = "period"
            elif has_client(text, values):
                s["pick"] = "client"
            elif v:
                s["value"] = v
        out.append(s)
    return out


def uses_client(steps: list[dict]) -> bool:
    return any("client" in (s.get("needs") or []) or s.get("pick") == "client"
               or any("{" + v + "}" in str(s.get(f, "")) for v in CLIENT_VARS for f in ("value", "text"))
               for s in steps)


def uses_period(steps: list[dict]) -> bool:
    return any("period" in (s.get("needs") or []) or s.get("pick") in ("period", "month")
               or any("{" + v + "}" in str(s.get(f, "")) for v in PERIOD_VARS if v != "연도" for f in ("value", "text"))
               for s in steps)


def saves_file(steps: list[dict]) -> bool:
    return any(s.get("download") or s.get("do") == "save_pdf" for s in steps)


def resolve_step(step: dict, values: dict[str, str]) -> dict:
    def fill(v):
        if not isinstance(v, str):
            return v

        def rep(m):
            if m.group(1) not in ALL_VARS:
                return m.group(0)
            if not values.get(m.group(1)):
                raise MissingValue(m.group(1))
            return values[m.group(1)]
        return _VAR.sub(rep, v)
    return {k: fill(v) for k, v in step.items()}


def describe(s: dict) -> str:
    do = s.get("do", "")
    tail = "  → 파일 저장" if s.get("download") else ""
    if do == "auto":
        from .auto import NAMES
        return NAMES.get(s.get("act"), "")
    if do == "goto":
        return f"이동  {s.get('url', '')}"
    if do == "click":
        if s.get("needs"):
            names = {"client": "이 거래처", "period": "이 고지월"}
            return "표에서 " + " · ".join(names.get(n, n) for n in s["needs"]) + " 줄 누르기" + tail
        return f"누르기  {s.get('text') or '(그림 단추)'}" + tail
    if do == "fill":
        return f"입력  {s.get('value', '')}"
    if do == "select":
        names = {"month": "고지월", "year": "고지연도", "period": "고지연월", "client": "이 거래처"}
        return f"고르기  {names.get(s.get('pick')) or s.get('text') or s.get('value', '')}"
    if do == "press":
        return "Enter 키"
    if do == "pause":
        return "직접 처리"
    if do == "save_pdf":
        return "지금 화면을 PDF로 저장"
    return do


class RecipeStore:
    """공단별 순서. {site: {"steps": [...], "updated": "..."}}"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.data = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            self.data = {}

    def get(self, site: str) -> list[dict]:
        return list((self.data.get(site) or {}).get("steps") or [])

    def put(self, site: str, steps: list[dict]) -> None:
        self.data[site] = {"steps": steps, "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}
        write_json(self.path, self.data)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
