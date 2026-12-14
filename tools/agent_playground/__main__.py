r"""Run with .venv\Scripts\python.exe -m playground [--open]."""
import os
import sys
import threading
import webbrowser

from .server import BASE, ROOT, app
import httpx
import uvicorn


def running():
    try:
        response = httpx.get(BASE + "/api/state", headers={"X-Agent-Lab": "1"}, timeout=2, trust_env=False)
        return response.status_code == 200 and "sessions" in response.json()
    except (httpx.HTTPError, ValueError):
        return False


def main():
    os.chdir(ROOT)
    if running():
        print("Agent Lab is already running at", BASE)
        if "--open" in sys.argv:
            webbrowser.open(BASE)
        return
    print("Fintris Agent Lab", BASE, flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8765, access_log=False,
                                          log_level="warning", proxy_headers=False))
    app.state.server = server
    if "--open" in sys.argv:
        def open_page():
            if running():
                webbrowser.open(BASE)
        threading.Timer(1, open_page).start()
    server.run()


if __name__ == "__main__":
    main()
