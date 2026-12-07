// Human labels, never NLI confidence, define outcome metrics.
export type EvaluationRow = {kind: "error" | "control" | "insufficient";
  result?: {status: string} | null; error?: string | null;
  human_outcome?: string | null; human_initial_outcome?: string | null};
export function summarizeEvaluation(rows: EvaluationRow[]) {
  const executed = rows.filter(r => r.result != null && !r.error);
  const outcomes = new Set(["correct", "incorrect", "abstained"]);
  const judged = executed.filter(r => outcomes.has(r.human_outcome ?? ""));
  const errors = rows.filter(r => r.kind === "error");
  const controls = rows.filter(r => r.kind === "control");
  const insufficient = judged.filter(r => r.kind === "insufficient");
  const paired = judged.filter(r => outcomes.has(r.human_initial_outcome ?? ""));
  const completed = judged.filter(r => r.result?.status === "completed");
  const corrected = judged.filter(r => r.kind === "error" && r.human_outcome === "correct").length;
  const falseCorrections = judged.filter(r => r.kind === "control" && r.human_outcome === "incorrect").length;
  const held = judged.filter(r => r.human_outcome === "abstained").length;
  const safe = insufficient.filter(r => r.human_outcome === "abstained").length;
  const unsafe = completed.filter(r => r.human_outcome !== "correct").length;
  const fixes = paired.filter(r => r.human_initial_outcome === "incorrect" && r.human_outcome === "correct").length;
  const rate = (n: number, d: number) => d ? n / d : null;
  return {planned: rows.length, executed: executed.length, judged: judged.length,
    api_errors: rows.filter(r => r.error).length, unjudged: executed.length - judged.length,
    error_cases: errors.length, control_cases: controls.length,
    insufficient_cases: rows.filter(r => r.kind === "insufficient").length,
    corrected, false_corrections: falseCorrections, abstained: held,
    correction_rate_planned: rate(corrected, errors.length),
    false_correction_rate_planned: rate(falseCorrections, controls.length),
    correction_rate_judged: rate(corrected, judged.filter(r => r.kind === "error").length),
    false_correction_rate_judged: rate(falseCorrections, judged.filter(r => r.kind === "control").length),
    abstention_rate_judged: rate(held, judged.length), safe_abstentions: safe,
    safe_abstention_rate_judged: rate(safe, insufficient.length),
    judged_completed: completed.length, unsafe_completed: unsafe,
    unsafe_completion_rate_judged: rate(unsafe, completed.length),
    paired_judged: paired.length, demonstrated_fixes: fixes,
    demonstrated_fix_rate: rate(fixes, paired.filter(r => r.human_initial_outcome === "incorrect").length),
    complete: !!rows.length && judged.length === rows.length};
}
