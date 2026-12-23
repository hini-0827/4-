"""받은 파일에서 글자 읽기 (엑셀 · 표 형식 · 글자 파일). 읽을 수 없으면 ''."""
from __future__ import annotations

import re
from pathlib import Path


def text_of(path: Path) -> str:
    try:
        head = path.read_bytes()[:8]
        if head.startswith(b"PK"):
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            try:
                return "\n".join(" ".join(str(v) for v in row if v is not None)
                                 for ws in wb.worksheets for row in ws.iter_rows(values_only=True, max_row=3000))
            finally:
                wb.close()
        if head.startswith(b"\xd0\xcf\x11\xe0"):
            import xlrd
            wb = xlrd.open_workbook(str(path))
            out = []
            for sh in wb.sheets():
                for r in range(min(sh.nrows, 3000)):
                    out.append(" ".join(str(int(v)) if isinstance(v, float) and v == int(v) else str(v)
                                        for v in sh.row_values(r) if v != ""))
            return "\n".join(out)
        if head.startswith(b"%PDF") or path.suffix.lower() in (".png", ".zip"):
            return ""
        raw = path.read_bytes()[:3_000_000]
        for enc in ("utf-8-sig", "cp949"):
            try:
                return re.sub(r"<[^>]+>", " ", raw.decode(enc))
            except UnicodeDecodeError:
                continue
    except Exception:  # noqa: BLE001 - 못 읽는 형식이면 확인 없이
        pass
    return ""
