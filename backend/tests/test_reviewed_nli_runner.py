"""Validation-only synthetic reviewer fixtures; not real human annotation."""
import copy
import hashlib
import json
from pathlib import Path
import pytest
from scripts.evaluate_reviewed_nli import validate_locked


def locked_fixture():
    rows=[{"id":"validation-fixture","family":"synthetic-fixture","category":"number",
        "premise":"통의 용량은 2리터이다.","hypothesis":"통의 용량은 2000밀리리터이다.",
        "reviewer_a":"test-fixture-A","reviewer_b":"test-fixture-B","label_a":"supported",
        "label_b":"supported","label":"supported"}]
    return rehash({"locked":True,"cases":rows})


def rehash(data):
    data["dataset_sha256"]=hashlib.sha256(json.dumps(data["cases"],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    return data


def test_declared_review_file_hash_and_agreement_validated_before_inference():
    data=locked_fixture()
    assert len(validate_locked(data))==1
    changed=copy.deepcopy(data);changed["cases"][0]["premise"]="변조 원문"
    with pytest.raises(ValueError,match="SHA-256"):
        validate_locked(changed)


@pytest.mark.parametrize("patch",[{"reviewer_b":"test-fixture-A"},{"label_b":"neutral"},{"label":"refuted"}])
def test_incomplete_or_disputed_gold_not_accepted(patch):
    data=locked_fixture();data["cases"][0].update(patch)
    with pytest.raises(ValueError):validate_locked(rehash(data))


def test_new_draft_is_not_accepted_as_human_ground_truth():
    root=Path(__file__).resolve().parents[2]
    draft=json.loads((root/"public/evaluation/nli-review-v2.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError,match="locked"):
        validate_locked(draft)
    old=[]
    for name in ("dev-v1.json","holdout-v1.json"):
        old+=json.loads((root/"examples/nli-evaluation"/name).read_text(encoding="utf-8"))
    assert not {r["family"] for r in old} & {r["family"] for r in draft["cases"]}
    assert not {(r["premise"],r["hypothesis"]) for r in old} & {(r["premise"],r["hypothesis"]) for r in draft["cases"]}
