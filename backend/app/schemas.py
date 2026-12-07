from typing import Literal
from pydantic import BaseModel, Field, field_validator, computed_field


VerdictLabel = Literal["supported", "refuted", "neutral"]
ExternalSourceType = Literal[
    "encyclopedia",
    "government",
    "academic",
    "news",
    "web",
]


class Evidence(BaseModel):
    id: str
    parent_evidence_id: str | None = None
    text: str
    source: str
    score: float = Field(ge=0, le=1)
    source_type: ExternalSourceType | None = None
    source_url: str | None = None
    publisher: str = ""
    published_at: str | None = None


class ExternalEvidence(BaseModel):
    title: str
    url: str
    text: str
    score: float = Field(ge=0, le=1)
    source_type: ExternalSourceType = "encyclopedia"
    publisher: str = ""
    published_at: str | None = None
    content_kind: Literal["body", "abstract", "metadata", "snippet"] = "body"
    requires_language_review: bool = False


class SourceVerdict(BaseModel):
    id: str
    evidence_id: str
    claim: str
    label: VerdictLabel
    confidence: float = Field(ge=0, le=1)
    nli_processing_failed: bool = False
    external_evidence: ExternalEvidence | None = None
    external_evidence_items: list[ExternalEvidence] = Field(default_factory=list)
    probabilities: dict[str, float]
    explanation: str
    search_status: Literal["completed", "no_results", "error"]
    comparison_items: list[dict] = Field(default_factory=list)


class AutomaticVerdict(BaseModel):
    """Automatic NLI plus policy result, never the human-adjusted label."""
    label: VerdictLabel
    confidence: float = Field(ge=0, le=1)
    probabilities: dict[str, float]
    explanation: str
    verification_method: Literal["nli", "insufficient_evidence", "conflicting_evidence"]


class HumanDecision(BaseModel):
    label: VerdictLabel
    comment: str = ""


class ClaimVerdict(BaseModel):
    id: str
    claim: str
    label: VerdictLabel
    confidence: float = Field(ge=0, le=1)
    evidence: Evidence | None = None
    probabilities: dict[str, float]
    explanation: str
    retrieval_score: float = Field(default=0, ge=0, le=1)
    verification_method: Literal["nli", "insufficient_evidence", "conflicting_evidence"] = "nli"
    human_reviewed: bool = False
    automatic_verdict: AutomaticVerdict | None = None
    human_decision: HumanDecision | None = None
    comparison_items: list[dict] = Field(default_factory=list)
    relation_checks: list[dict] = Field(default_factory=list)


class VerifyRequest(BaseModel):
    question: str = Field(min_length=2,max_length=2000)
    document_id: str | None = None
    document_text: str | None = Field(default=None,max_length=2_000_000)
    document_name: str = Field(default="직접 입력한 문서",max_length=500)

    @field_validator("question")
    @classmethod
    def nonblank_question(cls, value: str) -> str:
        value = value.strip()
        if len(value)<2:
            raise ValueError("질문을 두 글자 이상 입력해 주세요.")
        return value


class VerifyResponse(BaseModel):
    @computed_field
    @property
    def response_delivery(self) -> dict:
        from app.services.response_delivery import response_delivery
        return response_delivery(self.status,self.answer,self.verdicts,self.answer_coverage)

    @computed_field
    @property
    def pipeline_version(self) -> str | None:
        # An old saved run must never inherit the current server version.
        return self.answer_coverage.get('pipeline_version')

    @computed_field
    @property
    def answer_version(self) -> str:
        from app.services.review_versions import answer_version
        return answer_version(self.answer)

    thread_id: str
    question: str = ""
    status: Literal["completed", "needs_review", "no_claims", "abstained"]
    answer: str
    iteration: int
    initial_answer: str = ""
    revision_history: list[dict] = Field(default_factory=list)
    stop_reason: str = ""
    answer_coverage: dict = Field(default_factory=dict)
    question_evidence: list[Evidence] = Field(default_factory=list)
    source_verdicts: list[SourceVerdict] = Field(default_factory=list)
    verdicts: list[ClaimVerdict]
    persisted: bool = False
    persistence: dict = Field(default_factory=dict)
    engine: str = "NLI"

    @computed_field
    @property
    def completion_kind(self) -> str:
        from app.services.verdict_provenance import completion_kind
        return completion_kind(self.status, self.verdicts, self.answer_coverage)


class VerificationJobError(BaseModel):
    code: str
    message: str


class VerificationJobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "running", "succeeded", "failed", "interrupted"]
    pipeline_version: str
    created_at: str
    updated_at: str
    reused: bool = False
    result: VerifyResponse | None = None
    error: VerificationJobError | None = None


class ReviewDecision(BaseModel):
    claim_id: str
    label: VerdictLabel
    comment: str = ""


class ReviewRequest(BaseModel):
    decisions: list[ReviewDecision] = Field(min_length=1)
    expected_answer_version: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


class PersistRequest(BaseModel):
    expected_answer_version: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


class DocumentResponse(BaseModel):
    id: str
    name: str
    characters: int
    text: str
