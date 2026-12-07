-- PostgreSQL, separate from the optional Cloudflare D1/Drizzle demo schema.
-- Existing verification/human-review records are not rewritten.
-- Terminal job IDs are retained for deduplication. Input documents are snapshots.
CREATE TABLE IF NOT EXISTS verification_jobs_v34 (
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
);
CREATE INDEX IF NOT EXISTS verification_jobs_v34_queue_idx
    ON verification_jobs_v34 (created_at, id) WHERE status = 'queued';
CREATE INDEX IF NOT EXISTS verification_jobs_v34_lease_idx
    ON verification_jobs_v34 (lease_expires_at) WHERE status = 'running';
