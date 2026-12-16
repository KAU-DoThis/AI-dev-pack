"""An explicit LAN Ollama target for Agent Lab. No local fallback or model pulls."""
import asyncio
from contextlib import suppress
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Network

import httpx

from ai_worker.exceptions import WorkerError
from ai_worker.inference.llm.http_json import DEFAULT_MAX_RESPONSE_BYTES, get_json


def lan_address(value: str) -> str:
    """The target comes from the launcher, never from browser requests."""
    host, sep, port = value.partition(":")
    ip = IPv4Address(host)
    if not any(ip in IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("LAN IPv4 address required")
    if sep and not (port.isascii() and port.isdecimal() and 1 <= int(port) <= 65535):
        raise ValueError("Invalid port")
    return f"{ip}:{int(port) if sep else 11434}"


def remote_config(config, address, name):
    """Replace only the in-memory default model, preserving queues and search."""
    model = config.model("default")
    settings = {**model.settings, "host": f"http://{address}", "served_name": name}
    remote = replace(model, settings=settings)
    return replace(config, models=tuple(remote if m is model else m for m in config.models))


async def catalog(address):
    async with httpx.AsyncClient(base_url=f"http://{address}", trust_env=False, timeout=4) as api:
        async with asyncio.timeout(6):
            tags = await get_json(api, "/api/tags", {}, DEFAULT_MAX_RESPONSE_BYTES)
            names = [m["name"] for m in tags["models"] if isinstance(m.get("name"), str)
                     and m["name"].strip() and not m.get("remote_host") and not m.get("remote_model")]
            if not names:
                raise RuntimeError("원격 Ollama에 설치된 로컬 모델이 없습니다.")
            # Installation and residency are different. Listing models must not load one.
            loaded = []
            with suppress(httpx.HTTPError, WorkerError, TimeoutError, KeyError, TypeError):
                async with asyncio.timeout(1.5):
                    ps = await get_json(api, "/api/ps", {}, DEFAULT_MAX_RESPONSE_BYTES)
                    loaded = [m["name"] for m in ps["models"] if m["name"] in names]
            return names, loaded
