import json
import hashlib
import logging
from contextlib import contextmanager
from threading import Lock
import time
from typing import Any

from app.config import settings
from app.services.verdict_provenance import annotate_verdicts


SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS verification_runs (
      id UUID PRIMARY KEY,
      question TEXT NOT NULL,
      answer TEXT NOT NULL,
      status VARCHAR(30) NOT NULL,
      iteration INTEGER NOT NULL DEFAULT 0,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS claim_verdicts (
      id UUID PRIMARY KEY,
      run_id UUID NOT NULL REFERENCES verification_runs(id) ON DELETE CASCADE,
      claim TEXT NOT NULL,
      label VARCHAR(20) NOT NULL,
      confidence DOUBLE PRECISION NOT NULL,
      evidence JSONB,
      probabilities JSONB NOT NULL,
      retrieval_score DOUBLE PRECISION NOT NULL DEFAULT 0,
      verification_method VARCHAR(30) NOT NULL DEFAULT 'nli',
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    ALTER TABLE claim_verdicts
      ADD COLUMN IF NOT EXISTS retrieval_score DOUBLE PRECISION NOT NULL DEFAULT 0
    """,
    """
    ALTER TABLE claim_verdicts
      ADD COLUMN IF NOT EXISTS verification_method VARCHAR(30) NOT NULL DEFAULT 'nli'
    """,
    """
    CREATE TABLE IF NOT EXISTS human_reviews (
      id BIGSERIAL PRIMARY KEY,
      run_id UUID NOT NULL REFERENCES verification_runs(id) ON DELETE CASCADE,
      claim_id UUID NOT NULL,
      human_label VARCHAR(20) NOT NULL,
      comment TEXT NOT NULL DEFAULT '',
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_verdicts (
      id UUID PRIMARY KEY,
      run_id UUID NOT NULL REFERENCES verification_runs(id) ON DELETE CASCADE,
      evidence_id UUID NOT NULL,
      claim TEXT NOT NULL,
      label VARCHAR(20) NOT NULL,
      confidence DOUBLE PRECISION NOT NULL,
      external_evidence JSONB,
      external_evidence_items JSONB NOT NULL DEFAULT '[]'::jsonb,
      probabilities JSONB NOT NULL,
      explanation TEXT NOT NULL,
      search_status VARCHAR(20) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    ALTER TABLE source_verdicts
      ADD COLUMN IF NOT EXISTS external_evidence_items JSONB NOT NULL DEFAULT '[]'::jsonb
    """,
    "ALTER TABLE claim_verdicts ADD COLUMN IF NOT EXISTS explanation TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE claim_verdicts ADD COLUMN IF NOT EXISTS human_reviewed BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS initial_answer TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS revision_history JSONB NOT NULL DEFAULT '[]'::jsonb",
    "ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS stop_reason TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS answer_coverage JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS question_evidence JSONB NOT NULL DEFAULT '[]'::jsonb",
    "ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS result_fingerprint CHAR(64)",
    "CREATE INDEX IF NOT EXISTS verification_runs_created_idx ON verification_runs (created_at DESC, id)",
    "CREATE INDEX IF NOT EXISTS claim_verdicts_run_idx ON claim_verdicts (run_id)",
    "CREATE INDEX IF NOT EXISTS source_verdicts_run_idx ON source_verdicts (run_id)",
    "CREATE INDEX IF NOT EXISTS human_reviews_run_idx ON human_reviews (run_id)",
]


logger = logging.getLogger(__name__)


class SavedRunConflict(ValueError):
    """An existing run is authoritative and must not be overwritten by a retry."""


def _error_category(error: Exception) -> tuple[str, bool]:
    """Never expose exception text, SQL, connection strings or parameter values."""
    import psycopg
    from psycopg.errors import DeadlockDetected, LockNotAvailable, SerializationFailure

    if isinstance(error, SavedRunConflict):
        return "saved_run_conflict", False
    if isinstance(error, (SerializationFailure, DeadlockDetected, LockNotAvailable)):
        return "transaction_retryable", True
    if isinstance(error, (psycopg.OperationalError, psycopg.InterfaceError)):
        code = getattr(error, "sqlstate", None)
        if code and not code.startswith("08") and code not in {"53300", "53400", "57P01", "57P02", "57P03"}:
            return "database_operation_failed", False
        return "connection_error", True
    if isinstance(error, psycopg.IntegrityError):
        return "integrity_error", False
    if isinstance(error, psycopg.ProgrammingError):
        return "schema_or_query_error", False
    if isinstance(error, (psycopg.DataError, ValueError, TypeError, KeyError)):
        return "invalid_record", False
    return "database_operation_failed", False


def _run_snapshot(state: dict[str, Any]) -> tuple[dict, str]:
    """Freeze the complete original result for same-ID, insert-only retries."""
    values = {"thread_id": state["thread_id"], "question": state["question"],
        "answer": state.get("answer", ""), "status": state.get("status", "needs_review"),
        "iteration": state.get("iteration", 0), "initial_answer": state.get("initial_answer", ""),
        "revision_history": state.get("revision_history", []), "stop_reason": state.get("stop_reason", ""),
        "answer_coverage": state.get("answer_coverage", {}), "question_evidence": state.get("question_evidence", []),
        "verdicts": state.get("verdicts", []), "source_verdicts": state.get("source_verdicts", [])}
    serialized = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return json.loads(serialized), hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class Repository:
    def __init__(self) -> None:
        # This flag is an explicit operator switch, never an error latch.
        self.enabled = True
        self._schema_ready = False
        self._schema_lock = Lock()
        self._status_lock = Lock()
        self._availability = "unknown"
        self._last_error: dict[str, Any] | None = None

    def _connect(self):
        import psycopg

        return psycopg.connect(settings.database_url, connect_timeout=5,
            options="-c statement_timeout=10000 -c lock_timeout=3000")

    def status(self) -> dict[str, Any]:
        """Last observed SQL state, not proof of the next operation's success."""
        with self._status_lock:
            return {"enabled": self.enabled,
                "availability": self._availability if self.enabled else "disabled",
                "schema_ready": self._schema_ready,
                "last_error": dict(self._last_error) if self._last_error else None}

    def _record_success(self) -> None:
        with self._status_lock:
            self._availability = "available"
            self._last_error = None

    def _record_error(self, operation: str, error: Exception) -> bool:
        kind, retryable = _error_category(error)
        with self._status_lock:
            # A bad record/conflicting retry says nothing about connectivity.
            if kind not in {"saved_run_conflict", "invalid_record", "integrity_error"}:
                self._availability = "unavailable"
            self._last_error = {"operation": operation, "kind": kind, "retryable": retryable}
        logger.warning("SQL operation failed operation=%s kind=%s retryable=%s", operation, kind, retryable)
        return retryable

    def _ensure_schema(self) -> None:
        if not self.enabled:
            raise ConnectionError("SQL disabled")
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            # Mark ready only after a successful transaction commit. A failed
            # startup is retried lazily by the next explicit SQL operation.
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    for statement in SCHEMA_STATEMENTS:
                        cursor.execute(statement)
            self._schema_ready = True

    def initialize(self) -> bool:
        if not self.enabled:
            return False
        try:
            self._ensure_schema()
            self._record_success()
            return True
        except Exception as error:
            self._record_error("initialize", error)
            return False

    def probe(self) -> dict[str, Any]:
        """An explicit bounded connection probe; no model/provider calls."""
        if not self.enabled:
            return self.status()
        try:
            with self._read_connection("probe") as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
        except Exception:
            pass  # _read_connection records only redacted diagnostics.
        return self.status()

    def save_run(self, state: dict[str, Any]) -> bool:
        if not self.enabled:
            return False
        try:
            snapshot, fingerprint = _run_snapshot(state)
        except Exception as error:
            self._record_error("save_run", error)
            return False
        for attempt in range(2):
            try:
                self._ensure_schema()
                self._insert_run(snapshot, fingerprint)
                self._record_success()
                return True
            except Exception as error:
                retryable = self._record_error("save_run", error)
                if not retryable or attempt == 1:
                    return False
                time.sleep(0.1)
        return False

    def _insert_run(self, state: dict[str, Any], fingerprint: str) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO verification_runs
                    (id, question, answer, status, iteration, result_fingerprint)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    RETURNING id
                    """,
                    (
                        state["thread_id"],
                        state["question"],
                        state.get("answer", ""),
                        state.get("status", "needs_review"),
                        state.get("iteration", 0),
                        fingerprint,
                    ),
                )
                if cursor.fetchone() is None:
                    cursor.execute("SELECT result_fingerprint FROM verification_runs WHERE id=%s FOR UPDATE",
                        (state["thread_id"],))
                    existing = cursor.fetchone()
                    if existing is not None and existing[0] == fingerprint:
                        # Covers a lost commit acknowledgement. Never rewrite
                        # committed claims, revision history or human reviews.
                        return
                    raise SavedRunConflict("Stored result differs; reload the saved run")
                cursor.execute(
                    "UPDATE verification_runs SET initial_answer=%s, revision_history=%s::jsonb, stop_reason=%s, answer_coverage=%s::jsonb, question_evidence=%s::jsonb WHERE id=%s",
                    (state.get("initial_answer", ""), json.dumps(state.get("revision_history", []), ensure_ascii=False),
                     state.get("stop_reason", ""), json.dumps(state.get("answer_coverage", {}), ensure_ascii=False),
                     json.dumps(state.get("question_evidence", []), ensure_ascii=False), state["thread_id"]),
                )
                for verdict in state.get("source_verdicts", []):
                    cursor.execute(
                        """
                        INSERT INTO source_verdicts
                        (id, run_id, evidence_id, claim, label, confidence,
                         external_evidence, external_evidence_items,
                         probabilities, explanation, search_status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb,
                                %s::jsonb, %s::jsonb, %s, %s)
                        """,
                        (
                            verdict["id"],
                            state["thread_id"],
                            verdict["evidence_id"],
                            verdict["claim"],
                            verdict["label"],
                            verdict["confidence"],
                            json.dumps(
                                verdict.get("external_evidence"),
                                ensure_ascii=False,
                            ),
                            json.dumps(
                                verdict.get("external_evidence_items", []),
                                ensure_ascii=False,
                            ),
                            json.dumps(
                                verdict.get("probabilities", {}),
                                ensure_ascii=False,
                            ),
                            verdict["explanation"],
                            verdict["search_status"],
                        ),
                    )
                for verdict in state.get("verdicts", []):
                    cursor.execute(
                        """
                        INSERT INTO claim_verdicts
                        (id, run_id, claim, label, confidence, evidence,
                         probabilities, retrieval_score, verification_method, explanation, human_reviewed)
                        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                        """,
                        (
                            verdict["id"],
                            state["thread_id"],
                            verdict["claim"],
                            verdict["label"],
                            verdict["confidence"],
                            json.dumps(verdict.get("evidence"), ensure_ascii=False),
                            json.dumps(
                                verdict.get("probabilities", {}),
                                ensure_ascii=False,
                            ),
                            verdict.get("retrieval_score", 0),
                            verdict.get("verification_method", "nli"),
                            verdict.get("explanation", ""),
                            verdict.get("human_reviewed", False),
                        ),
                    )

    def save_reviews(self, run_id: str, decisions: list[dict[str, Any]]) -> bool:
        if not self.enabled:
            return False
        try:
            with self._read_connection("save_reviews") as connection:
                with connection.cursor() as cursor:
                    for decision in decisions:
                        cursor.execute(
                            """
                            INSERT INTO human_reviews
                            (run_id, claim_id, human_label, comment)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (
                                run_id,
                                decision["claim_id"],
                                decision["label"],
                                decision.get("comment", ""),
                            ),
                        )
            return True
        except Exception:
            # Review inserts are deliberately not retried after an ambiguous
            # commit. The caller must reload the authoritative saved result.
            return False

    @contextmanager
    def _read_connection(self, operation: str = "read"):
        if not self.enabled:
            raise ConnectionError("SQL disabled")
        try:
            self._ensure_schema()
            with self._connect() as connection:
                yield connection
        except Exception as error:
            self._record_error(operation, error)
            raise
        else:
            self._record_success()

    def review_saved_run(self, run_id, decisions, expected_version=None):
        """DB is authoritative: lock/check/update/review log in one transaction.

        Does not resume generation; works after an in-memory graph is lost.
        Duplicate concurrent submissions cannot both commit.
        """
        from psycopg.rows import dict_row
        from app.services.review_versions import review_version
        with self._read_connection("review_saved_run") as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM verification_runs WHERE id=%s FOR UPDATE', (run_id,))
            state = cur.fetchone()
            if state is None:
                return None
            cur.execute('SELECT * FROM claim_verdicts WHERE run_id=%s ORDER BY created_at,id', (run_id,))
            claims = cur.fetchall()
            cur.execute('SELECT * FROM source_verdicts WHERE run_id=%s ORDER BY created_at,id', (run_id,))
            state['source_verdicts'] = cur.fetchall()
            # Recover richer original verdict metadata from the version log;
            # older tables need not be rewritten or destructively migrated.
            snapshots = {str(v['id']): v for step in state.get('revision_history', [])
                         for v in step.get('verdicts', [])}
            state['verdicts'] = [{**snapshots.get(str(v['id']), {}), **v} for v in claims]
            state['thread_id'] = str(state['id'])
            state = json.loads(json.dumps(state, default=str))
            reviewed = review_version(state, decisions, expected_version)
            cur.execute('UPDATE verification_runs SET status=%s, revision_history=%s::jsonb, stop_reason=%s WHERE id=%s',
                ('completed', json.dumps(reviewed['revision_history'],ensure_ascii=False), reviewed['stop_reason'],run_id))
            for decision in decisions:
                cur.execute('UPDATE claim_verdicts SET label=%s,human_reviewed=TRUE WHERE run_id=%s AND id=%s',
                    (decision['label'],run_id,decision['claim_id']))
                cur.execute('INSERT INTO human_reviews (run_id,claim_id,human_label,comment) VALUES (%s,%s,%s,%s)',
                    (run_id,decision['claim_id'],decision['label'],decision.get('comment','')))
            return reviewed

    def list_runs(self, *, limit=20, offset=0, status=None, query=""):
        from psycopg.rows import dict_row

        # A literal substring search, not a user-provided SQL or LIKE expression.
        filters, params = ["TRUE"], []
        if status:
            filters.append("r.status = %s")
            params.append(status)
        if query:
            filters.append("strpos(lower(r.question), lower(%s)) > 0")
            params.append(query)
        where = " AND ".join(filters)
        with self._read_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cur.execute(f"SELECT count(*) AS total FROM verification_runs r WHERE {where}", params)
            total = cur.fetchone()["total"]
            cur.execute(f"""
                SELECT r.id, r.question, r.status, r.iteration, r.created_at,
                  (SELECT count(*) FROM claim_verdicts c WHERE c.run_id=r.id) AS claim_count,
                  (SELECT count(*) FROM source_verdicts s WHERE s.run_id=r.id) AS source_count,
                  (SELECT count(*) FROM human_reviews h WHERE h.run_id=r.id) AS review_count
                FROM verification_runs r WHERE {where}
                ORDER BY r.created_at DESC, r.id DESC LIMIT %s OFFSET %s
            """, [*params, limit, offset])
            return {"items": cur.fetchall(), "total": total, "limit": limit, "offset": offset}

    def get_run(self, run_id):
        from psycopg.rows import dict_row

        with self._read_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cur.execute("SELECT * FROM verification_runs WHERE id=%s", (run_id,))
            run = cur.fetchone()
            if run is None:
                return None
            cur.execute("SELECT * FROM claim_verdicts WHERE run_id=%s ORDER BY created_at, id", (run_id,))
            run["verdicts"] = cur.fetchall()
            cur.execute("SELECT * FROM source_verdicts WHERE run_id=%s ORDER BY created_at, id", (run_id,))
            run["source_verdicts"] = cur.fetchall()
            cur.execute("SELECT * FROM human_reviews WHERE run_id=%s ORDER BY created_at, id", (run_id,))
            run["reviews"] = cur.fetchall()
            return annotate_verdicts(run)

    def get_report(self, days=None):
        from psycopg.rows import dict_row

        with self._read_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cur.execute("""
                SELECT count(*) AS total_runs,
                  count(*) FILTER (WHERE status='completed') AS completed,
                  count(*) FILTER (WHERE status='completed'
                    AND EXISTS (SELECT 1 FROM claim_verdicts c WHERE c.run_id=r.id)
                    AND NOT EXISTS (SELECT 1 FROM human_reviews h WHERE h.run_id=r.id)
                    AND NOT EXISTS (SELECT 1 FROM claim_verdicts c WHERE c.run_id=r.id AND c.human_reviewed)
                    AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(
                      CASE WHEN jsonb_typeof(r.revision_history)='array' THEN r.revision_history ELSE '[]'::jsonb END) s
                      WHERE s->>'answer'=r.answer AND (s->>'phase'='human_review' OR s#>>'{decision,action}'='human_review_completed'))
                    AND coalesce(answer_coverage #>> '{web_corroboration,requires_human_review}','false')<>'true') AS auto_completed,
                  count(*) FILTER (WHERE status='completed' AND (
                    EXISTS (SELECT 1 FROM human_reviews h WHERE h.run_id=r.id) OR
                    EXISTS (SELECT 1 FROM claim_verdicts c WHERE c.run_id=r.id AND c.human_reviewed) OR
                    EXISTS (SELECT 1 FROM jsonb_array_elements(
                      CASE WHEN jsonb_typeof(r.revision_history)='array' THEN r.revision_history ELSE '[]'::jsonb END) s
                      WHERE s->>'answer'=r.answer AND (s->>'phase'='human_review' OR s#>>'{decision,action}'='human_review_completed')))) AS human_completed,
                  count(*) FILTER (WHERE status='needs_review') AS needs_review,
                  count(*) FILTER (WHERE status='needs_review' AND
                    answer_coverage #>> '{web_corroboration,requires_human_review}'='true') AS crosschecked_review_runs,
                  count(*) FILTER (WHERE status='no_claims') AS no_claims,
                  count(*) FILTER (WHERE status='abstained') AS abstained,
                  count(*) FILTER (WHERE status IN ('completed','needs_review') AND
                    EXISTS (SELECT 1 FROM claim_verdicts v WHERE v.run_id=r.id)) AS fact_answer_runs,
                  count(*) FILTER (WHERE status='no_claims' AND
                    NOT EXISTS (SELECT 1 FROM claim_verdicts v WHERE v.run_id=r.id) AND
                    answer_coverage #>> '{reference_explanation,status}'='unverified' AND
                    answer_coverage #>> '{reference_explanation,origin}'='llm_prior_knowledge' AND
                    answer_coverage #>> '{reference_explanation,included_in_verification}'='false' AND
                    answer_coverage #>> '{reference_explanation,usable_as_evidence}'='false' AND
                    length(trim(coalesce(answer_coverage #>> '{reference_explanation,text}','')))>0) AS draft_only_runs,
                  coalesce(avg(iteration),0) AS average_iterations,
                  count(*) FILTER (WHERE EXISTS (SELECT 1 FROM human_reviews h WHERE h.run_id=r.id)) AS reviewed_runs
                FROM verification_runs r WHERE (%s::integer IS NULL OR r.created_at >= now() - %s * interval '1 day')
            """, (days, days))
            report = dict(cur.fetchone())
            report['response_available_runs']=report.get('fact_answer_runs',0)+report.get('draft_only_runs',0)
            report['delivery_metrics_note']='초안 포함 응답 제공 수는 검증 답변 생성 수·자동 검증 완료 수·사실 정확도와 다릅니다.'
            # Separate aggregates avoid multiplying claims by source/review joins.
            for table, key, column in [("claim_verdicts", "answer_labels", "label"),
                                       ("source_verdicts", "document_labels", "label"),
                                       ("human_reviews", "review_labels", "human_label")]:
                cur.execute(f"""SELECT v.{column} AS label, count(*) AS count FROM {table} v
                    JOIN verification_runs r ON r.id=v.run_id
                    WHERE (%s::integer IS NULL OR r.created_at >= now() - %s * interval '1 day')
                    GROUP BY v.{column}""", (days, days))
                report[key] = {label: 0 for label in ("supported", "refuted", "neutral")}
                report[key].update({row["label"]: row["count"] for row in cur.fetchall()})
            report["days"] = days
            # This legacy aggregate is intentionally the final effective label,
            # not an immutable model prediction or human–NLI agreement metric.
            report['effective_answer_labels'] = dict(report['answer_labels'])
            report['answer_labels_note'] = '현재 유효 판정 분포: 사람 검수가 반영된 label을 포함하며 원래 자동 판정 분포나 NLI 정확도가 아닙니다.'
            return report
