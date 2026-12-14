import os
import threading
import time
from http.server import ThreadingHTTPServer
from .api import Handler
from .config import data_directory
from .storage import Store
from .worker import step


def serve():
    store = Store(data_directory())
    server = ThreadingHTTPServer(
        ("127.0.0.1", int(os.getenv("TEAM_PORT", "8765"))), Handler
    )
    server.store = store

    def work():
        while True:
            with store.tx() as db:
                ids = store.project_ids(db)
            for pid in ids:
                step(store, pid)
            time.sleep(0.5)

    threading.Thread(target=work, daemon=True).start()
    print(f"Workspace ready at http://127.0.0.1:{server.server_port}", flush=True)
    server.serve_forever()
