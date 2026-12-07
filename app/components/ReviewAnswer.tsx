import {retainedIssuerSources,reviewAnswerView,unconfirmedQuestionParts} from '../lib/reviewAnswerView';
import {getHumanDecision, type PresentableClaim} from '../lib/verdictPresentation';
import {humanReviewHeading,humanReviewSummary} from '../lib/humanReviewSummary';
import type {AnswerCoverage,QuestionEvidence} from './RevisionTimeline';
import {ResultEvidencePreview, safeEvidenceHref, type PreviewEvidence} from './ResultEvidencePreview';

export type AnswerPresentation={method:string;changes_completion_policy:false;source_policy_review:boolean;conflict_review:boolean;
  supported:{claim:string;source_url:string;quote:string}[];pending_claims:string[];
  review_direct_support?:{claim:string;source_url:string;quote:string}[];
  recovered_quote?:{quote:string;source_url:string;requires_review:true};
  intent_partial_answer?:{quotes:{quote:string;source_url:string}[];held_intents:{intent_key:string;label:string}[]};
  question_conclusion?:{direction:'yes'|'no';proposition:string;method:'direct_nli'|'taxonomic_comparison';source_url?:string}|null};

type AnswerClaim = PresentableClaim & {text?:string;claim?:string;evidence?:string;source?:string;sourceUrl?:string|null};

const reviewReasonText:Record<string,string> = {
  search_no_results:'검색에서 확인할 원문을 찾지 못했어요.',
  no_direct_evidence:'검색은 됐지만 질문에 직접 답하는 근거를 확인하지 못했어요.',
  no_adopted_evidence:'답변을 확인하는 데 쓸 원문을 확보하지 못했어요.',
  scope_mismatch:'질문과 원문의 적용 조건이 같은지 추가 확인이 필요해요.',
  scope_or_input_hold:'원문의 범위나 비교에 필요한 조건을 추가 확인해야 해요.',
  nli_neutral:'원문과 비교했지만 지지나 모순을 확정하지 못했어요.',
  nli_processing_error:'NLI 비교가 실패했어요. 확보한 원문은 확인할 수 있어요.',
  processing_or_provider_error:'검색 또는 처리 서비스에 문제가 있었어요.',
  evidence_conflict:'근거 간 내용이 충돌해 자동으로 확정하지 않았어요.',
  draft_disagreement:'처음 답변의 방향과 직접 근거가 달라 비교가 필요해요.',
  body_recheck_required:'질문의 방향과 별개로 답변의 일부 문장을 더 확인해야 해요.',
};

export function ReviewAnswer({status,answer,claims,quality,questionScope,presentation,stopReason,coverage,questionEvidence,completionKind}: {status:string;answer:string;quality?:unknown;questionScope?:unknown;presentation?:AnswerPresentation;stopReason?:string;
  coverage?:AnswerCoverage;questionEvidence?:QuestionEvidence[];
  claims:AnswerClaim[];completionKind?:string}) {
  const view=reviewAnswerView(status,answer,claims,quality);
  const pending=unconfirmedQuestionParts(questionScope);
  const split=presentation?.method==='split-answer-evidence-v135'&&presentation.changes_completion_policy===false ? presentation : undefined;
  const confirmed=split?.question_conclusion;
  const confirmedLink=safeEvidenceHref(confirmed?.source_url);
  const recovered=split?.recovered_quote;
  const intentPartial=split?.intent_partial_answer;
  const issuerSources=retainedIssuerSources(status,coverage?.evidence_pipeline?.outcomes?.direct_evidence_state,
    [...(coverage?.retrieval??[]),...(coverage?.supplemental_research??[])],questionEvidence);
  const issuerComparison=coverage?.issuer_nli?.method==='issuer-clause-nli-v148' ? coverage.issuer_nli : undefined;
  const verified=split ? view.supported.filter(text=>split.supported.some(row=>row.claim===text)) : view.supported;
  const questionsHeld=confirmed ? [] : pending;
  const progress=coverage?.verification_progress;
  const officialSearchError=progress?.bottleneck==='processing_or_provider_error'
    && progress.search_observation?.official_recall_error===true;
  const attached=questionEvidence??[];
  const sourceTitle=(url?:string|null)=>attached.find(row=>row.source_url===url)?.source;
  const humanHeading=status==='completed' ? humanReviewHeading(claims,completionKind) : null;
  if (humanHeading) {
    const summary=humanReviewSummary(claims);
    const reviewed=claims.map(claim=>({claim,text:claim.text??claim.claim,label:getHumanDecision(claim)?.label}));
    const blocked=reviewed.filter(row=>row.label!=='supported').flatMap(row=>row.text?.trim()?[row.text]:[]);
    const supported=[...new Set(reviewed.flatMap(row=>row.label==='supported' && row.text?.trim() &&
      answer.includes(row.text) && !blocked.some(text=>row.text!.includes(text)||text.includes(row.text!)) ? [row.text] : []))];
    const refuted=[...new Set(reviewed.flatMap(row=>row.label==='refuted' && row.text?.trim() ? [row.text] : []))];
    const reviewSources=[
      ...reviewed.filter(row=>row.label).map(({claim})=>({url:claim.sourceUrl,title:claim.source,quote:claim.evidence,
        note:'검수 대상 문장에 연결된 원문 · 판정과 별도'})),
      ...attached.map(row=>({url:row.source_url,title:row.source,quote:row.text,note:'질문에 연결해 보관한 원문 · 판정과 별도'})),
    ];
    return <section className="result-answer-body" aria-label="사람 검수 결과">
      {!!summary.refuted && <p className="result-answer-reason"><strong>사람이 모순으로 판정한 문장 {summary.refuted}건</strong> · 원본을 검수한 결과이며, 답변을 정정한 것은 아니에요.</p>}
      {!!summary.neutral && <p className="result-answer-reason">중립 {summary.neutral}건 · 원본 중 확정되지 않은 문장이 있어요.</p>}
      {summary.reviewed<summary.total && <p className="result-answer-reason">판정을 확인할 수 없는 문장 {summary.total-summary.reviewed}건은 별도로 남겼어요.</p>}
      {!summary.total && <p>저장된 문장별 사람 판정을 확인할 수 없어요.</p>}
      {!!supported.length && <div className="result-answer-text"><h4>사람이 지지한 문장</h4>
        {supported.map(text=><p key={text}>{text}</p>)}
      </div>}
      <ResultEvidencePreview sources={reviewSources}/>
      <details>
        <summary>검수 대상 원본 답변 보기</summary>
        <p>이 내용은 검수에 사용한 원본이며, 수정되거나 검증된 답변이 아니에요.</p>
        {!!refuted.length && <div><h4>사람이 모순으로 판정한 원본 문장</h4>
          <ul>{refuted.map(text=><li key={text}>{text}</li>)}</ul>
        </div>}
        <blockquote>{answer}</blockquote>
      </details>
    </section>;
  }
  const sources:PreviewEvidence[]=[
    ...issuerSources.map(row=>({url:row.url,title:row.title,quote:row.text,
      note:issuerComparison?'공식 원문 · 문장 비교 기록 있음':'공식 원문 · NLI 비교에 사용하지 않음'})),
    ...(recovered?[{url:recovered.source_url,title:sourceTitle(recovered.source_url),quote:recovered.quote,note:'채택된 발췌 원문 · 검수 필요'}]:[]),
    ...(intentPartial?.quotes??[]).map(row=>({url:row.source_url,title:sourceTitle(row.source_url),quote:row.quote,note:'충돌하지 않은 항목의 원문 · 일부만 확인'})),
    ...(split?.supported??[]).filter(row=>verified.includes(row.claim)).map(row=>({url:row.source_url,title:sourceTitle(row.source_url),quote:row.quote,note:'이 답변 문장과 비교한 원문'})),
    ...(split?.review_direct_support??[]).map(row=>({url:row.source_url,title:sourceTitle(row.source_url),quote:row.quote,note:'답변 일부를 지지한 원문 · 전체는 미확정'})),
    ...claims.filter(row=>!split?.conflict_review && (status==='completed' || verified.includes(row.text??row.claim??'')))
      .map(row=>({url:row.sourceUrl,title:row.source,quote:row.evidence,note:'답변 문장에 연결된 원문'})),
    ...attached.map(row=>({url:row.source_url,title:row.source,quote:row.text,note:'질문에 연결해 보관한 원문 · 채택과 판정은 별도'})),
  ];
  if (status==='no_claims' || status==='abstained') return <section className="result-answer-body" aria-label="사실 답변 보류">
    <h4>{officialSearchError?'공식 원문 검색 오류로 답변을 보류했어요':'확정할 사실 답변이 없어 보류했어요'}</h4>
    <p>{officialSearchError?'검색 서비스 오류로 원문 확인을 마치지 못했어요. 근거가 없거나 주장이 틀렸다고 판단한 것은 아니에요.':answer}</p>
    {officialSearchError ? (stopReason || answer) && <details><summary>저장된 종료 안내 보기</summary><p>{stopReason || answer}</p></details>
      : stopReason && stopReason!==answer && <details><summary>답변이 보류된 이유 보기</summary><p>{stopReason}</p></details>}
    <ResultEvidencePreview sources={sources}/>
  </section>;
  if (!view.separated) return <section className="result-answer-body" aria-label={completionKind==='automatic_verified'?'검증 답변':'처리된 답변'}>
    <p className="result-answer-text">{answer}</p>
    <ResultEvidencePreview sources={sources}/>
  </section>;
  const quotes=intentPartial?.quotes.map(row=>row.quote)??(recovered ? [recovered.quote] : []);
  const visible=verified.length ? verified : quotes.length ? quotes : view.provisional;
  const title=verified.length ? '근거로 확인한 답변 일부' : quotes.length ? '답변 대신 확보한 원문' : '생성된 참고 답변 · 검증 미확정';
  const bottleneck=coverage?.verification_progress?.bottleneck??'';
  const reason=reviewReasonText[bottleneck] ?? (issuerSources.length
    ? '공식 원문을 확보했어요. 같은 조건과 예외가 적용되는지 사람의 확인이 필요해요.'
    : intentPartial?'일부 항목의 근거가 충돌해 그 부분은 자동 확정하지 않았어요.'
    :'원문만으로 답변 전체를 확정하지 못했어요.');
  const rawNotShown=answer.trim()!==visible.join(' ').trim();
  return <section className="result-answer-body" aria-label="검수 필요 답변의 분리 표시">
    {visible.length ? <div className="result-answer-text"><h4>{title}</h4>
      {visible.map((row,i)=><p key={i}>{row}</p>)}</div>
      : <p>충분히 지지된 완결 문장을 확인하지 못했습니다.</p>}
    <p className="result-answer-reason">{reason}</p>
    <ResultEvidencePreview sources={sources}/>
    {confirmed && <details><summary>원래 주장에 대한 별도 판정: {confirmed.direction==='no'?'반박':'지지'}</summary>
      <p>{confirmed.proposition} · {confirmed.method==='taxonomic_comparison'?'분류 목록 대조 · 직접 NLI 아님':'원래 문장과 근거의 직접 NLI 대조'}</p>
      {confirmedLink && <a href={confirmedLink} target="_blank" rel="noopener noreferrer">판정에 사용한 원문 ↗</a>}
      <small>원래 주장 판정과 답변 본문 전체의 검증은 별개입니다.</small>
    </details>}
    {!!questionsHeld.length && <details aria-label="질문의 최종 결론 미확정"><summary>질문의 최종 결론 · 미확정</summary>
      {questionsHeld.map((part,i)=><p key={i}>{part}</p>)}
      <small>한계 안내이며 새로운 사실 판정이 아닙니다.</small>
    </details>}
    {intentPartial?.held_intents.length ? <details><summary>검수가 필요한 질문 항목</summary>
      <p>{intentPartial.held_intents.map(i=>i.label).join(' / ')}</p>
    </details> : null}
    {rawNotShown && <details><summary>원본 생성 답변 보기 · 미확정 내용 포함</summary>
      <p>{answer}</p><small>이 내용 전체가 검증된 답변은 아닙니다.</small>
    </details>}
  </section>;
}
