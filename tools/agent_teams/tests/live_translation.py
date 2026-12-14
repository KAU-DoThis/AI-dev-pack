"""Opt-in real Ollama experiment. Uses only public management and observation APIs."""

import json
import os
import re
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = os.environ.get("TEAM_TEST_URL", "http://127.0.0.1:8765")
MODEL = "gemma4:e4b"
SOURCE = """menu.play = Play
menu.settings = Settings
menu.quit = Quit
game.paused = Paused
game.resume = Resume
game.wave = Wave {0}
game.health = Health: {0}
item.copper = Copper
unit.ready = [green]Ready[]
unit.build = Build a unit
"""


def api(path, body=None):
    req = Request(
        BASE + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=130) as response:
        return json.load(response)


def report(path, project):
    original = api(path + "/file?path=game.en.properties")
    if original != SOURCE:
        raise AssertionError("The original file changed")

    def entries(body):
        return [
            line.split("=", 1)
            for line in body.splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "!"))
        ]

    def structure(pairs):
        return [
            (key.strip(), re.findall(r"\{[^}]*\}|\[[^\]]*\]", value))
            for key, value in pairs
        ]

    outputs = [
        name
        for name in project["files"]
        if name != "game.en.properties" and name.endswith(".properties")
    ]
    for name in outputs:
        translated = entries(api(path + "/file?path=" + quote(name)))
        if structure(translated) != structure(entries(original)):
            raise AssertionError("Output keys, variables or markup differ: " + name)
        if any(not re.search(r"[가-힣]",value) for _,value in translated):
            raise AssertionError("One or more sample values contain no Korean text: " + name)
        print("Verified Korean text in every value, key order, variables and tags:", name, flush=True)
    print(
        "Translation copies:",
        outputs,
        "Active rules:",
        len(project["rules"]),
        flush=True,
    )
    before = ""
    while True:
        batch = api(path + "/history?before=" + before)
        for event in batch:
            if event["kind"] == "decision":
                proposal = event["proposal"]
                print(
                    "Turn",
                    event["turn"],
                    proposal["payload"]["title"],
                    proposal["decision"],
                    proposal["tally"],
                    flush=True,
                )
        if len(batch) < 20:
            break
        before = str(batch[-1]["seq"])


def run():
    url = os.environ.get("TEAM_TEST_OLLAMA", "http://localhost:11434")
    conn = next(
        (
            c
            for c in api("/connections")
            if c["url"] == url and c["provider"] == "ollama"
        ),
        None,
    )
    if not conn:
        conn = api("/connections", dict(name="Experiment Ollama", url=url))
    conn = api("/connections/" + conn["id"] + "/check", {})
    if MODEL not in conn["models"]:
        raise RuntimeError("Required installed model not available: " + MODEL)
    existing = api("/agents")
    links = []
    for name, persona, traits, propose in [
        (
            "Translator",
            "Translate game UI into fluent Korean. Inspect the source. Make useful concrete proposals and check existing work before proposing more.",
            ["natural localization", "player experience"],
            True,
        ),
        (
            "Reviewer",
            "Independently check meaning, key order, placeholders and markup against the source. Identify specific defects when present.",
            ["accuracy", "format preservation"],
            False,
        ),
        (
            "Editor",
            "Review Korean UI terminology and tone across entries. Identify useful reusable conventions and propose missing rules or refinements when warranted.",
            ["consistency", "concise style"],
            True,
        ),
    ]:
        spec = dict(
            name=name,
            persona=persona,
            traits=traits,
            connection_id=conn["id"],
            model=MODEL,
        )
        a = next(
            (
                item
                for item in existing
                if all(item.get(k) == v for k, v in spec.items())
            ),
            None,
        )
        if not a:
            a = api("/agents", spec)
        links.append(dict(profile_id=a["id"], propose=propose))
    p = api(
        "/projects",
        dict(
            name="Multi-Agent Translation Test",
            goal="Translate the uploaded English game resource into Korean in a separate UTF-8 properties file. Preserve all keys, order, variables and formatting tags. Propose terminology or style rules when useful and follow adopted rules in subsequent work. Inspect existing files before deciding what remains.",
            memberships=links,
            files=[dict(path="game.en.properties", content=SOURCE)],
            policy=dict(turns=4),
        ),
    )
    path = "/projects/" + p["id"]
    api(path + "/start", dict(mode="model"))
    print("Started", p["id"], flush=True)
    previous = None
    while True:
        p = api(path)
        r = p["run"]
        state = (r["turn"], r["phase"], r["status"], r["tries"], p["version"])
        if state != previous:
            print(state, r["reason"], flush=True)
            previous = state
        if r["status"] != "running":
            report(path, p)
            return p["id"]
        time.sleep(2)


if __name__ == "__main__":
    run()
