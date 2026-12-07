-- Additive migration. Existing records remain readable; no fabricated old traces.
ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS initial_answer TEXT NOT NULL DEFAULT '';
ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS revision_history JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS stop_reason TEXT NOT NULL DEFAULT '';
