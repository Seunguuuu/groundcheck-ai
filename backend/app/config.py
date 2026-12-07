from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    app_name: str = "GroundCheck API"
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql://groundcheck:groundcheck@localhost:5432/groundcheck",
    )
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    tavily_api_key: str | None = os.getenv("TAVILY_API_KEY")
    tavily_enabled: bool = os.getenv("TAVILY_ENABLED", "true").lower() == "true"
    tavily_search_depth: str = os.getenv("TAVILY_SEARCH_DEPTH", "basic")
    tavily_max_pages: int = int(os.getenv("TAVILY_MAX_PAGES", "3"))
    source_policy_mode: str = os.getenv("SOURCE_POLICY_MODE", "balanced").lower()
    wikipedia_min_interval: float = float(os.getenv('WIKIPEDIA_MIN_INTERVAL','1.0'))
    wikipedia_cache_ttl: float = float(os.getenv('WIKIPEDIA_CACHE_TTL','3600'))
    llm_provider: str = os.getenv("LLM_PROVIDER", "auto").lower()
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4.1-mini")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
    nli_model: str = os.getenv(
        "NLI_MODEL",
        "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",
    )
    nli_mode: str = os.getenv("NLI_MODE", "heuristic")
    nli_auto_support_min_confidence: float = float(os.getenv("NLI_AUTO_SUPPORT_MIN_CONFIDENCE", "0.78"))
    question_search_top_k_per_source: int = int(os.getenv("QUESTION_SEARCH_TOP_K_PER_SOURCE", "3"))
    max_iterations: int = int(os.getenv("MAX_ITERATIONS", "2"))
    top_k: int = int(os.getenv("TOP_K", "5"))
    evidence_min_score: float = float(os.getenv("EVIDENCE_MIN_SCORE", "0.08"))
    web_validation_enabled: bool = (
        os.getenv("WEB_VALIDATION_ENABLED", "true").lower() == "true"
    )
    web_validation_top_k: int = int(os.getenv("WEB_VALIDATION_TOP_K", "3"))
    external_sources: str = os.getenv(
        "EXTERNAL_SOURCES", "wikipedia,government,academic,news,nasa,korean_language,europe_pmc"
    )
    # Fixed entity->page routes are retained only for explicit ablation runs.
    specialized_reference_enabled: bool = (
        os.getenv("SPECIALIZED_REFERENCE_ENABLED", "false").lower() == "true"
    )
    source_validation_max_claims: int = int(
        os.getenv("SOURCE_VALIDATION_MAX_CLAIMS", "5")
    )
    source_rejection_confidence: float = float(
        os.getenv("SOURCE_REJECTION_CONFIDENCE", "0.75")
    )
    use_postgres_checkpointer: bool = (
        os.getenv("USE_POSTGRES_CHECKPOINTER", "false").lower() == "true"
    )


settings = Settings()
