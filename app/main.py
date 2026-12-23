import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _error(text: str) -> None:
    if sys.platform.startswith("win"):
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text[-1500:], "4대보험 고지내역 받기", 0x10)
    else:
        print(text, file=sys.stderr)


if __name__ == "__main__":
    try:
        from insu.ui import run
        sys.exit(run())
    except Exception:  # noqa: BLE001
        import traceback
        _error("프로그램을 시작하지 못했습니다.\n\n" + traceback.format_exc())
        sys.exit(1)
