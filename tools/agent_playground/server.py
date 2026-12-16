"""Loopback-only Agent Lab. The server and worker share local queues, never SQS."""
import asyncio
import os
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import asynccontextmanager, nullcontext, suppress
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx

from ai_worker.__main__ import build_node, build_registry
from ai_worker.config.loader import load
from ai_worker.exceptions import WorkerError
from playground.finance import demo_finance
from playground.memory import inspect_memory, memory_options
from playground.remote import catalog, remote_config
from playground.transport import LocalQueues

ROOT = Path(__file__).resolve().parent.parent
AI = Path(os.getenv("FINTRIS_AI_DIR", ROOT.parent / "fintris_ai")).resolve()
STATIC = Path(__file__).with_name("static")
BASE = "http://127.0.0.1:8765"
REMOTE_BASE = "http://127.0.0.1:8766"
MEMORY_BASE = "http://127.0.0.1:8767"
OLLAMA = "http://127.0.0.1:11434"
FINAL = {"completed", "failed", "cancelled"}

# Use the sibling server checkout and its already installed dependencies.
sys.path.insert(0, str(AI))
sys.path.append(str(AI / ".venv/Lib/site-packages"))
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from app.main import create_app
from app.core.model_requests import ModelError
from app.core.settings import Settings
from app.schemas.coach_chat import Mood


class Lab:
    def __init__(self, remote=None, preferred=None, memory_dir=None):
        self.sessions = {}
        self.memory_dir = memory_dir
        self.lock = asyncio.Lock()
        self.ready = False
        self.notice = f"{remote}의 모델 목록을 확인하고 있어요." if remote else "모델을 준비하고 있어요."
        self.model = ""
        self.remote = remote
        self.preferred = preferred
        self.models = []
        self.loaded = []
        self.next_model = None
        self.selection = asyncio.Event()
        self.ollama_process = None
        self.bus = self.client = self.node = self.worker = None
        self.next_user = 0

    async def ollama(self, settings):
        if settings.get("host") != OLLAMA:
            raise RuntimeError("로컬 Ollama 주소를 확인하세요.")
        async with httpx.AsyncClient(base_url=OLLAMA, trust_env=False, timeout=120) as api:
            try:
                tags = await api.get("/api/tags", timeout=3)
            except httpx.ConnectError:
                exe = shutil.which("ollama")
                if not exe:
                    raise RuntimeError("Ollama를 설치한 뒤 다시 실행하세요.")
                self.ollama_process = subprocess.Popen(
                    [exe, "serve"], env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434",
                                         "OLLAMA_NO_CLOUD": "1", "OLLAMA_NUM_PARALLEL": "1"},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(30):
                    await asyncio.sleep(0.5)
                    if self.ollama_process.poll() is not None:
                        raise RuntimeError("Ollama를 시작하지 못했습니다.")
                    try:
                        tags = await api.get("/api/tags", timeout=3)
                        break
                    except httpx.ConnectError:
                        continue
                else:
                    raise RuntimeError("Ollama가 응답하지 않습니다.")
            if self.model not in {m["name"] for m in tags.json()["models"]}:
                raise RuntimeError("Ollama에 node.yaml의 모델이 없습니다.")
            warm = await api.post("/api/generate", json={
                "model": self.model, "stream": False, "prompt": "",
                "options": settings.get("extra_body", {}).get("options", {})})
            warm.raise_for_status()

    async def discover(self):
        try:
            self.models, self.loaded = await catalog(self.remote)
        except (httpx.HTTPError, TimeoutError, WorkerError, KeyError, TypeError, AttributeError):
            raise HTTPException(503, f"{self.remote}의 Ollama에 연결할 수 없습니다. IP와 포트 설정을 확인하세요.") from None
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from None
        if not self.model and not self.next_model:
            if self.preferred and self.preferred not in self.models:
                self.notice = f"{self.preferred} 모델이 없습니다. 상단에서 사용할 모델을 선택하세요."
            elif self.preferred:
                self.select(self.preferred)
            elif len(self.loaded or self.models) == 1:
                self.select((self.loaded or self.models)[0])
            else:
                self.notice = "상단에서 사용할 원격 모델을 선택하세요."

    def select(self, name):
        if not self.remote or name not in self.models:
            raise HTTPException(422, "원격 Ollama의 목록에서 모델을 선택하세요.")
        if self.next_model or any(s.active or s.queue for s in self.sessions.values()):
            raise HTTPException(409, "모든 대화의 응답이 끝난 후 모델을 바꿀 수 있어요.")
        if self.model == name and self.ready:
            return
        self.ready = False
        self.notice = "원격 모델을 연결하고 있어요."
        self.next_model = name
        self.selection.set()

    async def start_worker(self, config, keys):
        if self.remote:
            await self.selection.wait()
            self.selection.clear()
            config = remote_config(config, self.remote, self.next_model)
        registry = build_registry(config, keys)
        self.node = build_node(config, registry, self.bus)
        self.worker = asyncio.create_task(self.node.run())
        await asyncio.wait_for(asyncio.gather(*(m.state.wait_ready() for m in registry)), 20)
        self.model = config.model("default").settings["served_name"]
        self.next_model = None

    async def start(self):
        config, keys, _ = load(ROOT / "node.yaml")
        model = config.model("default")
        if model.backend != "llm.ollama":
            raise RuntimeError("이 도구는 Ollama 모델을 사용합니다.")
        if self.remote:
            try:
                await self.discover()
            except HTTPException as exc:
                self.notice = exc.detail
        else:
            self.model = model.settings["served_name"]
            await self.ollama(model.settings)
        self.bus = LocalQueues(config, trace_memory=bool(self.memory_dir))
        await self.start_worker(config, keys)
        routes = {q.task: q.url for q in config.queues}
        options = memory_options(AI, self.memory_dir) if self.memory_dir else {"chat_idle_seconds": 86400}
        settings = Settings(llm_requests_url=routes["llm"], search_requests_url=routes["search"],
                            model_replies_url=config.result_queue_url, memory_enabled=False,
                            job_concurrency=1, model_timeout=100, job_timeout=300, **options)
        if self.memory_dir:
            self.notice = "GeneralMemory와 MindMap을 준비하고 있어요."
        os.environ["FINTRIS_INTERNAL_TOKEN"] = secrets.token_hex(32)
        inner = create_app(settings, lambda _: self.bus)
        async with inner.router.lifespan_context(inner):
            self.runtime = inner.state.runtime
            if self.memory_dir:
                if self.runtime.general_memory_state != "ready":
                    raise RuntimeError("GeneralMemory 시작 실패. 임시 SQLite 저장소를 확인하세요.")
                mm = self.runtime.mindmap_status
                if mm["state"] != "ready":
                    raise RuntimeError(f"MindMap 시작 실패 ({mm.get('error')}). "
                                       "AI 서버의 models 폴더와 torch, transformers 설치를 확인하세요.")
            self.bus.jobs = self.runtime.jobs
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=inner), base_url="http://local",
                                         headers={"X-Internal-Token": os.environ["FINTRIS_INTERNAL_TOKEN"]}) as api:
                self.client = api
                self.ready, self.notice = True, ""
                try:
                    await self.poll_sessions(config, keys)
                finally:
                    self.ready = False
                    for session in self.sessions.values():
                        if session.plain and session.active:
                            await session.cancel()

    async def poll_sessions(self, config, keys):
        while not self.worker.done():
            if self.next_model:
                self.node.stopping.set()
                await self.worker
                await self.start_worker(config, keys)
                self.ready, self.notice = True, ""
            async with self.lock:
                for session in list(self.sessions.values()):
                    if session.active:
                        try:
                            await session.poll()
                        except (HTTPException, httpx.HTTPError):
                            session.warning = "상태 조회 중 오류가 발생했습니다. 다시 확인하고 있어요."
            await asyncio.sleep(0.55)
        raise RuntimeError("워커가 종료되었습니다. 실행 파일을 다시 열어 주세요.")

    async def serve(self):
        try:
            await self.start()
        except Exception as exc:
            self.notice = str(exc) if type(exc) is RuntimeError else (
                f"시작 실패 ({type(exc).__name__}). node.yaml, .env와 Ollama를 확인하세요.")
            print(self.notice, flush=True)
        finally:
            self.ready = False
            if self.node:
                self.node.stopping.set()
                with suppress(Exception):
                    await self.worker
            proc = self.ollama_process
            if proc and proc.poll() is None:
                with suppress(Exception):
                    async with httpx.AsyncClient(trust_env=False, timeout=8) as api:
                        await api.post(OLLAMA + "/api/generate", json={"model": self.model, "keep_alive": 0})
                proc.terminate()
                await asyncio.to_thread(proc.wait)

    def new(self, plain=False, *, same_as=None):
        if plain and not self.remote:
            raise HTTPException(422, "모델 단독 테스트는 원격 Playground에서 사용할 수 있어요.")
        if len(self.sessions) >= 100:
            raise HTTPException(409, "이전 세션을 삭제한 뒤 다시 시도하세요.")
        if same_as is not None:
            if not self.memory_dir or plain or same_as.plain:
                raise HTTPException(409, "장기기억 테스트에서만 같은 사용자로 대화를 열 수 있어요.")
            user = same_as.user
        else:
            self.next_user += 1
            user = self.next_user
        session = (PlainSession if plain else Session)(self, user)
        self.sessions[session.id] = session
        return session

    async def internal(self, method, url, **kwargs):
        if not self.ready:
            raise HTTPException(503, self.notice)
        response = await self.client.request(method, url, **kwargs)
        if not response.is_success:
            raise HTTPException(409, f"AI 서버 요청 실패 ({response.status_code})")
        return response.json()


class Session:
    plain = False

    def __init__(self, lab, user):
        self.lab, self.user = lab, user
        self.id = uuid4().hex
        self.title = "새 대화"
        self.mood = Mood(type="neutral")
        self.turns, self.queue = [], []
        self.active = None
        self.updated = time.time()
        self.warning = ""

    def summary(self):
        return {"id": self.id, "title": self.title, "updated": self.updated, "plain": self.plain,
                **({"user": self.user} if self.lab.memory_dir else {}),
                "status": self.active["job"]["status"] if self.active else "idle"}

    def url(self, action=""):
        return f"/internal/ai/jobs/{self.active['id']}{action}?userId={self.user}&sessionId={self.id}"

    async def send(self, text, mood=None):
        # The AI server snapshots mood on the first message of each job.
        # Follow-ups and queued batch lines keep that mood.
        selected = self.mood if self.active or mood is None else mood
        receipt = await self.lab.internal("POST", "/internal/ai/coach/chat", json={
            **(demo_finance() if self.lab.memory_dir else {}),
            "userId": self.user, "sessionId": self.id, "text": text, "mood": selected.model_dump()})
        jid = receipt["jobId"]
        if not self.turns:
            self.title = " ".join(text.split())[:45]
        self.updated = time.time()
        if self.active is None or self.active["id"] != jid:
            self.mood = selected
            self.active = {"id": jid, "mood": selected.model_dump(), "inputs": [], "job": {"status": receipt["status"]},
                           "events": [], "calls": [], "polls": 0}
            if self.lab.remote:
                self.active.update(remote=self.lab.remote, model=self.lab.model)
            self.turns.append(self.active)
        self.active["inputs"].append({"text": text})
        self.warning = ""

    async def poll(self):
        turn = self.active
        job = await self.lab.internal("GET", self.url())
        turn["job"] = job
        turn["polls"] += 1
        events = turn["events"]
        cursor = events[-1]["seq"] if events else 0
        while job["lastEventSeq"] > cursor:
            page = await self.lab.internal("GET", self.url("/events") + f"&after={cursor}&limit=100")
            if not page["events"]:
                break
            events.extend(page["events"])
            cursor = page["nextCursor"]
        turn["calls"] = list(self.lab.bus.traces.get(turn["id"], {}).values())
        self.warning = ""
        if job["status"] in FINAL:
            self.lab.bus.forget(turn["id"])
            await self.advance()

    async def advance(self):
        self.active = None
        if self.queue:
            await self.send(self.queue[0])
            self.queue.pop(0)

    async def cancel(self):
        self.queue.clear()
        if self.active:
            await self.lab.internal("POST", self.url("/cancel"))
            await self.poll()

    async def answer(self, text, question_id):
        interaction = self.active and self.active["job"].get("interaction")
        if not interaction or interaction["questionId"] != question_id or len(text) > 2000:
            raise HTTPException(409, "추가 질문과 답변 길이를 확인하세요.")
        await self.lab.internal("POST", self.url("/answer"), json={"questionId": question_id, "answer": text})
        self.active["inputs"].append({"question": interaction["question"], "text": text})
        self.updated = time.time()
        await self.poll()

    async def discard(self):
        await self.cancel()
        if self.lab.ready and not self.plain:
            # Release this local test user's conversation and retained API data.
            runtime = self.lab.runtime
            agent = await runtime.agents.get_agent(self.user)
            if agent:
                agent.rooms.pop(self.id, None)
                if self.lab.memory_dir:
                    agent.mark_active()
                    agent.unarchived.pop(self.id, None)
                    agent.previous_web_sources.pop(self.id, None)
            for turn in self.turns:
                runtime.jobs.store.jobs.pop(turn["id"], None)
                plan = turn["job"].get("plan")
                if plan:
                    runtime.plans.plans.pop(plan["planId"], None)
        del self.lab.sessions[self.id]


class PlainSession(Session):
    """Use the same model and worker with user/assistant history only."""
    plain = True

    async def send(self, text, mood=None):
        if not self.lab.ready:
            raise HTTPException(503, self.lab.notice)
        if self.active:
            raise HTTPException(409, "모델 응답을 기다리거나 중지한 후 보내세요.")
        messages = []
        for turn in self.turns:
            if turn["job"]["status"] == "completed":
                messages.extend([{"role": "user", "content": turn["inputs"][0]["text"]},
                                 {"role": "assistant", "content": turn["job"]["result"]["text"]}])
        messages.append({"role": "user", "content": text})
        if not self.turns:
            self.title = " ".join(text.split())[:45]
        self.updated = time.time()
        self.active = {"id": uuid4().hex, "model": self.lab.model, "remote": self.lab.remote,
                       "inputs": [{"text": text}], "polls": 0, "events": [],
                       "job": {"status": "running", "startedAt": datetime.now(timezone.utc).isoformat()},
                       "calls": [{"task": "llm.chat", "mode": "PLAIN", "ok": None}]}
        self.turns.append(self.active)
        self.task = asyncio.create_task(self.lab.runtime.models.request(
            "llm.chat", {"model": "default", "messages": messages, "options": {"max_tokens": 2048}}))

    async def poll(self):
        turn = self.active
        turn["polls"] += 1
        if not self.task.done():
            return
        job, call = turn["job"], turn["calls"][0]
        job["endedAt"] = datetime.now(timezone.utc).isoformat()
        try:
            result = self.task.result()
        except asyncio.CancelledError:
            job["status"] = "cancelled"
        except Exception as exc:
            code = exc.code if isinstance(exc, ModelError) else "INFERENCE_FAILED"
            job.update(status="failed", error={"code": code})
            call.update(ok=False, error=code)
        else:
            job.update(status="completed", result={"text": result["content"]})
            call.update(ok=True, finish_reason=result["finish_reason"])
        self.task = None
        await self.advance()

    async def cancel(self):
        self.queue.clear()
        if self.active:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            await self.poll()


@asynccontextmanager
async def lifespan(app):
    memory = getattr(app.state, "memory", False)
    with TemporaryDirectory(prefix="fintris-lab-") if memory else nullcontext() as directory:
        app.state.lab = lab = Lab(getattr(app.state, "remote", None), getattr(app.state, "preferred", None),
                                  Path(directory) if directory else None)
        task = asyncio.create_task(lab.serve())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def local_only(request: Request, call_next):
    base = getattr(app.state, "base", BASE)
    if (request.headers.get("host") != base.split("//")[1]
            or request.headers.get("origin", base) != base
            or (request.url.path.startswith("/api/") and request.headers.get("x-agent-lab") != "1")):
        return JSONResponse({"detail": "로컬 페이지에서 실행하세요."}, status_code=403)
    response = await call_next(request)
    response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                             "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})
    return response


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/assets/{name}")
async def asset(name: str):
    if name not in {"app.js", "style.css", "brand.svg"}:
        raise HTTPException(404)
    return FileResponse(STATIC / name)


@app.get("/api/state")
async def state(sid: str = "", inspect: bool = False):
    lab = app.state.lab
    async with lab.lock:
        s = lab.sessions.get(sid)
        result = {
            "ready": lab.ready, "notice": lab.notice, "model": lab.model, "memory": bool(lab.memory_dir),
            "remote": lab.remote, "models": lab.models, "loaded": lab.loaded, "changing": bool(lab.next_model),
            "sessions": [x.summary() for x in sorted(lab.sessions.values(), key=lambda x: -x.updated)],
            "session": {**s.summary(), "mood": None if s.plain else s.mood.model_dump(), "turns": s.turns,
                        "queue": s.queue, "warning": s.warning} if s else None,
        }
    if inspect and lab.memory_dir and lab.ready and s:
        result["stored"] = await inspect_memory(lab.runtime, s.user)
    return result


@app.get("/api/finance")
async def finance():
    lab = app.state.lab
    if not lab.memory_dir:
        raise HTTPException(404)
    return demo_finance()


@app.post("/api/{action}")
async def command(action: str, body: dict):
    lab = app.state.lab
    async with lab.lock:
        if action == "new" and body.get("sameUser") is not True:
            return {"id": lab.new(plain=body.get("plain") is True).id}
        if action == "stop":
            app.state.server.should_exit = True
            return {"ok": True}
        if action == "models" and lab.remote:
            await lab.discover()
            return {"ok": True}
        if action == "select" and lab.remote:
            lab.select(body.get("model"))
            return {"ok": True}
        s = lab.sessions.get(str(body.get("sid")))
        if not s:
            raise HTTPException(404, "세션이 없습니다. 새 대화를 열어 주세요.")
        if action == "new":
            return {"id": lab.new(plain=body.get("plain") is True, same_as=s).id}
        if action in {"reset", "delete"}:
            await s.discard()
            return {"id": lab.new(plain=s.plain).id if action == "reset" else None}
        mood = s.mood
        if action == "mood" or (action in {"send", "batch"} and "mood" in body):
            try:
                mood = Mood.model_validate(body.get("mood"))
            except ValueError:
                raise HTTPException(422, "지원하는 초불이 기분을 선택하세요.") from None
        if action == "mood":
            if s.plain:
                raise HTTPException(409, "모델 단독 테스트에는 기분을 적용하지 않습니다.")
            if s.active or s.queue:
                raise HTTPException(409, "현재 응답이 끝난 뒤 기분을 바꿀 수 있어요.")
            s.mood = mood
        elif action == "cancel":
            await s.cancel()
        elif action == "rename":
            s.title = str(body.get("text", "")).strip()[:60] or s.title
        elif action in {"send", "answer", "batch"}:
            # Only one active job can own the transport trace at a time.
            if any(other is not s and other.active and (s.plain or other.plain)
                   for other in lab.sessions.values()):
                raise HTTPException(409, "다른 대화의 응답이 끝난 후 전송하세요.")
            lines = body.get("lines") if action == "batch" else [body.get("text")]
            if (not isinstance(lines, list) or not 1 <= len(lines) <= 20
                    or not all(isinstance(t, str) and 0 < len(t.strip()) <= 8000 for t in lines)):
                raise HTTPException(422, "한 번에 1~20개, 질문당 최대 8,000자까지 입력하세요.")
            if action == "answer":
                await s.answer(lines[0].strip(), body.get("questionId"))
            else:
                if s.active:
                    await s.poll()
                if action == "batch" and s.active:
                    raise HTTPException(409, "진행 중인 답변을 마친 뒤 실행하세요.")
                await s.send(lines[0].strip(), mood)
                if action == "batch":
                    s.queue = [line.strip() for line in lines[1:]]
                await s.poll()
        else:
            raise HTTPException(404)
        return {"id": s.id}
