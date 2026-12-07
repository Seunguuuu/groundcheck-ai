from scripts.replay_first_nli_refutations import raw_for, replay_case


def test_raw_replay_never_guesses_between_same_id_records():
    evidence = {'id': 'e1', 'text': '같은 입력입니다.'}
    raw = {'label': 'refuted'}
    unrelated = {'evidence_id': 'e1', 'raw_prediction': {'label': 'neutral'}}
    matched = {'evidence_id': 'e1', 'raw_prediction': raw,
               'input_snapshot': {'premise': evidence['text'], 'hypothesis': '주장'}}
    assert raw_for({'claim': '주장', 'relation_checks': [unrelated, unrelated]}, evidence) is None
    assert raw_for({'claim': '주장', 'relation_checks': [unrelated, matched]}, evidence) == raw


def test_blocked_pair_does_not_run_even_when_model_passed():
    class UnexpectedModel:
        def predict(self, *_):
            raise AssertionError('an ineligible passage must never be scored')

    verdict = {'claim': '산호는 동물입니다.', 'evidence': {'score': 0.0,
               'id': 'e1', 'text': '산호는 동물입니다.'}}
    result = replay_case(verdict, UnexpectedModel())
    assert result['status'] == 'held_evidence_gate'
    assert result['prediction'] is None
