-- Additive only. Preserve historical records; {} means not measured.
ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS answer_coverage JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE verification_runs ADD COLUMN IF NOT EXISTS question_evidence JSONB NOT NULL DEFAULT '[]'::jsonb;
