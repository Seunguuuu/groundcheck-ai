"""SQL recovery tests with an in-memory transactional fake; never a live DB."""
from copy import deepcopy
import json
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import uuid

import psycopg
import pytest

import app.repository as module
from app.repository import Repository


def specimen():
    return {"thread_id": str(uuid.uuid4()), "question": "Synthetic question", "answer": "Synthetic answer",
        "status": "needs_review", "iteration": 0,
        "verdicts": [{"id": str(uuid.uuid4()), "claim": "Synthetic answer", "label": "supported",
            "confidence": .9, "probabilities": {"supported": .9, "neutral": .1, "refuted": 0},
            "explanation": "Fixture", "human_reviewed": False}],
        "source_verdicts": []}


class Store:
    def __init__(self):
        self.rows, self.claims, self.sources, self.reviews = {}, [], [], []
        self.connect_errors, self.commit_errors = [], []
        self.query_failure = None
        self.after_commit = None
        self.attempts, self.commits, self.rollbacks = 0, 0, 0
        self.statements = []
        self.lock = Lock()

    def connect(self):
        self.attempts += 1
        if self.connect_errors:
            error = self.connect_errors.pop(0)
            if error:
                raise error
        return Connection(self)


class Connection:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        self.store.lock.acquire()
        self.rows, self.claims, self.sources, self.reviews = deepcopy((
            self.store.rows, self.store.claims, self.store.sources, self.store.reviews))
        return self

    def __exit__(self, error_type, error, traceback):
        try:
            if error_type:
                self.store.rollbacks += 1
                return False
            self.store.rows, self.store.claims, self.store.sources, self.store.reviews = (
                self.rows, self.claims, self.sources, self.reviews)
            self.store.commits += 1
            callback, self.store.after_commit = self.store.after_commit, None
            if callback:
                callback(self.store)
            if self.store.commit_errors:
                failure = self.store.commit_errors.pop(0)
                if failure:
                    raise failure  # Simulate committed server transaction / lost ACK.
            return False
        finally:
            self.store.lock.release()

    def cursor(self, **kwargs):
        return Cursor(self)


class Cursor:
    def __init__(self, connection):
        self.connection = connection
        self.one, self.many = None, []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=()):
        conn, store = self.connection, self.connection.store
        sql = " ".join(query.split())
        store.statements.append(sql)
        self.one, self.many = None, []
        if store.query_failure and store.query_failure[0] in sql:
            _, error = store.query_failure
            store.query_failure = None
            raise error
        if sql.startswith(("CREATE ", "ALTER ", "SET TRANSACTION")):
            return
        if sql == "SELECT 1":
            self.one = (1,)
        elif sql.startswith("INSERT INTO verification_runs"):
            run_id, question, answer, status, iteration, fingerprint = params
            if run_id not in conn.rows:
                conn.rows[run_id] = {"id": run_id, "question": question, "answer": answer,
                    "status": status, "iteration": iteration, "result_fingerprint": fingerprint}
                self.one = (run_id,)
        elif sql.startswith("SELECT result_fingerprint"):
            row = conn.rows.get(params[0])
            self.one = (row.get("result_fingerprint"),) if row else None
        elif sql.startswith("UPDATE verification_runs SET initial_answer"):
            initial, history, stop, coverage, evidence, run_id = params
            conn.rows[run_id].update(initial_answer=initial, revision_history=json.loads(history),
                stop_reason=stop, answer_coverage=json.loads(coverage), question_evidence=json.loads(evidence))
        elif sql.startswith("INSERT INTO claim_verdicts"):
            claim_id, run_id, claim, label, confidence, evidence, probabilities, score, method, explanation, reviewed = params
            conn.claims.append({"id": claim_id, "run_id": run_id, "claim": claim, "label": label,
                "confidence": confidence, "evidence": json.loads(evidence), "probabilities": json.loads(probabilities),
                "retrieval_score": score, "verification_method": method, "explanation": explanation,
                "human_reviewed": reviewed})
        elif sql.startswith("INSERT INTO source_verdicts"):
            conn.sources.append({"id": params[0], "run_id": params[1]})
        elif sql.startswith("SELECT * FROM verification_runs"):
            self.one = deepcopy(conn.rows.get(params[0]))
        elif sql.startswith("SELECT * FROM claim_verdicts"):
            self.many = deepcopy([row for row in conn.claims if row["run_id"] == params[0]])
        elif sql.startswith("SELECT * FROM source_verdicts"):
            self.many = deepcopy([row for row in conn.sources if row["run_id"] == params[0]])
        elif sql.startswith("SELECT * FROM human_reviews"):
            self.many = deepcopy([row for row in conn.reviews if row["run_id"] == params[0]])
        elif sql.startswith("INSERT INTO human_reviews"):
            run_id, claim_id, label, comment = params
            conn.reviews.append({"run_id": run_id, "claim_id": claim_id, "human_label": label, "comment": comment})
        elif sql.startswith("UPDATE verification_runs SET status"):
            status, history, stop, run_id = params
            conn.rows[run_id].update(status=status, revision_history=json.loads(history), stop_reason=stop)
        elif sql.startswith("UPDATE claim_verdicts SET label"):
            label, run_id, claim_id = params
            for row in conn.claims:
                if row["run_id"] == run_id and row["id"] == claim_id:
                    row.update(label=label, human_reviewed=True)
        else:
            raise AssertionError("Unexpected fixture SQL")

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


@pytest.fixture
def repository(monkeypatch):
    store, repo = Store(), Repository()
    monkeypatch.setattr(repo, "_connect", store.connect)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    return repo, store


def test_connect_has_finite_timeout(monkeypatch):
    calls = []
    marker = object()
    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: calls.append((args, kwargs)) or marker)
    assert Repository()._connect() is marker
    assert calls[0][1] == {"connect_timeout": 5,
        "options": "-c statement_timeout=10000 -c lock_timeout=3000"}


def test_disabled_is_an_explicit_switch_not_an_error_latch(repository):
    repo, store = repository
    repo.enabled = False
    assert not repo.initialize()
    assert not repo.save_run(specimen())
    assert not repo.save_reviews("unused", [])
    assert repo.probe()["availability"] == "disabled"
    with pytest.raises(ConnectionError, match="disabled"):
        repo.get_run("unused")
    assert store.attempts == 0
    repo.enabled = True
    assert repo.initialize()
    assert repo.status()["availability"] == "available"


def test_startup_failure_recovers_schema_on_next_read(repository):
    repo, store = repository
    store.connect_errors = [psycopg.OperationalError("temporary outage")]
    assert not repo.initialize()
    assert repo.enabled and not repo.status()["schema_ready"]
    assert repo.status()["availability"] == "unavailable"
    assert repo.get_run(str(uuid.uuid4())) is None
    assert repo.status() == {"enabled": True, "availability": "available", "schema_ready": True, "last_error": None}
    assert any("result_fingerprint" in sql and sql.startswith("ALTER") for sql in store.statements)


def test_schema_ready_waits_for_successful_commit(repository):
    repo, store = repository
    store.commit_errors = [psycopg.OperationalError("lost DDL ACK")]
    assert not repo.initialize()
    assert not repo.status()["schema_ready"]
    assert repo.initialize()
    assert repo.status()["schema_ready"]


@pytest.mark.parametrize("error", [psycopg.OperationalError, psycopg.InterfaceError,
    psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected, psycopg.errors.LockNotAvailable])
def test_save_retries_transient_failure_once_with_same_result(repository, error):
    repo, store = repository
    assert repo.initialize()
    baseline = store.attempts
    store.connect_errors = [error("transient failure")]
    state = specimen()
    assert repo.save_run(state)
    assert store.attempts - baseline == 2
    assert list(store.rows) == [state["thread_id"]]
    assert len(store.claims) == 1
    assert repo.enabled and repo.status()["availability"] == "available"


def test_save_retry_limit_does_not_disable_next_request(repository):
    repo, store = repository
    assert repo.initialize()
    baseline = store.attempts
    store.connect_errors = [psycopg.OperationalError("temporary")] * 2
    state = specimen()
    assert not repo.save_run(state)
    assert store.attempts - baseline == 2 and not store.rows
    assert repo.enabled and repo.status()["last_error"]["retryable"]
    assert repo.save_run(state)
    assert len(store.rows) == len(store.claims) == 1


@pytest.mark.parametrize("error", [psycopg.DataError, psycopg.IntegrityError, psycopg.ProgrammingError,
    psycopg.errors.InvalidPassword, ValueError, RuntimeError])
def test_non_transient_errors_are_not_retried(repository, error):
    repo, store = repository
    assert repo.initialize()
    baseline = store.attempts
    store.query_failure = ("INSERT INTO claim_verdicts", error("bad input, not a connection outage"))
    state = specimen()
    assert not repo.save_run(state)
    assert store.attempts - baseline == 1
    assert repo.enabled and not store.rows and not store.claims
    assert repo.status()["last_error"]["retryable"] is False
    assert repo.save_run(state)


def test_commit_ack_loss_reuses_record_without_overwriting_human_review(repository):
    repo, store = repository
    assert repo.initialize()
    state = specimen()
    store.commit_errors = [psycopg.OperationalError("connection lost after commit")]

    def human_review_after_commit(database):
        database.rows[state["thread_id"]]["status"] = "completed"
        database.rows[state["thread_id"]]["stop_reason"] = "human-reviewed authoritative result"
        database.claims[0].update(label="refuted", human_reviewed=True)
        database.reviews.append({"run_id": state["thread_id"], "human_label": "refuted"})

    store.after_commit = human_review_after_commit
    assert repo.save_run(state)
    assert len(store.rows) == len(store.claims) == len(store.reviews) == 1
    assert store.rows[state["thread_id"]]["status"] == "completed"
    assert store.rows[state["thread_id"]]["stop_reason"] == "human-reviewed authoritative result"
    assert store.claims[0]["label"] == "refuted" and store.claims[0]["human_reviewed"]
    assert sum(sql.startswith("UPDATE verification_runs SET initial_answer") for sql in store.statements) == 1
    assert not any(sql.startswith("DELETE") for sql in store.statements)


def test_duplicate_and_concurrent_saves_do_not_duplicate_rows(repository):
    repo, store = repository
    assert repo.initialize()
    state = specimen()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(repo.save_run, [deepcopy(state), deepcopy(state)]))
    assert results == [True, True]
    assert len(store.rows) == len(store.claims) == 1


def test_changed_payload_or_legacy_id_cannot_overwrite_saved_run(repository):
    repo, store = repository
    state = specimen()
    assert repo.save_run(state)
    original = deepcopy((store.rows, store.claims))
    modified = {**state, "answer": "different answer"}
    assert not repo.save_run(modified)
    assert repo.status()["last_error"]["kind"] == "saved_run_conflict"
    assert (store.rows, store.claims) == original
    store.rows[state["thread_id"]]["result_fingerprint"] = None
    assert not repo.save_run(state)
    assert store.rows[state["thread_id"]]["answer"] == state["answer"]


def test_read_failure_observed_and_later_read_recovers(repository):
    repo, store = repository
    assert repo.initialize()
    store.query_failure = ("SELECT * FROM verification_runs", psycopg.OperationalError("temporary read outage"))
    with pytest.raises(psycopg.OperationalError):
        repo.get_run("unused")
    assert repo.enabled and repo.status()["availability"] == "unavailable"
    assert repo.get_run("unused") is None
    assert repo.status()["availability"] == "available"


def test_probe_is_local_sql_only_and_does_not_disable_repository(repository):
    repo, store = repository
    assert repo.probe()["availability"] == "available"
    assert "SELECT 1" in store.statements
    store.connect_errors = [psycopg.OperationalError("temporary outage")]
    assert repo.probe()["availability"] == "unavailable"
    assert repo.enabled
    assert repo.probe()["availability"] == "available"


def test_save_reviews_never_replays_an_ambiguous_commit(repository):
    repo, store = repository
    assert repo.initialize()
    state = specimen()
    assert repo.save_run(state)
    baseline = store.attempts
    store.commit_errors = [psycopg.OperationalError("lost review ACK")]
    decisions = [{"claim_id": state["verdicts"][0]["id"], "label": "neutral", "comment": "human comment"}]
    assert not repo.save_reviews(state["thread_id"], decisions)
    assert store.attempts - baseline == 1 and len(store.reviews) == 1
    assert repo.enabled


def test_review_saved_run_never_replays_an_ambiguous_commit(repository):
    repo, store = repository
    assert repo.initialize()
    state = specimen()
    assert repo.save_run(state)
    baseline = store.attempts
    store.commit_errors = [psycopg.OperationalError("lost review ACK")]
    decisions = [{"claim_id": state["verdicts"][0]["id"], "label": "refuted", "comment": "human"}]
    with pytest.raises(psycopg.OperationalError):
        repo.review_saved_run(state["thread_id"], decisions)
    assert store.attempts - baseline == 1 and len(store.reviews) == 1
    assert store.rows[state["thread_id"]]["status"] == "completed"
    assert repo.enabled


def test_error_logs_and_status_do_not_contain_payload_or_exception_secrets(repository, caplog):
    repo, store = repository
    assert repo.initialize()
    secret = "password=super-secret api_key=sk-secret private-question"
    store.connect_errors = [psycopg.OperationalError(secret)] * 2
    state = specimen()
    state["question"] = secret
    assert not repo.save_run(state)
    serialized = json.dumps(repo.status()) + caplog.text
    assert "connection_error" in serialized
    for token in ("super-secret", "sk-secret", "private-question", "password="):
        assert token not in serialized


def test_invalid_snapshot_never_connects_and_status_is_a_copy(repository):
    repo, store = repository
    state = specimen()
    state["answer_coverage"] = {"not_serializable": object()}
    assert not repo.save_run(state)
    assert store.attempts == 0 and repo.enabled
    status = repo.status()
    status["last_error"]["kind"] = "mutated"
    assert repo.status()["last_error"]["kind"] == "invalid_record"


def test_schema_permission_error_is_not_automatically_replayed(repository):
    repo, store = repository
    store.query_failure = ("CREATE TABLE", psycopg.errors.InsufficientPrivilege("fixture schema permission denied"))
    assert not repo.save_run(specimen())
    assert store.attempts == 1
    assert repo.enabled and not repo.status()["schema_ready"]
    assert not repo.status()["last_error"]["retryable"]


def test_invalid_dsn_error_never_leaks_connection_details(monkeypatch, caplog):
    dsn = "postgresql://private-user:private-password@private-host.invalid/private-database?wrong-option=private-token"
    monkeypatch.setattr(module, "settings", SimpleNamespace(database_url=dsn))
    calls = []

    def rejected_connection(*args, **kwargs):
        calls.append((args, kwargs))
        raise psycopg.ProgrammingError("Invalid connection string: " + dsn)

    monkeypatch.setattr(psycopg, "connect", rejected_connection)
    repo = Repository()
    assert repo.probe()["availability"] == "unavailable"
    assert len(calls) == 1 and repo.enabled
    visible = json.dumps(repo.status()) + caplog.text
    for fragment in ("private-user", "private-password", "private-host", "private-database", "private-token"):
        assert fragment not in visible
