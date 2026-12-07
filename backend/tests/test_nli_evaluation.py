import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.services.nli_evaluation import metrics, validate_splits

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/nli-evaluation"


def splits():
    return [json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
            for name in ("dev-v1.json", "holdout-v1.json")]


def test_balanced_splits_without_shared_families_or_pairs():
    dev, holdout = splits()
    validate_splits(dev, holdout)
    assert len(dev) == 24 and len(holdout) == 48


def test_duplicate_or_family_leak_is_rejected():
    dev, holdout = splits()
    duplicate = copy.deepcopy(holdout)
    duplicate[0]["id"] = dev[0]["id"]
    with pytest.raises(ValueError):
        validate_splits(dev, duplicate)
    leaked = copy.deepcopy(holdout)
    leaked[0]["family"] = dev[0]["family"]
    with pytest.raises(ValueError):
        validate_splits(dev, leaked)


def test_false_support_denominator_and_abstention_are_separate():
    rows = [
        {"label":"supported", "prediction":{"label":"supported", "confidence":.99}, "policy_label":"supported", "category":"event", "milliseconds":10},
        {"label":"refuted", "prediction":{"label":"supported", "confidence":.95}, "policy_label":"abstain", "category":"classification", "milliseconds":20},
        {"label":"neutral", "prediction":{"label":"supported", "confidence":.6}, "policy_label":"abstain", "category":"number", "milliseconds":30}]
    result = metrics(rows)
    assert result["false_support_rate"] == 1
    assert result["confident_false_support_rate"] == .5
    assert result["guarded_false_support_rate"] == 0
    assert result["policy_coverage"] == 1 / 3
    assert result["policy_accuracy_on_decided"] == 1
    assert result["accuracy"] == 1 / 3
    assert result["by_category"]["classification"]["errors"] == 1


def test_empty_metrics_are_not_zero_accuracy():
    assert metrics([])["accuracy"] is None


@pytest.mark.parametrize("type_vocab_size,expected", [(1, False), (2, True), (None, True)])
def test_roberta_segment_compatibility_preserves_text(type_vocab_size, expected):
    from scripts.compare_nli_models import encode_pair
    calls = []

    def tokenizer(*args, **kwargs):
        calls.append((args, kwargs))
        return {"input_ids": [1, 2], "attention_mask": [1, 1], "token_type_ids": [0, 1]}

    model = SimpleNamespace(config=SimpleNamespace(type_vocab_size=type_vocab_size))
    encoded = encode_pair(tokenizer, model, "원문", "주장")
    assert ("token_type_ids" in encoded) == expected
    assert encoded["input_ids"] == [1, 2]
    assert encoded["attention_mask"] == [1, 1]
    assert calls[0][0] == ("원문", "주장")
