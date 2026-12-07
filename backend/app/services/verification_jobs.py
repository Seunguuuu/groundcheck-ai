"""Durable, at-most-once-dispatched verification jobs.

PostgreSQL registration precedes inference. A lost HTTP response is recovered by
the caller's UUID, not by starting a second graph. Expired running leases become
terminal interrupted jobs: they are NEVER returned to the paid-work queue.
"""
from copy import deepcopy
import hashlib
import json
import logging
from threading import Event, Lock, Thread
import uuid


logger = logging.getLogger(__name__)
JOB_STATUSES = {"queued", "running", "succeeded", "failed", "interrupted"}
TERMINAL_STATUSES = {"succeeded", "failed", "interrupted"}
JOB_SCHEMA_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS verification_jobs_v34 (
        id UUID PRIMARY KEY,
        request_fingerprint CHAR(64) NOT NULL,
        input_payload JSONB NOT NULL,
        pipeline_version TEXT NOT NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'queued'
          CHECK (status IN ('queued','running','succeeded','failed','interrupted')),
        result JSONB,
        error JSONB,
        owner_token UUID,
        lease_expires_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        started_at TIMESTAMPTZ,
        finished_at TIMESTAMPTZ,
        CHECK ((status = 'succeeded') = (result IS NOT NULL))
    )""",
    "CREATE INDEX IF NOT EXISTS verification_jobs_v34_queue_idx ON verification_jobs_v34 (created_at, id) WHERE status = 'queued'",
    "CREATE INDEX IF NOT EXISTS verification_jobs_v34_lease_idx ON verification_jobs_v34 (lease_expires_at) WHERE status = 'running'",
]
_ADMISSION_LOCK = 7033401


class JobConflict(ValueError):
    pass


class JobQueueFull(ValueError):
    pass


def request_fingerprint(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def public_job(row: dict, *, reused=False) -> dict:
    """Never disclose the stored document, fingerprint, lease or owner token."""
    output = {"job_id": str(row["id"]), "status": row["status"],
              "pipeline_version": row["pipeline_version"], "reused": reused}
    for key in ("created_at", "updated_at"):
        value = row.get(key)
        output[key] = value.isoformat() if hasattr(value, "isoformat") else value
    if row["status"] == "succeeded":
        output["result"] = deepcopy(row["result"])
    if row["status"] in {"failed", "interrupted"}:
        output["error"] = deepcopy(row.get("error") or {
            "code": "interrupted", "message": "작업 완료 여부를 확인할 수 없습니다. 자동 재실행하지 않습니다."})
    return output


class VerificationJobStore:
    """Small PostgreSQL queue; no inference and no automatic job replay.

    Claim admission is globally serialized and permits one live lease across
    workers. A permanently hung provider may outlive an expired lease, but that
    job ID is never claimed again. Terminal rows are retained for deduplication.
    """
    def __init__(self, connection_factory, *, max_pending=64, lease_seconds=90):
        self._connect = connection_factory
        self.max_pending = max_pending
        self.lease_seconds = lease_seconds
        self._schema_lock = Lock()
        self._initialized = False

    def initialize(self):
        if self._initialized:
            return
        with self._schema_lock:
            if self._initialized:
                return
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    for statement in JOB_SCHEMA_STATEMENTS:
                        cursor.execute(statement)
            self._initialized = True

    def get(self, job_id):
        from psycopg.rows import dict_row
        self.initialize()
        with self._connect() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute("SELECT * FROM verification_jobs_v34 WHERE id = %s", (str(job_id),))
                return cursor.fetchone()

    def enqueue(self, job_id, fingerprint, payload, pipeline_version):
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb
        self.initialize()
        with self._connect() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", (_ADMISSION_LOCK,))
                cursor.execute("SELECT * FROM verification_jobs_v34 WHERE id = %s FOR UPDATE", (str(job_id),))
                existing = cursor.fetchone()
                if existing:
                    if existing["request_fingerprint"] != fingerprint:
                        raise JobConflict("같은 작업 ID에 다른 질문이나 문서를 넣을 수 없습니다.")
                    return existing, True
                cursor.execute("SELECT COUNT(*) AS count FROM verification_jobs_v34 WHERE status IN ('queued','running')")
                if cursor.fetchone()["count"] >= self.max_pending:
                    raise JobQueueFull("검증 대기열이 가득 찼습니다. 기존 작업 상태를 먼저 확인해 주세요.")
                cursor.execute("""INSERT INTO verification_jobs_v34
                    (id, request_fingerprint, input_payload, pipeline_version)
                    VALUES (%s,%s,%s,%s) RETURNING *""",
                    (str(job_id), fingerprint, Jsonb(payload), pipeline_version))
                return cursor.fetchone(), False

    def interrupt_expired(self):
        from psycopg.types.json import Jsonb
        self.initialize()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("""UPDATE verification_jobs_v34 SET status='interrupted',
                    error=%s, updated_at=NOW(), finished_at=NOW()
                    WHERE status='running' AND lease_expires_at <= NOW()""", (Jsonb({
                    "code": "worker_interrupted", "message": "서버 작업 연결이 끊겼습니다. 중복 과금을 막기 위해 자동 재실행하지 않습니다. 저장된 기록을 확인해 주세요."}),))
                return cursor.rowcount

    def claim(self, pipeline_version):
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb
        self.initialize()
        with self._connect() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", (_ADMISSION_LOCK,))
                # Queued old-code work must not execute under different code.
                cursor.execute("""UPDATE verification_jobs_v34 SET status='interrupted',
                    error=%s, updated_at=NOW(), finished_at=NOW()
                    WHERE status='queued' AND pipeline_version <> %s""", (Jsonb({
                    "code": "pipeline_changed", "message": "대기 중 서버 버전이 변경되어 실행을 중단했습니다. 자동 재실행하지 않습니다."}), pipeline_version))
                cursor.execute("SELECT 1 FROM verification_jobs_v34 WHERE status='running' LIMIT 1")
                if cursor.fetchone():
                    return None
                cursor.execute("""SELECT id FROM verification_jobs_v34 WHERE status='queued'
                    AND pipeline_version=%s ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1""", (pipeline_version,))
                selected = cursor.fetchone()
                if not selected:
                    return None
                owner = str(uuid.uuid4())
                cursor.execute("""UPDATE verification_jobs_v34 SET status='running',
                    owner_token=%s, lease_expires_at=NOW()+(%s * INTERVAL '1 second'),
                    started_at=NOW(), updated_at=NOW() WHERE id=%s AND status='queued' RETURNING *""",
                    (owner, self.lease_seconds, selected["id"]))
                return cursor.fetchone()

    def heartbeat(self, job_id, owner):
        self.initialize()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("""UPDATE verification_jobs_v34
                    SET lease_expires_at=NOW()+(%s * INTERVAL '1 second'),updated_at=NOW()
                    WHERE id=%s AND owner_token=%s AND status='running'""",
                    (self.lease_seconds, str(job_id), str(owner)))
                return cursor.rowcount == 1

    def finish(self, job_id, owner, *, result=None, error=None):
        from psycopg.types.json import Jsonb
        if (result is None) == (error is None):
            raise ValueError("Exactly one job outcome is required")
        self.initialize()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("""UPDATE verification_jobs_v34 SET status=%s,result=%s,error=%s,
                    lease_expires_at=NULL,updated_at=NOW(),finished_at=NOW()
                    WHERE id=%s AND owner_token=%s AND status IN ('running','interrupted')""",
                    ("succeeded" if result is not None else "failed",
                     Jsonb(result) if result is not None else None,
                     Jsonb(error) if error is not None else None, str(job_id), str(owner)))
                return cursor.rowcount == 1

    def interrupt_owner(self, job_id, owner):
        from psycopg.types.json import Jsonb
        self.initialize()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("""UPDATE verification_jobs_v34 SET status='interrupted',error=%s,
                    updated_at=NOW(),finished_at=NOW(),lease_expires_at=NULL
                    WHERE id=%s AND owner_token=%s AND status='running'""", (Jsonb({
                    "code": "server_stopped", "message": "서버 종료로 작업이 중단되었습니다. 자동 재실행하지 않습니다. 저장된 기록을 확인해 주세요."}), str(job_id), str(owner)))
                return cursor.rowcount == 1

    def recover_result(self, job_id, pipeline_version, result):
        """Attach a matching durable run after a worker died before finalizing.

        The caller validates the saved run and version. SQL may only promote an
        interrupted row; it cannot replace queued/running/finished work.
        """
        from psycopg.types.json import Jsonb
        self.initialize()
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("""UPDATE verification_jobs_v34 SET status='succeeded',result=%s,
                    error=NULL,lease_expires_at=NULL,updated_at=NOW(),finished_at=NOW()
                    WHERE id=%s AND pipeline_version=%s AND status='interrupted' AND result IS NULL""",
                    (Jsonb(result), str(job_id), pipeline_version))
                return cursor.rowcount == 1


class VerificationJobManager:
    """One daemon worker; HTTP disconnects do not cancel accepted work.

    Only durable queued claims invoke execute(). SQL finalization failure keeps
    one completed outcome in memory and retries STORAGE, never model execution.
    A process crash can lose that memory; the durable job then becomes
    interrupted, rather than silently replaying a potentially charged request.
    """
    def __init__(self, store, execute, pipeline_version, *, safe_error=None,
                 poll_seconds=1, heartbeat_seconds=15):
        self.store = store
        self.execute = execute
        self.pipeline_version = pipeline_version
        self.safe_error = safe_error or (lambda error: "검증 작업 실행에 실패했습니다.")
        self.poll_seconds = poll_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self._stop = Event()
        self._wake = Event()
        self._thread = None
        self._active = None
        self._outcome = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = Thread(target=self._loop, name="groundcheck-verification-jobs", daemon=True)
        self._thread.start()

    def wake(self):
        self._wake.set()

    def stop(self, timeout=2):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)
        if self._active and self._thread and self._thread.is_alive():
            try:
                self.store.interrupt_owner(self._active["id"], self._active["owner_token"])
            except Exception:
                logger.warning("Could not mark stopping verification job; lease expiry will mark it interrupted")
        return not self._thread or not self._thread.is_alive()

    def _heartbeat(self, row, stopped):
        while not stopped.wait(self.heartbeat_seconds):
            try:
                if not self.store.heartbeat(row["id"], row["owner_token"]):
                    return
            except Exception:
                logger.warning("Verification job lease refresh unavailable; no inference replay is permitted")

    def _finalize(self):
        if self._outcome is None:
            return True
        row, outcome = self._outcome
        # A false return means this owner no longer has permission. Do not
        # overwrite another owner or turn a terminal failure into a retry.
        self.store.finish(row["id"], row["owner_token"], **outcome)
        self._outcome = None
        return True

    def run_once(self):
        """One deterministic iteration, also used by offline tests."""
        if self._outcome is not None:
            return self._finalize()
        self.store.interrupt_expired()
        row = self.store.claim(self.pipeline_version)
        if row is None:
            return False
        self._active = row
        if self._stop.is_set():
            self.store.interrupt_owner(row["id"], row["owner_token"])
            self._active = None
            return False
        heartbeat_done = Event()
        heartbeat = Thread(target=self._heartbeat, args=(row, heartbeat_done), daemon=True)
        heartbeat.start()
        try:
            result = self.execute(deepcopy(row["input_payload"]), str(row["id"]))
            if hasattr(result, "model_dump"):
                result = result.model_dump(mode="json")
            # Freeze before allowing any storage retry or other request.
            result = json.loads(json.dumps(result, ensure_ascii=False, allow_nan=False))
            self._outcome = (row, {"result": result})
        except Exception as error:
            self._outcome = (row, {"error": {"code": "verification_failed", "message": self.safe_error(error)}})
        finally:
            heartbeat_done.set()
            heartbeat.join(1)
            self._active = None
        return self._finalize()

    def _loop(self):
        while not self._stop.is_set():
            try:
                worked = self.run_once()
            except Exception:
                # Never include exception SQL/parameters/provider credentials.
                logger.warning("Verification job storage unavailable; worker will retry storage only")
                worked = False
            if not worked:
                self._wake.wait(self.poll_seconds)
                self._wake.clear()
