import {getAutomaticVerdict, type PresentableClaim} from './verdictPresentation.ts';

type IssuerReceipt = {url:string;title:string;text:string|null;used_for_nli:false;verified_publisher_clause?:boolean};
type IssuerAudit = {foreign_official_candidates?: IssuerReceipt[]};

export function retainedIssuerSources(status:string, outcome:string|undefined, audits:IssuerAudit[],
  originals: {text:string;source_url?:string|null}[] = []) {
  if (status!=='needs_review' || outcome!=='issuer_original_review') return [];
  const exact = new Map<string, {url:string;title:string;text:string}>();
  for (const audit of audits) for (const row of audit.foreign_official_candidates??[]) {
    if (!row.text?.trim() || row.used_for_nli!==false || row.verified_publisher_clause!==true ||
        !originals.some(e=>e.source_url===row.url && e.text===row.text)) continue;
    try {
      const url=new URL(row.url);
      if (url.protocol!=='https:' || url.username || url.password) continue;
      exact.set(JSON.stringify([row.url,row.text]),{url:url.href,title:row.title,text:row.text});
    } catch {continue;}
  }
  return [...exact.values()];
}

export function unconfirmedQuestionParts(value:unknown):string[] {
  if(!value || typeof value!=='object' || Array.isArray(value))return [];
  const row=value as Record<string,unknown>;
  if(row.method!=='question-conclusion-v56' || row.status!=='partial_supported' || row.requires_review!==true
    || row.source_consistency_only!==true || row.changes_completion_policy!==false || typeof row.question!=='string'
    || !Array.isArray(row.unconfirmed_question_spans) || row.unconfirmed_question_spans.length>5)return [];
  const parts=row.unconfirmed_question_spans;
  if(!parts.every(s=>typeof s==='string' && s.trim() && s.length<=2000 && (row.question as string).includes(s)))return [];
  return [...new Set(parts)] as string[];
}

export function reviewAnswerView(status: string, answer: string,
  claims: (PresentableClaim & {text?: string; claim?: string})[], quality?:unknown) {
  const row=quality && typeof quality==='object' && !Array.isArray(quality) ? quality as Record<string,unknown> : null;
  const findings=row?.requires_revision===true && Array.isArray(row.findings) ? row.findings : [];
  const excluded=new Set(findings.flatMap(v=>v && typeof v==='object' && typeof v.claim==='string' ? [v.claim] : []));
  const separated = status === 'needs_review';
  const supported = separated ? claims.flatMap(row => {
    const model=getAutomaticVerdict(row), text=row.text ?? row.claim;
    // Preserve whole recorded claims only. No regex surgery on negation or
    // conditions, no human label promoted to a model result, no invented prose.
    return model?.label==='supported' && model.confidence>=.8 && typeof text==='string'
      && answer.includes(text) && !excluded.has(text) && !/^\s*(?:예|네|아니요|아니오)(?:[\s.!。,]|$)/.test(text) ? [text] : [];
  }) : [];
  const blocked = new Set(claims.flatMap(row => {
    const model=getAutomaticVerdict(row), text=row.text ?? row.claim;
    return typeof text==='string' && (!model || model.label==='refuted' || model.verificationMethod==='conflicting_evidence') ? [text] : [];
  }));
  const provisional = separated ? claims.flatMap(row => {
    const model=getAutomaticVerdict(row), text=row.text ?? row.claim;
    if (typeof text!=='string' || !text.trim() || !answer.includes(text) || excluded.has(text)
      || [...blocked].some(b => b.trim() && (text.includes(b) || b.includes(text)))
      || /^\s*(?:예|네|아니요|아니오)(?:[\s.!。,]|$)/.test(text)) return [];
    return model && (model.label==='neutral' || (model.label==='supported' && model.confidence<.8)) ? [text] : [];
  }) : [];
  return {separated, supported:[...new Set(supported)], provisional:[...new Set(provisional)].filter(text=>!supported.includes(text))};
}
