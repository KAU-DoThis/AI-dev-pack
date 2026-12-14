"""In-process transport for the AI server and worker. Never constructs an AWS client."""
import asyncio
import json
import queue
from uuid import uuid4


class LocalQueues:
    def __init__(self, config):
        self.result_url = config.result_queue_url
        self.queues = {url: queue.Queue() for url in [self.result_url, *(q.url for q in config.queues)]}
        self.loop = asyncio.get_running_loop()
        self.jobs = None
        self.traces = {}
        self.pending = {}

    def forget(self, job_id):
        for rid in self.traces.pop(job_id, {}):
            self.pending.pop(rid, None)

    def _record(self, url, body):
        rid = body["request_id"]
        if url != self.result_url:
            # Runtime is configured with one active job. Suspended chats have no
            # model calls. Replies are always correlated by their own request ID.
            active = [jid for jid in self.jobs.running if self.jobs.store.jobs[jid].status == "running"]
            if len(active) != 1:
                return
            task, payload = body["task"], body["payload"]
            event = {"task": task, "ok": None}
            if task == "llm.chat":
                event["planning"] = bool(payload.get("response_format"))
            else:
                event["input"] = payload.get("query") or payload.get("url")
            self.traces.setdefault(active[0], {})[rid] = event
            self.pending[rid] = event
            return
        event = self.pending.pop(rid, None)
        if event is None:
            return
        event["ok"] = body["ok"]
        if not body["ok"]:
            event["error"] = body["error"]["code"]
            return
        result = body["result"]
        if event["task"] == "web.search":
            event["count"] = len(result["results"])
            event["sources"] = [{"title": h.get("title"), "url": h["url"]} for h in result["results"][:5]]
        elif event["task"] == "web.fetch":
            event["count"] = len(result["content"])
            event["sources"] = [{"title": result.get("title"), "url": result["url"]}]
        elif event["task"] == "llm.chat":
            # A successful worker envelope can still contain a truncated reply.
            event["finish_reason"] = result.get("finish_reason")
            event["mode"] = (result.get("structured_output") or {}).get("type")
            event["calls"] = [c["name"] for c in result.get("tool_calls", [])]

    def send_message(self, QueueUrl, MessageBody):
        message_id = uuid4().hex
        self.loop.call_soon_threadsafe(self._record, QueueUrl, json.loads(MessageBody))
        self.queues[QueueUrl].put({"MessageId": message_id, "ReceiptHandle": message_id, "Body": MessageBody})
        return {"MessageId": message_id}

    def receive_message(self, QueueUrl, **_):
        try:
            return {"Messages": [self.queues[QueueUrl].get(timeout=0.25)]}
        except queue.Empty:
            return {}

    # Single delivery. The queues live only inside this test process.
    def delete_message(self, **_):
        pass

    def change_message_visibility(self, **_):
        pass

    def close(self):
        pass
