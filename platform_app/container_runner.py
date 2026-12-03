# coding: utf-8
# @Author: wuxubin
import subprocess
from uuid import uuid4

IMAGE = "personal-agent-lesson-worker:local"


def run_container_worker(text: str) -> str:
    name = f"personal-agent-note-{uuid4().hex}"
    try:
        command = [
            "docker", "create", "--name", name, "--rm", "-i", "--pull=never",
            "--runtime=runc", "--network=none", "--read-only",
            "--tmpfs", "/work:rw,nosuid,nodev,noexec,size=16m,mode=1777",
            IMAGE,
        ]
        created = subprocess.run(
            command, capture_output=True, encoding="utf-8", check=True, timeout=10,
        )
        result = subprocess.run(
            ["docker", "start", "-ai", created.stdout.strip()],
            input=text, capture_output=True, encoding="utf-8", check=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("容器便笺执行失败") from error
    finally:
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass

    print("[执行器] Docker / runc")
    return result.stdout.strip()
