import argparse
import json
import tempfile
from pathlib import Path

from .runtime import Store
from .web import create_server


def main():
    parser = argparse.ArgumentParser(description="Local agent audit, memory, and approval lab")
    parser.add_argument("--serve", action="store_true", help="Serve the loopback approval UI")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path, help="Persistent SQLite path for --serve")
    args = parser.parse_args()

    if args.serve:
        store = Store(args.db or Path(".agent-course/stage06.sqlite3"))
        with create_server(store, args.port) as server:
            print(f"http://127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "lab.sqlite3"
        store = Store(path)
        session_id = store.start("根据审计资料写一条备忘")
        pending = store.snapshot(session_id)
        print(json.dumps({"session_id": session_id, "status": pending["status"]}))
        restored_store = Store(path)
        restored_store.resolve(session_id, pending["call_id"], "approve")
        finished = restored_store.snapshot(session_id)
        print(json.dumps(finished, indent=2))


if __name__ == "__main__":
    main()
