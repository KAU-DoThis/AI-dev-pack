import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit
from .agents import profiles
from .common import encoded, require
from .config import FRONTEND_DIR
from .projects import manage, project_detail, setup_file_work
from .providers import connections
from . import catalog_store
from .workspace import path_name


class Handler(BaseHTTPRequestHandler):
    def send(self, body, mime="application/json; charset=utf-8", code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self, post):
        u = urlsplit(self.path)
        parts = u.path.strip("/").split("/")
        if parts == [""] and not post:
            return self.send(
                (FRONTEND_DIR / "index.html").read_bytes(), "text/html; charset=utf-8"
            )
        if not post and parts in (["app.js"], ["board.js"], ["board.css"]):
            return self.send(
                (FRONTEND_DIR / parts[0]).read_bytes(),
                (
                    "text/css; charset=utf-8"
                    if parts[0].endswith(".css")
                    else "text/javascript; charset=utf-8"
                ),
            )
        require(parts[0] in ("projects", "agents", "connections"), "Unknown route")
        data = {}
        args = {k: v[0] for k, v in parse_qs(u.query).items()}
        if post:
            require(
                self.headers.get_content_type() == "application/json", "Expected JSON"
            )
            length = int(self.headers.get("Content-Length", 0))
            require(0 < length <= 16 * 1024 * 1024, "Invalid body size")
            data = json.loads(self.rfile.read(length))
        store = self.server.store
        if (
            parts[0] == "connections"
            and len(parts) == 3
            and parts[2] in ("check", "test")
            and post
        ):
            result = connections.probe(store, parts[1], parts[2], data)
            return self.send(encoded(result).encode())
        with store.tx() as db:
            if parts[0] in ("agents", "connections"):
                require(len(parts) <= 2, "Unknown route")
                if post:
                    resource = profiles if parts[0] == "agents" else connections
                    result = resource.save(
                        db, data, parts[1] if len(parts) > 1 else None
                    )
                else:
                    result = catalog_store.records(db, parts[0])
            elif len(parts) == 1:
                if post:
                    p = store.create(db, data)
                    for item in data.get("files", []):
                        manage(store, db, p, "upload", item)
                    if data.get("file_work"):
                        setup_file_work(
                            store, db, p, data["file_work"], data.get("policy", {})
                        )
                        store.save(db, p)
                    result = {"id": p["id"]}
                else:
                    result = store.projects(db)
            else:
                p = store.load(db, parts[1])
                op = parts[2] if len(parts) > 2 else ""
                if post:
                    manage(store, db, p, op, data)
                    result = {"ok": True}
                elif op == "file":
                    result = store.state(db, p)["files"][path_name(args["path"])]
                elif op == "history":
                    result = store.history(
                        db, p, args.get("q", ""), int(args.get("before", 2**63 - 1))
                    )
                elif op == "board":
                    result = store.discussions(
                        db, p, args.get("q", ""), int(args.get("before", 2**63 - 1)),
                        category=args.get("category","all")
                    )
                else:
                    result = project_detail(store, db, p)
        self.send(encoded(result).encode())

    def dispatch(self, post):
        try:
            require(
                self.headers.get("Host", "").split(":")[0]
                in ("127.0.0.1", "localhost"),
                "Local requests only",
            )
            self.handle_api(post)
        except (ValueError, KeyError, TypeError, IndexError, OSError) as e:
            self.send(encoded({"error": str(e)}).encode(), code=400)

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)
