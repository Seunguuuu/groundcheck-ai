import type {AutomaticVerdict, HumanDecision} from './verdictPresentation';

const labels = ['supported', 'refuted', 'neutral'];
const object = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;

/** Preserve absent metadata for legacy fallbacks; explicit null stays unknown. */
export function provenanceFromBackend(value: unknown): {
  automaticVerdict?: AutomaticVerdict | null; humanDecision?: HumanDecision | null;
} {
  const source = object(value) ?? {};
  const result: {automaticVerdict?: AutomaticVerdict | null; humanDecision?: HumanDecision | null} = {};
  if (Object.prototype.hasOwnProperty.call(source, 'automatic_verdict')) {
    const original = object(source.automatic_verdict);
    result.automaticVerdict = original && typeof original.label === 'string' && labels.includes(original.label)
      && typeof original.confidence === 'number' && Number.isFinite(original.confidence)
      && original.confidence >= 0 && original.confidence <= 1 && typeof original.explanation === 'string'
      ? {label: original.label as AutomaticVerdict['label'], confidence: original.confidence,
        explanation: original.explanation,
        verificationMethod: typeof original.verification_method === 'string' ? original.verification_method : undefined,
        probabilities: object(original.probabilities) as AutomaticVerdict['probabilities']} : null;
  }
  if (Object.prototype.hasOwnProperty.call(source, 'human_decision')) {
    const human = object(source.human_decision);
    result.humanDecision = human && typeof human.label === 'string' && labels.includes(human.label)
      && typeof human.comment === 'string' ? {label: human.label as HumanDecision['label'], comment: human.comment} : null;
  }
  return result;
}
