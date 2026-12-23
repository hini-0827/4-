"""새 버전 확인과 설치. 저장소 main 의 app 폴더(프로그램 파일)만 받아 바꾼다. 거래처 목록 · 설정은 따로 있어 그대로다."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import APP_VERSION, RUNTIME

REPO = "hini-0827/4-"
INFO_URL = f"https://raw.githubusercontent.com/{REPO}/main/app/insu/__init__.py"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/main"
APP_DIR = Path(__file__).resolve().parent.parent
MAX_ZIP = 30_000_000


@dataclass
class Info:
    version: str
    runtime: int
    note: str

    @property
    def newer(self) -> bool:
        return as_tuple(self.version) > as_tuple(APP_VERSION)

    @property
    def needs_full(self) -> bool:
        return self.runtime > RUNTIME


def as_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def parse(text: str) -> Info:
    """버전 파일을 실행하지 않고 글자로만 읽는다."""
    v = re.search(r'^APP_VERSION\s*=\s*"(\d+\.\d+\.\d+)"', text, re.M)
    if not v:
        raise RuntimeError("새 버전 정보를 읽지 못했습니다.")
    r = re.search(r"^RUNTIME\s*=\s*(\d+)", text, re.M)
    n = re.search(r'^UPDATE_NOTE\s*=\s*"([^"]*)"', text, re.M)
    return Info(v.group(1), int(r.group(1)) if r else 1, n.group(1) if n else "")


def _get(url: str, limit: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "4insure-notice", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError("받은 파일이 너무 큽니다.")
    return data


def check() -> Info:
    return parse(_get(INFO_URL, 100_000).decode("utf-8"))


def install(app_dir: Path = APP_DIR) -> str:
    """새 프로그램 파일을 받아 검사한 뒤 바꾼다. 중간에 잘못되면 원래대로 둔다. 설치한 버전을 돌려준다."""
    return install_zip(_get(ZIP_URL, MAX_ZIP), app_dir)


def install_zip(data: bytes, app_dir: Path) -> str:
    new, old = app_dir.with_name("app_new"), app_dir.with_name("app_old")
    for p in (new, old):
        shutil.rmtree(p, ignore_errors=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                parts = i.filename.split("/")
                if len(parts) < 3 or parts[1] != "app" or i.is_dir():
                    continue
                if any(p in ("", "..") or ":" in p or "\\" in p for p in parts[1:]):
                    raise RuntimeError("받은 파일이 올바르지 않습니다.")
                target = new.joinpath(*parts[2:])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(i))
        info = parse((new / "insu" / "__init__.py").read_text(encoding="utf-8"))
        if as_tuple(info.version) <= as_tuple(APP_VERSION):
            raise RuntimeError("아직 새 버전 파일이 준비되지 않았습니다. 몇 분 뒤 다시 해 주세요.")
        if info.needs_full:
            raise RuntimeError("이번 버전은 전체 파일을 새로 받아야 합니다.")
        for f in [new / "main.py", *(new / "insu").glob("*.py")]:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")
        ico = app_dir / "app.ico"
        if ico.exists() and not (new / "app.ico").exists():
            (new / "app.ico").write_bytes(ico.read_bytes())
        os.replace(app_dir, old)
        try:
            os.replace(new, app_dir)
        except OSError:
            os.replace(old, app_dir)
            raise
        shutil.rmtree(old, ignore_errors=True)
        return info.version
    except PermissionError as e:
        raise RuntimeError("프로그램 폴더에 쓸 수 없습니다. 문서나 바탕 화면처럼 쓸 수 있는 폴더로 옮긴 뒤 다시 해 주세요.") from e
    except (KeyError, FileNotFoundError, zipfile.BadZipFile, SyntaxError) as e:
        raise RuntimeError("받은 파일이 올바르지 않아 업데이트하지 않았습니다.") from e
    finally:
        shutil.rmtree(new, ignore_errors=True)


def restart(app_dir: Path = APP_DIR) -> None:
    args = [sys.executable, "-I", "-B", str(app_dir / "main.py")]
    subprocess.Popen(args, cwd=str(app_dir.parent), close_fds=True)
