// Offline diagnosis only: does not call any API or modify raw runs/reviewer labels.
import fs from 'node:fs';
import path from 'node:path';

const input = 'test-results/recovery-no-answer-v19-20261025';
const output = 'outputs/no-answer-diagnosis-20261025';
const records = fs.readdirSync(input).filter(f => /^R\d+\.json$/.test(f))
  .sort().map(f => JSON.parse(fs.readFileSync(path.join(input, f), 'utf8')));
const groups = { source_policy: [], no_selected_passage: [], internal_error: [], structural_fallback: [] };
const details = records.filter(x => x.result.status === 'no_claims').map(x => {
  const retrieval = x.result.answer_coverage.retrieval;
  const last = retrieval.at(-1);
  const semantic = last.semantic_relevance;
  const group = semantic?.status === 'failed' ? 'internal_error'
    : semantic?.status === 'selected' && last.selected === 0 && last.rejected?.length ? 'source_policy'
    : semantic?.status === 'held' ? 'no_selected_passage' : 'structural_fallback';
  groups[group].push(x.id);
  return { id: x.id, question: x.question, group, query: last.query,
    retrievedCandidates: last.candidates, semanticCandidates: semantic?.candidates ?? null,
    semanticStatus: semantic?.status ?? null, semanticSelected: semantic?.selected ?? null,
    acceptedEvidence: last.selected, verdictCount: x.result.verdicts.length,
    errorType: semantic?.error_type ?? null,
    sourceErrors: last.search_diagnostics?.source_errors ?? [],
    rejected: last.rejected ?? [], questionPlan: x.result.answer_coverage.question_plan };
});
const allFinalSourceErrors = records.map(x => ({ id: x.id,
  status: x.result.status,
  errors: x.result.answer_coverage.retrieval.flatMap(r => r.search_diagnostics?.source_errors ?? []) }));
const summary = { scope: '42 previously unanswered questions, latest retry only',
  inputRecords: records.length, stillNoAnswer: details.length,
  groups, allHaveSearchCandidates: details.every(x => x.retrievedCandidates > 0),
  allHaveZeroFinalVerdicts: details.every(x => x.verdictCount === 0),
  semanticCapReached: details.filter(x => x.semanticCandidates === 24).length,
  heldNewsAdapterErrors: details.filter(x => x.sourceErrors.includes('news:URLError')).length,
  all42FinalRetrievalNewsAdapterErrors: allFinalSourceErrors.filter(x => x.errors.includes('news:URLError')).length,
  limitations: ['Final-stage groups are not a causal counterfactual experiment.',
    'held conflates no relevant passage and invalid selector output.',
    'ClientError has no stored HTTP status/message; exact cause is unknown.',
    'Candidate cap saturation does not establish that increasing it would recover an answer.',
    'No new API requests, answer changes, human labels or factual accuracy estimates.'],
  details, allFinalSourceErrors };
fs.mkdirSync(output, { recursive: true });
fs.writeFileSync(path.join(output, '근거부족_진단집계.json'), JSON.stringify(summary, null, 2) + '\n');
console.log(JSON.stringify({ ...summary, details: undefined, allFinalSourceErrors: undefined }, null, 2));
