"""Offline tests must never call a paid provider or download model weights."""
import os

os.environ["NLI_MODE"] = "heuristic"
os.environ["LLM_PROVIDER"] = "demo"
os.environ["OPENAI_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["TAVILY_API_KEY"] = ""
os.environ["WEB_VALIDATION_ENABLED"] = "false"
os.environ["USE_POSTGRES_CHECKPOINTER"] = "false"
os.environ["VERIFICATION_JOBS_ENABLED"] = "false"

import pytest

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
