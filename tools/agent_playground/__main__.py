r"""Run python -m playground [--memory | --remote IP[:PORT] --model TAG] [--open]."""
import argparse
import os
import threading
import webbrowser

from .remote import lan_address
from .server import BASE, MEMORY_BASE, REMOTE_BASE, ROOT, app
import httpx
import uvicorn


def running(base):
    try:
        response = httpx.get(base + "/api/state", headers={"X-Agent-Lab": "1"}, timeout=2, trust_env=False)
        if response.status_code == 200 and "sessions" in response.json():
            return response.json()
    except (httpx.HTTPError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser(description="Fintris Agent Lab")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--remote", type=lan_address, metavar="IP[:PORT]", help="LAN Ollama address")
    target.add_argument("--memory", action="store_true", help="Test GeneralMemory and MindMap locally")
    parser.add_argument("--model", help="Preferred remote Ollama tag")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if args.model and not args.remote:
        parser.error("--model requires --remote")
    os.chdir(ROOT)
    base = MEMORY_BASE if args.memory else REMOTE_BASE if args.remote else BASE
    existing = running(base)
    if existing:
        if existing.get("remote") != args.remote or bool(existing.get("memory")) != args.memory:
            parser.error(f"{base}에서 다른 서버가 실행 중입니다. 해당 서버를 먼저 종료하세요.")
        print("Agent Lab is already running at", base)
        if args.model and existing.get("model") != args.model:
            print(f"상단에서 {args.model} 모델을 선택하세요.")
        if args.open:
            webbrowser.open(base)
        return
    print("Fintris Agent Lab", base, flush=True)
    app.state.remote, app.state.preferred = args.remote, args.model
    app.state.memory, app.state.base = args.memory, base
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=httpx.URL(base).port, access_log=False,
                                          log_level="warning", proxy_headers=False))
    app.state.server = server
    if args.open:
        def open_page():
            if running(base):
                webbrowser.open(base)
        threading.Timer(1, open_page).start()
    server.run()


if __name__ == "__main__":
    main()
