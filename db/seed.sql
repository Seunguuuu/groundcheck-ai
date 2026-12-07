-- Explicit demo-only records. Does not replace existing rows.
BEGIN;
INSERT INTO verification_runs (id, question, answer, status, iteration)
VALUES ('00000000-0000-4000-8000-000000000010',
        '[시연용 시드] 달은 무엇인가요?',
        '달은 지구의 자연위성이다. (시드 예시, 실제 API 실행 결과 아님)',
        'completed', 0)
ON CONFLICT (id) DO NOTHING;
INSERT INTO claim_verdicts
  (id, run_id, claim, label, confidence, probabilities, verification_method)
VALUES ('00000000-0000-4000-8000-000000000011',
        '00000000-0000-4000-8000-000000000010',
        '달은 지구의 자연위성이다.', 'neutral', 0,
        '{"supported":0,"refuted":0,"neutral":1}'::jsonb,
        'insufficient_evidence')
ON CONFLICT (id) DO NOTHING;
COMMIT;
