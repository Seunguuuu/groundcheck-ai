export const nliLabels = ["supported", "refuted", "neutral"] as const;
export type NLILabel = typeof nliLabels[number];
export type ReviewRow = {id: string; family: string; category: "event" | "number" | "negation" | "classification";
  premise: string; hypothesis: string; reviewer_a: string; reviewer_b: string;
  label_a: NLILabel | ""; label_b: NLILabel | ""; note: string; prediction?: NLILabel | ""; label?: NLILabel};
export type ReviewPlan = {version: string; cases: ReviewRow[]; locked?: boolean; dataset_sha256?: string; locked_at?: string};
const categories = ["event","number","negation","classification"];
export function parseReviewPlan(value: unknown): ReviewPlan {
  if (!value || typeof value !== "object" || !("cases" in value) || !Array.isArray(value.cases)
      || !value.cases.length || value.cases.length > 1000) throw new Error("1~1000개 cases가 필요합니다.");
  const ids = new Set<string>();
  for (const row of value.cases) {
    if (!row || typeof row !== "object" || ["id","family","premise","hypothesis"].some(k => typeof row[k] !== "string" || !row[k].trim())
        || !categories.includes(row.category) || ids.has(row.id)) throw new Error("문장 형식·범주·중복 ID를 확인하세요.");
    for (const key of ["reviewer_a","reviewer_b","note"]) if (row[key] !== undefined && typeof row[key] !== "string") throw new Error("검수자·의견 형식 오류");
    for (const key of ["label_a","label_b","prediction"]) if (row[key] !== undefined && !["",...nliLabels].includes(row[key])) throw new Error("NLI 라벨 형식 오류");
    ids.add(row.id);
  }
  const input = value as ReviewPlan;
  return {...input, version: typeof input.version === "string" ? input.version : "imported",
    cases: input.cases.map(r => ({...r, reviewer_a:r.reviewer_a ?? "",reviewer_b:r.reviewer_b ?? "",
      label_a:r.label_a ?? "",label_b:r.label_b ?? "",note:r.note ?? ""}))};
}
export function adjudicated(row: ReviewRow) {
  return !!row.reviewer_a.trim() && !!row.reviewer_b.trim()
    && row.reviewer_a.trim().toLowerCase() !== row.reviewer_b.trim().toLowerCase()
    && !!row.label_a && row.label_a === row.label_b;
}
export function summarizeReview(rows: ReviewRow[]) {
  const reviewed = rows.filter(adjudicated);
  const measured = reviewed.filter(r => !!r.prediction);
  const negatives = measured.filter(r => r.label_a !== "supported");
  const divide = (n: number,d: number) => d ? n/d : null;
  return {planned:rows.length,agreed:reviewed.length,
    disagreements:rows.filter(r => r.label_a && r.label_b && r.label_a !== r.label_b).length,
    measured:measured.length, accuracy:divide(measured.filter(r => r.prediction===r.label_a).length,measured.length),
    false_support_rate:divide(negatives.filter(r => r.prediction==="supported").length,negatives.length),
    by_category:categories.map(category => {const cases=measured.filter(r => r.category===category); return {category,n:cases.length,
      errors:cases.filter(r=>r.prediction!==r.label_a).length,error_rate:divide(cases.filter(r=>r.prediction!==r.label_a).length,cases.length)};})};
}
