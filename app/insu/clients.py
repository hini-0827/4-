"""거래처 목록: 저장, 엑셀 · 붙여넣기로 가져오기, 월별 받은 상태."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from .recipes import digits, write_json

NAME_HEADS = ("상호명", "상호", "회사명", "사업장명", "거래처명", "사업장명칭", "업체명")
MGMT_HEADS = ("사업장관리번호", "관리번호")
BIZ_HEADS = ("사업자번호", "사업자등록번호")
STATE_HEADS = ("상태", "거래상태")


def data_dir() -> Path:
    base = os.environ.get("INSU_DATA_DIR")
    if base:
        return Path(base)
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA") or Path.home()) / "4대보험고지내역"
    return Path.home() / ".insu4"


def norm_no(v) -> str:
    """사업자번호 10자리면 끝에 0을 붙인 사업장관리번호로. 형식이 아니면 ''."""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    d = digits(v)
    if len(d) == 10:
        return d + "0"
    return d if len(d) == 11 else ""


def fmt_no(d: str) -> str:
    return f"{d[:3]}-{d[3:5]}-{d[5:10]}-{d[10:]}" if len(d) == 11 else d


def from_rows(rows: list[list]) -> tuple[list[tuple[str, str]], int]:
    """제목 줄을 찾아 (상호, 관리번호) 목록과 번호가 잘못된 줄 수."""
    def key(c):
        return re.sub(r"[\s*()]", "", str(c or ""))
    head = None
    for i, r in enumerate(rows[:20]):
        ks = [key(c) for c in r]
        n = next((ks.index(h) for h in NAME_HEADS if h in ks), None)
        cols = [ks.index(h) for h in MGMT_HEADS + BIZ_HEADS if h in ks]
        if n is not None and cols:
            head = (i, n, cols, next((ks.index(h) for h in STATE_HEADS if h in ks), None))
            break
    out, bad = [], 0
    if head:
        i, n, cols, st = head
        for r in rows[i + 1:]:
            def at(c):
                return r[c] if c is not None and c < len(r) else None
            name = str(at(n) or "").strip()
            if str(at(st) or "").strip() in ("폐업", "이관", "해지"):
                continue
            no = next((x for x in (norm_no(at(c)) for c in cols) if x), "")
            if name and no:
                out.append((name, no))
            elif name and any(at(c) for c in cols):
                bad += 1
        return out, bad
    for r in rows:                              # 제목이 없으면 번호처럼 생긴 칸 + 첫 글자 칸
        no = next((x for x in (norm_no(c) for c in r) if x), "")
        name = next((str(c).strip() for c in r if c and re.search(r"[가-힣A-Za-z]", str(c))), "")
        if name and no:
            out.append((name, no))
        elif name or no:
            bad += 1
    return out, bad


def read_excel(path: str) -> list[list]:
    p = Path(path)
    if p.suffix.lower() == ".xls":
        import xlrd
        sh = xlrd.open_workbook(str(p)).sheet_by_index(0)
        return [sh.row_values(i) for i in range(sh.nrows)]
    if p.suffix.lower() == ".csv":
        import csv
        raw = p.read_bytes()
        for enc in ("utf-8-sig", "cp949"):
            try:
                return list(csv.reader(raw.decode(enc).splitlines()))
            except UnicodeDecodeError:
                continue
        return []
    import openpyxl
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    try:
        best: list[list] = []
        for ws in wb.worksheets:                  # 안내 시트가 따로 있을 수 있어 거래처가 가장 많이 나오는 시트
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            if not best or len(from_rows(rows)[0]) > len(from_rows(best)[0]):
                best = rows
        return best
    finally:
        wb.close()


class Store:
    def __init__(self, folder: Path | None = None):
        self.dir = folder or data_dir()
        self.path = self.dir / "거래처.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.data = {}
        except (OSError, ValueError):             # 깨진 파일은 덮어쓰지 않고 남겨 둠
            self.data = {}
            try:
                self.path.replace(self.path.with_suffix(".손상.json"))
            except OSError:
                pass
        self.data.setdefault("clients", [])       # [{"name", "no", "on"}]
        self.data.setdefault("status", {})        # {"2026-12": {"관리번호": {"nps": {...}}}}
        self.data.setdefault("config", {})

    def save(self) -> None:
        write_json(self.path, self.data)

    @property
    def clients(self) -> list[dict]:
        return self.data["clients"]

    def add_many(self, items: list[tuple[str, str]]) -> tuple[int, int]:
        """(새로 넣은 수, 이미 있던 수)"""
        have = {c["no"] for c in self.clients}
        new = dup = 0
        for name, no in items:
            if no in have:
                dup += 1
                continue
            have.add(no)
            self.clients.append({"name": name, "no": no, "on": True})
            new += 1
        self.save()
        return new, dup

    def status(self, ym: str, no: str, site: str) -> dict:
        return ((self.data["status"].get(ym) or {}).get(no) or {}).get(site) or {}

    def set_status(self, ym: str, no: str, site: str, st: dict) -> None:
        self.data["status"].setdefault(ym, {}).setdefault(no, {})[site] = st
        self.save()
