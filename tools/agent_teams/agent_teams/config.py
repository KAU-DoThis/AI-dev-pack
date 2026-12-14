import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = PACKAGE_DIR / "frontend"
EXAMPLES_DIR = PACKAGE_DIR / "examples"


def data_directory():
    checkout = PACKAGE_DIR.parent
    base = (
        checkout
        if (checkout / "pyproject.toml").is_file()
        and (checkout / "server.py").is_file()
        else Path.home() / ".agent_teams"
    )
    return (base / os.environ.get("TEAM_DATA", "data")).resolve()


DEFAULTS = dict(
    anonymous_comments=False,
    anonymous_votes=True,
    live=False,
    revisions=2,
    turns=20,
    calls=200,
)

DEFAULT_MODEL = "gemma4:e4b"
MAX_FILE_BYTES = 2 * 1024 * 1024
DEFAULT_URL = "http://localhost:11434"

CHOICES = ["APPROVE", "REJECT", "REQUEST_CHANGES"]
