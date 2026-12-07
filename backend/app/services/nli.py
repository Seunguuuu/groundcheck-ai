import re
import math
import errno
from threading import Lock
from typing import Any

from app.config import settings


LABELS = ("supported", "refuted", "neutral")


def failed_prediction(error: Exception) -> dict[str, Any]:
    # The neutral-shaped fields preserve the API schema; this is not a model verdict.
    return {'label':'neutral','confidence':0.,'probabilities':{'supported':0.,'refuted':0.,'neutral':1.},
            'requires_review':True,'processing_failed':True,'error_type':type(error).__name__}


def checked_prediction(predictor, premise, hypothesis, *, require_probabilities=True):
    result=predictor(premise,hypothesis)
    if (not isinstance(result,dict) or result.get('label') not in LABELS
            or type(result.get('confidence')) not in (int,float) or not 0<=result['confidence']<=1):
        raise ValueError('Invalid NLI verdict')
    if 'probabilities' in result or require_probabilities:
        probabilities=result.get('probabilities')
        if (not isinstance(probabilities,dict) or set(probabilities)!=set(LABELS)
                or any(type(p) not in (int,float) or not 0<=p<=1 for p in probabilities.values())
                or abs(sum(probabilities.values())-1)>.001):
            raise ValueError('Invalid NLI probabilities')
    return result


_TEMPORARY_ERRNOS = {errno.EAGAIN, errno.EBUSY, errno.EINTR, errno.ETIMEDOUT}


def _is_transient(error):
    return isinstance(error, (TimeoutError, BlockingIOError, InterruptedError)) or (
        isinstance(error, OSError) and error.errno in _TEMPORARY_ERRNOS)


def safe_prediction(predictor, premise, hypothesis, *, require_probabilities=True, allow_retry=True):
    try:
        return checked_prediction(predictor,premise,hypothesis,require_probabilities=require_probabilities)
    except Exception as error:
        if not allow_retry or not _is_transient(error):
            return failed_prediction(error)
        first_error_type=type(error).__name__
    try:
        result=checked_prediction(predictor, premise, hypothesis, require_probabilities=require_probabilities)
    except Exception as error:
        result=failed_prediction(error)
    return {**result,'retry':{'attempts':2,'first_error_type':first_error_type,
                              'recovered':not result.get('processing_failed',False)}}


def input_limit_result(token_count, max_tokens=512):
    if token_count <= max_tokens:
        return None
    return {'label':'neutral','confidence':0.,'probabilities':{'supported':0.,'refuted':0.,'neutral':1.},
        'input_limit_exceeded':True,'requires_review':True,'input_token_count':token_count,'max_tokens':max_tokens,
        'reason':'원문 전체가 모델 입력 한도를 초과합니다. 잘린 문장의 자동 판정을 차단했습니다.'}


def normalize_probabilities(id2label: dict, probabilities: list[float]) -> dict[str, float]:
    """Honor semantic model labels; never guess index order for another model."""
    aliases = {"entailment": "supported", "supported": "supported",
               "contradiction": "refuted", "refuted": "refuted", "neutral": "neutral"}
    normalized = {}
    for index, probability in enumerate(probabilities):
        raw = str(id2label.get(index, id2label.get(str(index), ""))).lower()
        label = aliases.get(raw)
        if label is None or label in normalized or not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("NLI label mapping/probabilities must be explicitly configured")
        normalized[label] = probability
    if set(normalized) != set(LABELS) or abs(sum(normalized.values()) - 1) > .001:
        raise ValueError("NLI requires three normalized semantic labels")
    return normalized


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[\w가-힣]+", text.lower())
        if len(token) > 1
    }


def _has_negation(text: str) -> bool:
    return bool(re.search(r"(아니|않|없|금지|불가|못하|제외)", text))


class NLIService:
    def __init__(self) -> None:
        self._tokenizer: Any | None = None
        self._model: Any | None = None
        self._device: Any | None = None
        self._load_lock = Lock()

    def _load(self) -> None:
        if self._model is not None or settings.nli_mode != "transformers":
            return
        with self._load_lock:
            if self._model is not None:
                return
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            tokenizer = AutoTokenizer.from_pretrained(settings.nli_model)
            model = AutoModelForSequenceClassification.from_pretrained(settings.nli_model)
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            model.to(device)
            model.eval()
            # Publish the model last: callers must never see a half-loaded instance.
            self._tokenizer, self._device, self._model = tokenizer, device, model

    def warmup(self) -> None:
        """앱 시작 시 모델을 미리 받아 첫 검증 요청의 지연을 줄인다."""
        self._load()

    def predict(self, premise: str, hypothesis: str) -> dict[str, Any]:
        self._load()
        if self._model is None:
            return self._heuristic(premise, hypothesis)
        from app.services.nli_input import nli_inputs
        premise,hypothesis,preprocessing=nli_inputs(premise,hypothesis)

        encoded = self._tokenizer(
            premise,
            hypothesis,
            return_tensors="pt",
            truncation=False,
        )
        if limited := input_limit_result(encoded['input_ids'].shape[-1]):
            result=self._diagnose_windows(premise, hypothesis, limited)
        else:
            result=self._infer_encoded(encoded)
        if preprocessing['changed']:
            result={**result,'input_preprocessing':preprocessing}
        return result

    def _infer_encoded(self, encoded):
        import torch
        if getattr(self._model.config, 'type_vocab_size', None) == 1:
            encoded.pop('token_type_ids', None)
        encoded = {key: value.to(self._device) for key, value in encoded.items()}
        with torch.inference_mode():
            probabilities = torch.softmax(self._model(**encoded).logits[0], dim=-1)
        normalized = normalize_probabilities(self._model.config.id2label, probabilities.tolist())
        label = max(normalized, key=normalized.get)
        return {
            "label": label,
            "confidence": normalized[label],
            "probabilities": normalized,
            "model": settings.nli_model,
            "model_revision": getattr(getattr(self._model, 'config', None), '_commit_hash', None),
            "device": str(self._device),
        }

    def _diagnose_windows(self, premise, hypothesis, limited):
        from app.services.nli_windows import plan_windows, diagnostic_summary
        from app.services.verification_policy import comparison_guard
        from app.services.relation_audit import audit_relations
        # Do not split an oversized claim: all windows must test the same claim.
        if len(self._tokenizer('',hypothesis)['input_ids']) > 512:
            plan={'windows':[], 'unprocessed':[{'start':0,'end':len(premise),'reason':'주장 자체가 입력 한도를 초과함'}], 'complete':False}
        else:
            plan=plan_windows(premise, lambda text:len(self._tokenizer(text,hypothesis)['input_ids'])<=512)
        rows=[]
        for window in plan['windows']:
            encoded=self._tokenizer(window['text'],hypothesis,return_tensors='pt',truncation=False)
            prediction=self._infer_encoded(encoded)
            audit=audit_relations(hypothesis,window['text'])
            rows.append({**window,'token_count':int(encoded['input_ids'].shape[-1]),
                'prediction':prediction,'guard_reason':comparison_guard(hypothesis,window['text']),
                'relation_held':audit['requires_review']})
        summary=diagnostic_summary(rows,plan['complete'])
        return {**limited,'model':settings.nli_model,
            'model_revision':getattr(getattr(self._model, 'config', None), '_commit_hash', None),'device':str(self._device),
            'reason':'긴 원문을 문장 경계 구간으로 진단했습니다. 전체 문맥은 자동 확정하지 않고 검수를 요청합니다.',
            'window_diagnostics':rows,'window_summary':summary,'unprocessed_ranges':plan['unprocessed']}

    def compare_sources(self, left: str, right: str, threshold: float = .8) -> dict[str, Any]:
        """Contradiction should agree in both directions; entailment need not.

        Disagreement is a review signal, never synthetic entailment or truth.
        Original model probabilities are retained for audit.
        """
        forward = safe_prediction(self.predict,left,right,require_probabilities=False)
        reverse = safe_prediction(self.predict,right,left,require_probabilities=False)
        f = forward["label"] == "refuted" and forward["confidence"] >= threshold
        r = reverse["label"] == "refuted" and reverse["confidence"] >= threshold
        incomplete=bool(forward.get('requires_review') or reverse.get('requires_review'))
        failed=bool(forward.get('processing_failed') or reverse.get('processing_failed'))
        return {"forward": forward, "reverse": reverse,
                "conflict": f and r and not incomplete, "incomplete_comparison":incomplete,
                **({'processing_failed':True} if failed else {}),
                "directional_disagreement": f != r or incomplete}

    def _heuristic(self, premise: str, hypothesis: str) -> dict[str, Any]:
        premise_tokens = _tokens(premise)
        hypothesis_tokens = _tokens(hypothesis)
        coverage = len(premise_tokens & hypothesis_tokens) / max(
            1, len(hypothesis_tokens)
        )
        negation_conflict = _has_negation(premise) != _has_negation(hypothesis)
        premise_numbers = set(re.findall(r"\d+(?:\.\d+)?", premise))
        hypothesis_numbers = set(re.findall(r"\d+(?:\.\d+)?", hypothesis))
        number_conflict = bool(
            premise_numbers and hypothesis_numbers and not hypothesis_numbers <= premise_numbers
        )

        if coverage >= 0.45 and (negation_conflict or number_conflict):
            probabilities = {
                "supported": 0.06,
                "refuted": min(0.94, 0.68 + coverage * 0.22),
                "neutral": 0.12,
            }
        elif coverage >= 0.34:
            probabilities = {
                "supported": min(0.96, 0.68 + coverage * 0.27),
                "refuted": 0.05,
                "neutral": max(0.04, 0.27 - coverage * 0.2),
            }
        else:
            probabilities = {
                "supported": coverage * 0.45,
                "refuted": 0.08 if negation_conflict else 0.03,
                "neutral": max(0.58, 0.9 - coverage * 0.5),
            }
        total = sum(probabilities.values())
        probabilities = {
            key: round(value / total, 4) for key, value in probabilities.items()
        }
        label = max(probabilities, key=probabilities.get)
        return {
            "label": label,
            "confidence": probabilities[label],
            "probabilities": probabilities,
        }
