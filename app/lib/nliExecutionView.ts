import {getAutomaticVerdict, type PresentableClaim, type VerdictLabel} from './verdictPresentation.ts';

export type NliRawPrediction = {
  label?: string;
  confidence?: number;
  model?: string;
  processing_failed?: boolean;
  input_limit_exceeded?: boolean;
  requires_review?: boolean;
};

export type NliExecutionTrace = {
  source?: string;
  evidence_id?: string;
  evidence_role?: string;
  nli_evaluated?: boolean;
  held?: boolean;
  input_snapshot?: {premise?: string; hypothesis?: string};
  raw_prediction?: NliRawPrediction;
  statute_exception_recheck?: {prediction?: NliRawPrediction};
};

type Claim = Omit<PresentableClaim, 'relationChecks'> & {
  text?: string;
  evidence?: string;
  evidenceId?: string | null;
  source?: string;
  relationChecks?: NliExecutionTrace[];
};

type Options = {engine?: string; nliMode?: string; knownNoComparison?: boolean};
type Kind = VerdictLabel | 'not_compared' | 'held_after_comparison' | 'input_limit' | 'error' | 'unknown' | 'demo';
export type NliExecutionView = {
  kind: Kind;
  title: string;
  detail: string;
  /** A raw score for the corresponding whole premise, not a displayed policy score. */
  confidence: number | null;
  hasComparison: boolean;
};

const copy: Record<Kind, [string, string]> = {
  not_compared: ['NLI 비교 안 함', '이 주장에 대해 모델과 원문을 비교하지 않았어요. 출처를 확보했는지와는 별개예요.'],
  held_after_comparison: ['NLI 비교 후 보류', '모델 비교는 했지만 적용 범위나 근거 충돌 등을 확인해야 해요.'],
  input_limit: ['원문 길이로 비교 제한', '원문 전체의 모델 결과는 없어요. 구간별 결과가 있으면 상세에서 확인할 수 있어요.'],
  error: ['NLI 실행 오류', '이 주장에 대한 비교 과정에서 모델 실행에 실패했어요. 중립 판정이 아니에요.'],
  supported: ['NLI 지지', '비교한 원문이 이 문장의 내용을 지지했어요. 문장과 원문의 관계예요.'],
  refuted: ['NLI 모순', '비교한 원문이 이 문장의 내용과 충돌했어요. 문장과 원문의 관계예요.'],
  neutral: ['NLI 중립', '원문을 비교했지만 이 문장의 지지나 모순을 확인하지 못했어요.'],
  unknown: ['NLI 기록 확인 불가', '이 주장과 원문에 연결된 모델 결과를 확인할 수 없어요.'],
  demo: ['데모 · NLI 모델 미실행', '이 결과는 실제 NLI 모델의 판정으로 집계하지 않아요.'],
};

function display(kind: Kind, hasComparison = false, confidence: number | null = null): NliExecutionView {
  const [title, detail] = copy[kind];
  return {kind, title, detail, confidence, hasComparison};
}

function relatesToClaim(row: NliExecutionTrace, claim: Claim) {
  const hypothesis = row.input_snapshot?.hypothesis;
  return (typeof hypothesis !== 'string' || !claim.text || hypothesis === claim.text);
}

function isDemo(value?: string) {
  return typeof value === 'string' && /(?:^|[\s_-])(?:mock|heuristic|demo)(?:[\s_-]|$)/i.test(value);
}

export function isWholeModelPrediction(raw: NliRawPrediction | undefined, nliMode?: string): raw is NliRawPrediction & {
  label: VerdictLabel;
  confidence: number;
} {
  if (!raw || raw.processing_failed || raw.input_limit_exceeded || isDemo(nliMode)) return false;
  const kindKnown = raw.label === 'supported' || raw.label === 'refuted' || raw.label === 'neutral';
  const scoreKnown = typeof raw.confidence === 'number' && Number.isFinite(raw.confidence) && raw.confidence > 0 && raw.confidence <= 1;
  const provenance = !isDemo(raw.model) && ((typeof raw.model === 'string' && !!raw.model.trim()) || nliMode === 'transformers');
  return kindKnown && scoreKnown && provenance;
}

function selectEvidence<T extends NliExecutionTrace>(rows: T[], claim: Claim): T[] {
  if (claim.evidenceId) {
    const idMatches = rows.filter(row => row.evidence_id === claim.evidenceId
      && (!row.input_snapshot?.premise || !claim.evidence || row.input_snapshot.premise === claim.evidence));
    if (idMatches.length > 0 || rows.some(row => row.evidence_id)) return idMatches;
  }
  if (claim.evidence?.trim()) {
    const matches = rows.filter(row => row.input_snapshot?.premise === claim.evidence
      && (!claim.source || !row.source || claim.source === row.source));
    if (matches.length > 0 || rows.some(row => row.input_snapshot?.premise)) return matches;
  }
  // A legacy pair may record the model but omit the exact displayed premise.
  // Do not attach a percentage to an unlabeled source or an aggregate verdict.
  return [];
}

/** Present actual body-model execution separately from policy and human verdicts.
 * Never recover missing model probabilities from a legacy decision or review label.
 */
export function getNliExecutionView(claim: Claim, options: Options = {}): NliExecutionView {
  if (isDemo(options.engine) || isDemo(options.nliMode)) return display('demo');
  const original = getAutomaticVerdict(claim);
  const method = original?.verificationMethod ?? claim.verificationMethod;
  const rows = (Array.isArray(claim.relationChecks) ? claim.relationChecks : [])
    .filter(row => !!row && row.evidence_role !== 'auxiliary' && relatesToClaim(row, claim));
  const attempted = rows.filter(row => row.nli_evaluated !== false);
  const comparisons = attempted.flatMap(row =>
    isWholeModelPrediction(row.raw_prediction, options.nliMode) ? [{...row, raw_prediction: row.raw_prediction}] : []);
  const hasComparison = comparisons.length > 0;
  if (attempted.some(row => row.raw_prediction?.processing_failed || row.statute_exception_recheck?.prediction?.processing_failed))
    return display('error', hasComparison);
  const inputLimited = attempted.some(row => row.raw_prediction?.input_limit_exceeded || row.statute_exception_recheck?.prediction?.input_limit_exceeded);
  if (!hasComparison) {
    if (inputLimited) return display('input_limit');
    if (rows.length > 0 && rows.every(row => row.nli_evaluated === false)) return display('not_compared');
    if (options.knownNoComparison === true || (options.nliMode === 'transformers'
        && Array.isArray(claim.relationChecks) && !attempted.length
        && (method === 'insufficient_evidence' || method === 'conflicting_evidence'))) return display('not_compared');
    return display('unknown');
  }
  if (method === 'insufficient_evidence' || method === 'conflicting_evidence'
      || rows.some(row => row.held || row.raw_prediction?.requires_review) || inputLimited) {
    return display('held_after_comparison', true);
  }
  if (!original || method !== 'nli') return display('unknown', true);
  const matching = selectEvidence(comparisons, claim);
  if ((matching.length && matching.some(row => row.raw_prediction.label !== original.label))
      || !comparisons.some(row => row.raw_prediction.label === original.label)) return display('held_after_comparison', true);
  if (!matching.length && comparisons.some(row => row.raw_prediction.label !== original.label)) return display('unknown', true);
  const confidences = new Set(matching.map(row => row.raw_prediction.confidence));
  return display(original.label, true, confidences.size === 1 ? [...confidences][0] : null);
}
