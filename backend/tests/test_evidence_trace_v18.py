import pytest
from app.schemas import Evidence
from app.services.evidence_trace import selected_fragment, input_snapshot, source_pair_snapshot


def parent():
    return Evidence(id='parent', text='대상은 베타류이다. 대상은 물에서 산다.',
                    source='동일 출처', source_type='encyclopedia', source_url='https://example.org', score=.5)


def test_fragments_are_unique_deterministic_and_preserve_parent():
    p = parent()
    a = selected_fragment(p, '대상은 베타류이다.')
    b = selected_fragment(p, '대상은 물에서 산다.')
    assert a.id != b.id and a.id != p.id
    assert a.id == selected_fragment(p, a.text).id
    assert a.parent_evidence_id == b.parent_evidence_id == p.id
    assert a.source_url == p.source_url
    assert len({e.id: e for e in [p, a, b]}) == 3
    assert selected_fragment(p, p.text).id == p.id
    assert p.parent_evidence_id is None


def test_fragment_cannot_invent_or_rewrite_source():
    with pytest.raises(ValueError):
        selected_fragment(parent(), '대상은 알파류이다.')


def test_trace_preserves_direction_and_same_source_distinct_text():
    p = parent()
    a, b = [selected_fragment(p, t).model_dump() for t in
            ['대상은 베타류이다.', '대상은 물에서 산다.']]
    row = source_pair_snapshot(a, b)
    assert row['left'] == row['right']
    assert row['left_evidence']['id'] != row['right_evidence']['id']
    snapshot = row['input_snapshot']
    assert snapshot['premise'] == a['text']
    assert snapshot['hypothesis'] == b['text']
    assert snapshot['input_sha256'] != input_snapshot(b['text'], a['text'])['input_sha256']
    assert snapshot == input_snapshot(a['text'], b['text'])


@pytest.mark.parametrize('subject,text', [
    ('미등록대상', '미등록대상(영어: New, 학명: Novus) 또는 새이름(新名)은 베타류이다.'),
    ('새이름', '미등록대상(영어: New) 또는 새이름(新名)은 베타류이다.'),
    ('가상 대상', '가상대상(假想)은 베타류이다.'),
])
def test_explicit_alternative_definition_and_spacing(subject, text):
    from app.services.answer_extraction import choose_quote
    from app.schemas import ExternalEvidence
    e = ExternalEvidence(title='본문', url='https://example.org', text=text, score=.5)
    assert choose_quote([e], {'subject':subject,'plan_kind':'classification'}) == e


@pytest.mark.parametrize('text', [
    '미등록대상, 다른대상 등 베타류를 활용한 기술이다.',
    '다른대상(미등록대상을 사용한)은 베타류이다.',
    '큰미등록대상은 베타류이다.',
    '미등록대상을 활용한 신기술은 베타류이다.',
])
def test_incidental_or_substring_subject_still_held(text):
    from app.services.answer_extraction import direct_named_subject
    assert not direct_named_subject('미등록대상', text, 'classification')


def test_quantity_preserves_subject_attribute_structure():
    from app.services.answer_extraction import direct_named_subject
    assert direct_named_subject('가상대상', '가상대상의 길이는 28 m입니다.', 'quantity')
    assert direct_named_subject('가상대상', '가상대상(假想)의 길이는 28 m입니다.', 'quantity')
    assert not direct_named_subject('가상대상', '가상대상을 활용한 제품의 길이는 28 m입니다.', 'quantity')


def test_graph_selected_fragments_retain_distinct_ids_and_exact_inputs(monkeypatch):
    from types import SimpleNamespace
    from dataclasses import replace
    from app.graph import VerificationGraph
    import app.graph as gm
    graph = VerificationGraph()
    monkeypatch.setattr(gm, 'settings', replace(gm.settings, web_validation_enabled=False))
    p = parent()
    texts = ['대상은 베타류이다.', '대상은 물에서 산다.']
    monkeypatch.setattr(gm, 'select_passages', lambda *a, **kw:
        ([SimpleNamespace(url=p.source_url, text=t) for t in texts], {'status':'selected'}))
    state = {'question':'대상은 무엇인가요?', 'claims':[texts[0]],
             'question_intents':[{'attribute':'planned_fact', 'subject':'대상',
                 'query':'대상 분류', 'plan_kind':'classification', 'focus_terms':[], 'scope_terms':[]}],
             'answer':texts[0], 'question_evidence':[p.model_dump()]}
    state.update(graph._retrieve_claim_evidence(state))
    fragments = state['claim_evidence'][texts[0]]
    assert len(fragments) == 2 and len({e['id'] for e in fragments}) == 2
    assert all(e['parent_evidence_id'] == p.id for e in fragments)
    monkeypatch.setattr(graph.nli, 'predict', lambda *a: {'label':'neutral','confidence':.9,
        'probabilities':{'neutral':.9,'supported':.05,'refuted':.05}})
    result = graph._verify(state)
    checks = result['verdicts'][0]['relation_checks']
    assert len(checks) == 2
    assert {r['input_snapshot']['premise'] for r in checks} == set(texts)
    assert all(r['input_snapshot']['hypothesis'] == texts[0] for r in checks)
    graph.close()
