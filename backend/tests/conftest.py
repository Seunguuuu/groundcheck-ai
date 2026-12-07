"""Offline tests must never call a paid provider or download model weights."""
import os
import json
from pathlib import Path

os.environ["NLI_MODE"] = "heuristic"
os.environ["LLM_PROVIDER"] = "demo"
os.environ["OPENAI_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["TAVILY_API_KEY"] = ""
os.environ["WEB_VALIDATION_ENABLED"] = "false"
os.environ["USE_POSTGRES_CHECKPOINTER"] = "false"
os.environ["VERIFICATION_JOBS_ENABLED"] = "false"

import pytest

def pytest_collection_modifyitems(config, items):
    """Private replay data is optional; all other missing files are test errors."""
    if os.environ.get("GROUNDCHECK_REQUIRE_PRIVATE_REPLAYS") == "1":
        return
    archive_cases = json.loads(Path(__file__).with_name("private_replay_cases.json").read_text(encoding="utf-8"))
    backend = Path(__file__).resolve().parents[1]
    for item in items:
        _, separator, case = item.nodeid.partition("::")
        nodeid = item.path.relative_to(backend).as_posix() + separator + case
        fixture = archive_cases.get(nodeid)
        if fixture and not (backend.parent / fixture).is_file():
            item.add_marker(pytest.mark.skip(reason=f"Optional private replay archive unavailable: {fixture}"))

@pytest.fixture(autouse=True)
def isolated_wiki_transport(monkeypatch):
    # No real waiting/cache cross-contamination between independent offline fixtures.
    # Transport behavior itself is tested separately with a deterministic clock.
    from app.services import web_retrieval
    from app.services.wiki_transport import WikipediaTransport
    monkeypatch.setattr(web_retrieval,'_wiki_transport',WikipediaTransport(interval=0,retries=0))


@pytest.fixture(autouse=True)
def isolated_official_catalog_transport(monkeypatch):
    from app.services import official_catalog
    def offline():
        raise OSError('Offline test catalog')
    monkeypatch.setattr(official_catalog,'_fetch_catalog_html',offline)
