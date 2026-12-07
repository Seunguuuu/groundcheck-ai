"""Lossless input identity for audit; these helpers never assign truth labels."""
import hashlib
import json

from app.schemas import Evidence


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def selected_fragment(parent: Evidence, text: str) -> Evidence:
    if text not in parent.text:
        raise ValueError('Selected evidence must be verbatim parent text')
    if text == parent.text:
        return parent.model_copy(update={'score': max(.18, parent.score)})
    root = parent.parent_evidence_id or parent.id
    identity = json.dumps([root, parent.source_url, parent.source, text], ensure_ascii=False)
    return parent.model_copy(update={
        'id': 'fragment-' + text_hash(identity), 'parent_evidence_id': root,
        'text': text, 'score': max(.18, parent.score),
    })


def input_snapshot(premise: str, hypothesis: str) -> dict:
    return {'trace_version': 1, 'premise': premise, 'hypothesis': hypothesis,
            'premise_sha256': text_hash(premise), 'hypothesis_sha256': text_hash(hypothesis),
            'input_sha256': text_hash(json.dumps([premise, hypothesis], ensure_ascii=False))}


def source_pair_snapshot(left: dict, right: dict) -> dict:
    return {'left': left['source'], 'right': right['source'],
            'left_evidence': dict(left), 'right_evidence': dict(right),
            'input_snapshot': input_snapshot(left['text'], right['text'])}


def valid_input_snapshot(snapshot: dict) -> bool:
    if not isinstance(snapshot, dict):
        return False
    p, h = snapshot.get('premise'), snapshot.get('hypothesis')
    return (isinstance(p, str) and isinstance(h, str)
            and snapshot == input_snapshot(p, h))
