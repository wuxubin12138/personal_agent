# coding: utf-8
# @Author: wuxubin
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

WORKER = Path(__file__).with_name("worker.py").resolve()


def run_worker(text: str) -> str:
    with TemporaryDirectory(prefix="agent-session-") as directory:
        note = Path(directory) / "note.txt"
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(WORKER)],
            cwd=directory,
            env={name: os.environ[name] for name in ("SystemRoot",) if name in os.environ},
            input=text,
            capture_output=True,
            encoding="utf-8",
            check=True,
            timeout=5,
        )
        print(f"写入位置 {note}")
    print(f"退出后文件还在 {note.exists()}")
    return result.stdout.strip()


def main():
    for text in ("第一次会话", "第二次会话"):
        print(f"子进程返回 {run_worker(text)}")


if __name__ == "__main__":
    main()
