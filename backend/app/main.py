from contextlib import asynccontextmanager
import io
import os
import uuid

from fastapi import FastAPI, File, HTTPException, UploadFile, Query, Header
from typing import Literal
from fastapi.middleware.cors import CORSMiddleware
from pypdf import PdfReader

from app.config import settings
from app.version import PIPELINE_VERSION
from app.services.publisher_registry import policy_summary
from app.graph import VerificationGraph
from app.repository import Repository
from app.services.pending_persistence import PendingRunStore
from app.services.review_versions import answer_version
from app.services.verdict_provenance import annotate_verdicts
from app.services.verification_jobs import (
    VerificationJobStore, VerificationJobManager, JobConflict, JobQueueFull,
    public_job, request_fingerprint,
)
from app.schemas import (
    ClaimVerdict,
    DocumentResponse,
    ReviewRequest,
    PersistRequest,
    SourceVerdict,
    VerifyRequest,
    VerifyResponse,
    VerificationJobResponse,
)


documents: dict[str, dict[str, str]] = {}
repository = Repository()
pending_runs = PendingRunStore()
verification_graph: VerificationGraph | None = None
job_manager: VerificationJobManager | None = None


def _safe_pipeline_error(error: Exception) -> str:
    message = str(error) or error.__class__.__name__
    for secret in (settings.gemini_api_key, settings.openai_api_key, settings.tavily_api_key):
        if secret:
            message = message.replace(secret, "[API_KEY_REDACTED]")
    return f"{error.__class__.__name__}: {message}"[:1200]


@asynccontextmanager
async def lifespan(_: FastAPI):
    global verification_graph, job_manager
    repository.initialize()
    verification_graph = VerificationGraph()
    if os.getenv("VERIFICATION_JOBS_ENABLED", "true").lower() == "true":
        job_manager = VerificationJobManager(
            VerificationJobStore(repository._connect), _run_verification,
            PIPELINE_VERSION, safe_error=_safe_job_error)
        job_manager.start()
    try:
        yield
    finally:
        stopped = job_manager.stop() if job_manager is not None else True
        job_manager = None
        # Do not close shared model resources underneath an in-flight thread.
        # A normal process exit terminates the daemon after marking interruption.
        if stopped:
            verification_graph.close()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="LangGraph + NLI + Human-in-the-Loop 기반 근거 검증 API",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    from app.services.tavily_search import provider_status
    if settings.gemini_api_key and settings.llm_provider in {"auto", "gemini"}:
        llm_mode = f"gemini:{settings.gemini_model}"
    elif settings.openai_api_key and settings.llm_provider in {"auto", "openai"}:
        llm_mode = f"openai:{settings.llm_model}"
    else:
        llm_mode = "extractive-demo"
    sql_status = repository.probe()
    return {
        "status": "ok",
        "pipeline_version": PIPELINE_VERSION,
        "source_policy": policy_summary(),
        "retrieval_profile": "legacy_specialized" if settings.specialized_reference_enabled else "general",
        "nli_mode": settings.nli_mode,
        "nli_auto_support_min_confidence": max(.75, min(1., settings.nli_auto_support_min_confidence)),
        "question_search_top_k_per_source": max(1, min(3, settings.question_search_top_k_per_source)),
        "nli_model": settings.nli_model,
        "llm_mode": llm_mode,
        "sql": sql_status['availability'] == 'available',
        "sql_status": sql_status,
        "external_sources": [s.strip() for s in settings.external_sources.split(",") if s.strip()],
        "web_search": {"provider": "tavily", "configured": bool(settings.tavily_api_key),
            "policy": "broad-priority-v1",
            "enabled": settings.tavily_enabled, "depth": settings.tavily_search_depth,
            'last_observed_status':provider_status(),
            "max_pages": max(1, min(settings.tavily_max_pages, 3))},
    }


@app.post("/documents", response_model=DocumentResponse)
async def upload_document(file: UploadFile = File(...)):
    raw = await file.read(10_000_001)
    if len(raw) > 10_000_000:
        raise HTTPException(413, "문서는 10MB 이하여야 합니다.")
    name = file.filename or "document"
    if name.lower().endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(raw))
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as error:
            raise HTTPException(422, "PDF를 읽을 수 없습니다. 손상되었거나 암호화된 파일인지 확인해 주세요.") from error
    elif name.lower().endswith((".txt", ".md")):
        text = raw.decode("utf-8", errors="replace")
    else:
        raise HTTPException(415, "PDF, TXT, Markdown 파일만 지원합니다.")
    if not text.strip():
        raise HTTPException(422, "추출할 텍스트가 없습니다. 스캔 PDF는 OCR 처리 후 업로드해 주세요.")
    if len(text) > 2_000_000:
        raise HTTPException(413, "추출한 텍스트는 200만 자 이하여야 합니다.")
    document_id = str(uuid.uuid4())
    documents[document_id] = {"name": name, "text": text}
    return DocumentResponse(id=document_id, name=name, characters=len(text), text=text)


@app.get("/history")
def history(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
            status: Literal["completed", "needs_review", "no_claims", "abstained"] | None = None,
            q: str = Query("", max_length=200)):
    try:
        return repository.list_runs(limit=limit, offset=offset, status=status, query=q.strip())
    except Exception as error:
        raise HTTPException(503, "검증 기록 DB에 연결하지 못했습니다.") from error


@app.get("/history/{run_id}")
def history_detail(run_id: uuid.UUID):
    try:
        result = repository.get_run(run_id)
    except Exception as error:
        raise HTTPException(503, "검증 기록 DB에 연결하지 못했습니다.") from error
    if result is None:
        raise HTTPException(404, "저장된 검증 기록을 찾을 수 없습니다.")
    from app.services.evidence_pipeline import attach_evidence_pipeline
    return attach_evidence_pipeline(result,require_record=True)


@app.get("/reports")
def reports(days: int | None = Query(None, ge=1, le=3650)):
    try:
        return repository.get_report(days)
    except Exception as error:
        raise HTTPException(503, "리포트 DB에 연결하지 못했습니다.") from error


@app.post("/verify", response_model=VerifyResponse)
def verify(request: VerifyRequest):
    """Legacy synchronous endpoint; new browser clients use durable jobs."""
    return _run_verification(_verification_input(request), str(uuid.uuid4()))


def _verification_input(request: VerifyRequest):
    if request.document_id:
        document = documents.get(request.document_id)
        if not document:
            raise HTTPException(404, "업로드한 문서를 찾을 수 없습니다.")
        document_text = document["text"]
        document_name = document["name"]
    else:
        document_text = request.document_text or ""
        document_name = request.document_name
    if not document_text.strip():
        document_text = ""
        document_name = "질문 기반 외부 근거 검증"

    return {"question": request.question, "document_text": document_text,
            "document_name": document_name}


def _run_verification(input_payload: dict, thread_id: str):
    try:
        state = verification_graph.invoke(
            {
                "thread_id": thread_id,
                **input_payload,
            }
        )
    except Exception as error:
        raise HTTPException(
            502,
            f"검증 파이프라인 실행 실패: {_safe_pipeline_error(error)}",
        ) from error
    state["thread_id"] = thread_id
    state["question"] = input_payload["question"]
    state = annotate_verdicts(state)
    persisted = repository.save_run(state)
    retained = False
    if persisted:
        pending_runs.discard(thread_id)
    elif repository.enabled:
        # invoke() attaches final draft metadata AFTER its graph checkpoint.
        # Retain the exact returned state rather than reconstructing/regenerating
        # an incomplete checkpoint when the user retries SQL persistence.
        retained = pending_runs.put(state)
    return VerifyResponse(
        thread_id=thread_id,
        question=input_payload["question"],
        status=state["status"],
        answer=state["answer"],
        iteration=state.get("iteration", 0),
        initial_answer=state.get("initial_answer", ""),
        revision_history=state.get("revision_history", []),
        stop_reason=state.get("stop_reason", ""),
        answer_coverage=state.get("answer_coverage", {}),
        question_evidence=state.get("question_evidence", []),
        source_verdicts=[
            SourceVerdict.model_validate(item)
            for item in state.get("source_verdicts", [])
        ],
        verdicts=[ClaimVerdict.model_validate(item) for item in state["verdicts"]],
        persisted=persisted,
        persistence=_persistence_metadata(persisted, retained=retained),
        engine="기관 원문 수치 대조 · NLI 미실행" if state.get("answer_coverage",{}).get("structured_original_adoption")
            else "mDeBERTa NLI" if settings.nli_mode == "transformers" else "휴리스틱 NLI (테스트)",
    )


def _safe_job_error(error: Exception) -> str:
    if isinstance(error, HTTPException):
        # The shared pipeline wrapper has already redacted provider secrets.
        return str(error.detail)[:1200]
    return _safe_pipeline_error(error)


@app.post("/verification-jobs", response_model=VerificationJobResponse, status_code=202,
          response_model_exclude_none=True)
def submit_verification_job(request: VerifyRequest, idempotency_key: uuid.UUID = Header(alias="Idempotency-Key")):
    if job_manager is None or not repository.enabled:
        raise HTTPException(503, "검증 작업 저장소를 사용할 수 없습니다. 모델은 실행하지 않았습니다.")
    key = str(idempotency_key)
    fingerprint = request_fingerprint(request.model_dump())
    try:
        existing = job_manager.store.get(key)
        if existing is not None:
            if existing["request_fingerprint"] != fingerprint:
                raise JobConflict("같은 작업 ID에 다른 질문이나 문서를 넣을 수 없습니다.")
            return public_job(existing, reused=True)
        if (callable(getattr(repository, "get_run", None))
                and repository.get_run(key) is not None):
            raise JobConflict("이 ID에는 기존 검증 기록이 있습니다. 기록을 조회하고 자동 재실행하지 마세요.")
        # Snapshot uploaded documents before enqueue; later server restarts do
        # not require an in-memory document to execute accepted work.
        payload = _verification_input(request)
        row, reused = job_manager.store.enqueue(key, fingerprint, payload, PIPELINE_VERSION)
    except (JobConflict, JobQueueFull) as error:
        raise HTTPException(409 if isinstance(error, JobConflict) else 429, str(error)) from error
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(503, "작업 등록을 확인하지 못했습니다. 새 작업을 만들지 말고 같은 작업 ID로 상태를 확인해 주세요.") from error
    job_manager.wake()
    return public_job(row, reused=reused)


@app.get("/verification-jobs/{job_id}", response_model=VerificationJobResponse,
         response_model_exclude_none=True)
def verification_job_status(job_id: uuid.UUID):
    if job_manager is None:
        raise HTTPException(503, "검증 작업 저장소를 사용할 수 없습니다.")
    try:
        job_manager.store.interrupt_expired()
        row = job_manager.store.get(str(job_id))
        if row is not None and row["status"] == "interrupted":
            row = _recover_interrupted_job(row)
    except Exception as error:
        raise HTTPException(503, "작업 상태를 확인하지 못했습니다. 같은 작업 ID의 조회만 다시 시도해 주세요.") from error
    if row is None:
        raise HTTPException(404, "등록된 검증 작업을 찾을 수 없습니다.")
    return public_job(row)


def _recover_interrupted_job(row):
    """Recover only an already-saved matching result, never rerun a graph."""
    if not repository.enabled or not callable(getattr(repository, "get_run", None)):
        return row
    state = repository.get_run(row["id"])
    if state is None or state.get("status") not in {"completed", "needs_review", "no_claims", "abstained"}:
        return row
    # Repository.get_run returns the SQL row's `id` (UUID), whereas graph and
    # response snapshots use `thread_id`. Accept either, never conflicting IDs.
    try:
        identities = [str(uuid.UUID(str(state[key]))) for key in ("id", "thread_id")
                      if state.get(key) is not None]
    except (ValueError, TypeError, AttributeError):
        return row
    if (not identities or any(identity != str(row["id"]) for identity in identities)
            or state.get("answer_coverage", {}).get("pipeline_version") != row["pipeline_version"]
            or state.get("question") != row["input_payload"].get("question")):
        return row
    result = _saved_verification_response(str(row["id"]), state,
        engine="저장된 작업 결과 복구 · 모델 재실행 없음")
    job_manager.store.recover_result(row["id"], row["pipeline_version"], result.model_dump(mode="json"))
    return job_manager.store.get(row["id"])


def _persistence_metadata(persisted, *, retained=False, durable=False):
    if persisted:
        return {'status': 'saved', 'retryable': False, 'message': 'DB 저장이 확인되었습니다.'}
    status = repository.status()
    if not status['enabled']:
        return {'status': 'disabled', 'retryable': False,
                'message': 'DB 저장이 비활성화되어 있습니다. 결과 JSON을 백업해 주세요. 같은 질문을 다시 실행하지 마세요.'}
    error = status.get('last_error') or {}
    retryable = bool((retained or durable) and error.get('retryable', True))
    return {'status': 'failed', 'retryable': retryable,
            'message': '답변 생성 결과는 유지되지만 DB 저장은 확인되지 않았습니다. '
                + ('작업 DB에 보관된 같은 최종 결과의 기록 저장만 재시도할 수 있습니다. ' if durable else
                   '서버가 임시 보관한 같은 결과의 DB 저장만 재시도할 수 있습니다. ' if retryable else
                   '결과 JSON을 백업하고 DB 상태를 확인해 주세요. ')
                + '질문 재실행은 API 비용을 다시 발생시킬 수 있습니다.'
                + ('' if durable else ' 임시 보관은 서버 재시작·만료 시 사라집니다.')}


@app.post('/verify/{thread_id}/persist')
def persist_result(thread_id: uuid.UUID, request: PersistRequest):
    """Retry only SQL storage of the exact final response, never model work."""
    key = str(thread_id)
    if not repository.enabled:
        raise HTTPException(503, 'DB 저장이 비활성화되어 있습니다. 모델을 다시 실행하지 말고 결과 JSON을 백업해 주세요.')
    try:
        existing = repository.get_run(thread_id)
    except Exception as error:
        raise HTTPException(503, 'DB 상태를 확인하지 못했습니다. 같은 실행 ID의 저장 재시도만 사용하고 질문은 다시 실행하지 마세요.') from error
    if existing is not None:
        if request.expected_answer_version and request.expected_answer_version != answer_version(existing['answer']):
            raise HTTPException(409, '저장된 답변 버전이 다릅니다. 최신 기록을 다시 확인해 주세요.')
        pending_runs.discard(key)
        return {'thread_id': key, 'persisted': True, 'persistence': _persistence_metadata(True)}
    state = pending_runs.get(key)
    durable = False
    if state is None and job_manager is not None:
        try:
            state = _job_snapshot_for_persistence(key)
            durable = state is not None
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(503, '작업 DB의 최종 결과를 확인하지 못했습니다. 같은 실행 ID의 저장 재시도만 사용해 주세요.') from error
    if state is None:
        raise HTTPException(404, '임시 보관된 최종 결과가 없습니다. 서버 재시작·만료·용량 제한 때문일 수 있습니다. 자동 재실행하지 말고 결과 JSON 백업을 확인해 주세요.')
    if request.expected_answer_version and request.expected_answer_version != answer_version(state['answer']):
        raise HTTPException(409, '답변 버전이 다릅니다. 현재 화면의 결과를 확인해 주세요.')
    if state.get('status') not in {'completed', 'needs_review', 'no_claims', 'abstained'}:
        raise HTTPException(409, '완료된 파이프라인 결과만 저장 재시도할 수 있습니다.')
    if any(v.get('human_reviewed') for v in state.get('verdicts', [])):
        raise HTTPException(409, '사람 검수 결과는 별도 트랜잭션으로 저장해야 합니다. 자동 재제출하지 마세요.')
    persisted = repository.save_run(state)
    if persisted:
        pending_runs.discard(key)
    return {'thread_id': key, 'persisted': persisted,
            'persistence': _persistence_metadata(persisted, retained=not durable, durable=durable)}


def _job_snapshot_for_persistence(key):
    """Read the complete durable HTTP result, never an internal checkpoint."""
    row = job_manager.store.get(key)
    if row is None or row["status"] != "succeeded":
        return None
    result = VerifyResponse.model_validate(row["result"])
    if (result.thread_id != key
            or result.question != row["input_payload"].get("question")
            or result.pipeline_version != row["pipeline_version"]):
        raise HTTPException(409, '보관된 작업 결과의 실행 ID·질문·버전이 일치하지 않습니다. 자동 재실행하지 마세요.')
    full = result.model_dump(mode="json")
    return {field: full[field] for field in (
        "thread_id", "question", "status", "answer", "iteration", "initial_answer",
        "revision_history", "stop_reason", "answer_coverage", "question_evidence",
        "source_verdicts", "verdicts")}


@app.post("/verify/{thread_id}/review", response_model=VerifyResponse)
def review(thread_id: str, request: ReviewRequest):
    if pending_runs.get(thread_id) is not None:
        raise HTTPException(409, '최초 결과의 DB 저장을 먼저 확인해 주세요. DB 저장만 재시도한 뒤 사람 검수를 제출하세요.')
    decisions = [item.model_dump() for item in request.decisions]
    try:
        uuid.UUID(thread_id)
        state = repository.review_saved_run(thread_id, decisions, request.expected_answer_version) if repository.enabled else None
        saved_review = state is not None
        if state is None:
            if request.expected_answer_version is not None:
                state = verification_graph.resume(thread_id, decisions, request.expected_answer_version)
            else:
                state = verification_graph.resume(thread_id, decisions)
    except LookupError as error:
        raise HTTPException(404, "재개할 검증 세션을 찾을 수 없습니다.") from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    except Exception as error:
        raise HTTPException(503, "검수 결과를 저장하지 못했습니다. DB 상태를 확인해 주세요. 자동 재제출하지 마세요.") from error
    persisted = True if saved_review else repository.save_run({**state, "thread_id": thread_id})
    if persisted and not saved_review:
        persisted = repository.save_reviews(thread_id, decisions)
    state = annotate_verdicts(state)
    from app.services.evidence_pipeline import attach_evidence_pipeline
    state=attach_evidence_pipeline(state,require_record=True)
    return VerifyResponse(
        thread_id=thread_id,
        question=state.get("question", ""),
        status="completed",
        answer=state["answer"],
        iteration=state.get("iteration", 0),
        initial_answer=state.get("initial_answer", ""),
        revision_history=state.get("revision_history", []),
        stop_reason="사람 검토 결과를 반영했습니다. 모델 관계 확률과 사람 판정은 별개입니다.",
        answer_coverage=state.get("answer_coverage", {}),
        question_evidence=state.get("question_evidence", []),
        source_verdicts=[
            SourceVerdict.model_validate(item)
            for item in state.get("source_verdicts", [])
        ],
        verdicts=[ClaimVerdict.model_validate(item) for item in state["verdicts"]],
        persisted=persisted,
        persistence=_persistence_metadata(persisted),
        engine="저장된 검수 결과 · 모델 재실행 없음" if saved_review else "mDeBERTa NLI" if settings.nli_mode == "transformers" else "휴리스틱 NLI (테스트)",
    )


@app.get('/verify/{thread_id}', response_model=VerifyResponse)
def restore_review(thread_id: uuid.UUID):
    try:
        state = repository.get_run(thread_id)
    except Exception as error:
        raise HTTPException(503, '저장된 검수 기록을 불러오지 못했습니다.') from error
    if state is None:
        raise HTTPException(404, '저장된 검증을 찾을 수 없습니다.')
    return _saved_verification_response(str(thread_id), state)


def _saved_verification_response(thread_id, state, *, engine="저장된 검증 결과 · 모델 재실행 없음"):
    from app.services.evidence_pipeline import attach_evidence_pipeline
    state = attach_evidence_pipeline(annotate_verdicts(state),require_record=True)
    snapshots={str(v['id']):v for step in state.get('revision_history',[]) for v in step.get('verdicts',[])}
    return VerifyResponse.model_validate({**state, 'thread_id':str(thread_id), 'persisted':True,
        'persistence':_persistence_metadata(True),
        'engine':engine,
        'verdicts': [ClaimVerdict.model_validate({**snapshots.get(str(v['id']),{}),**v,'id':str(v['id'])}) for v in state['verdicts']],
        'source_verdicts':[SourceVerdict.model_validate({**v,'id':str(v['id']),'evidence_id':str(v['evidence_id'])}) for v in state['source_verdicts']]})
