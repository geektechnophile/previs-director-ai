import time
from pathlib import Path

_PAUSE_DIR = Path("/tmp/previs_data/_pause_flags")
_PAUSE_DIR.mkdir(parents=True, exist_ok=True)


def set_paused(run_id: str, paused: bool) -> None:
    flag = _PAUSE_DIR / f"{run_id}.paused"
    if paused:
        flag.write_text("1", encoding="utf-8")
    elif flag.exists():
        flag.unlink()


def is_paused(run_id: str) -> bool:
    return (_PAUSE_DIR / f"{run_id}.paused").exists()


def wait_if_paused(run_id: str, poll_sec: float = 0.5) -> None:
    while is_paused(run_id):
        time.sleep(poll_sec)
