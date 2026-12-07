"""Local retention tests; no SQL, network, model or user files."""
import pytest
from app.services.pending_persistence import PendingRunStore


def state(key='one'):
    return {'thread_id': key, 'answer': 'Synthetic response', 'answer_coverage': {
        'reference_explanation': {'text': 'Final post-graph advisory', 'status': 'unverified'}}}


def test_retention_is_deep_copied_in_both_directions():
    store = PendingRunStore()
    original = state()
    assert store.put(original)
    original['answer_coverage']['reference_explanation']['text'] = 'Changed outside cache'
    restored = store.get('one')
    assert restored['answer_coverage']['reference_explanation']['text'] == 'Final post-graph advisory'
    restored['answer'] = 'Changed returned value'
    assert store.get('one')['answer'] == 'Synthetic response'


def test_expiry_does_not_refresh_on_reads():
    clock = [1.]
    store = PendingRunStore(ttl=10, clock=lambda: clock[0])
    assert store.put(state())
    clock[0] = 10.
    assert store.get('one')
    clock[0] = 11.
    assert store.get('one') is None


def test_count_bound_evicts_oldest_but_never_another_users_file():
    store = PendingRunStore(max_entries=2)
    for key in ['one','two','three']:
        assert store.put(state(key))
    assert store.get('one') is None
    assert store.get('two') and store.get('three')
    store.discard('two')
    assert store.get('two') is None
    store.clear()
    assert store.get('three') is None
    assert store._bytes == 0


@pytest.mark.parametrize('value', [{}, {'thread_id':'x','invalid':object()}])
def test_invalid_retention_is_not_claimed_to_be_retryable(value):
    assert PendingRunStore().put(value) is False


def test_byte_bound_rejects_oversized_entry_and_preserves_existing():
    store = PendingRunStore(max_bytes=500)
    assert store.put(state())
    assert not store.put({'thread_id':'huge','answer':'x'*501})
    assert store.get('one')
    assert store._bytes <= 500
