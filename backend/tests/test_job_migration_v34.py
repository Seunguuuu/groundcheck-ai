"""Keep the delivered SQL artifact identical to startup's additive job schema."""
from pathlib import Path
import re

from app.services.verification_jobs import JOB_SCHEMA_STATEMENTS


def normalized(sql):
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"\s+", " ", sql.strip().rstrip(";"))
    return re.sub(r"\s*([(),=])\s*", r"\1", sql).lower()


def test_delivered_job_ddl_matches_runtime_schema():
    path = Path(__file__).resolve().parents[2] / "db/migrations/20261103_verification_jobs.sql"
    statements = [part for part in path.read_text(encoding="utf-8").split(";") if normalized(part)]
    assert list(map(normalized, statements)) == list(map(normalized, JOB_SCHEMA_STATEMENTS))


def test_job_schema_is_additive_and_does_not_rewrite_human_review():
    ddl = " ".join(JOB_SCHEMA_STATEMENTS).lower()
    assert "verification_jobs_v34" in ddl
    assert "drop " not in ddl and "delete " not in ddl and "truncate " not in ddl
    assert "human_reviews" not in ddl and "update verification_runs" not in ddl
