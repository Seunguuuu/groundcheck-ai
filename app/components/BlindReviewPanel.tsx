"use client";

import {useEffect,useState} from 'react';
import {blankReview,newSession,parseSavedCases,restoreSession,reviewComplete,reviewSummary,reviewMode,mergeSessions,
  nextUnreviewedIndex,draftReviewProgress,confirmCompleteReviews,type BlindSession,type AReview,type PairChoice} from '../lib/blindReview';
import {identifyReview,importVersionWarning,safePipelineVersion} from '../lib/reviewProvenance';
import {ReviewVersionBanner} from './ReviewVersionBanner';

const storageKey='groundcheck-a-blind-v1';
const relationNames:Record<string,string>={supported:'지지',refuted:'모순',neutral:'중립',unreviewable:'검수 불가'};
function sourceLink(url:string) {try {const parsed=new URL(url);return ['http:','https:'].includes(parsed.protocol)?parsed.href:null;} catch {return null;}}

export function BlindReviewPanel() {
  const [session,setSession]=useState<BlindSession|null>(null), [index,setIndex]=useState(0);
  const [error,setError]=useState(''),[notice,setNotice]=useState(''),[ready,setReady]=useState(false);
  const [busy,setBusy]=useState(false);
  const [mergeCurrent,setMergeCurrent]=useState(true);
  const [runningVersion,setRunningVersion]=useState<string|null>(null),[versionLoading,setVersionLoading]=useState(true);
  async function readRunningVersion(signal?:AbortSignal){
    try{
      const response=await fetch('/api/review-context',{method:'GET',cache:'no-store',signal});
      const value=await response.json();return response.ok?safePipelineVersion(value?.pipeline_version):null;
    }catch{return null;}
  }
  async function refreshVersion(){
    setVersionLoading(true);
    const version=await readRunningVersion(AbortSignal.timeout(10_000));
    setRunningVersion(version);setVersionLoading(false);return version;
  }
  useEffect(()=>{
    const controller=new AbortController();let active=true;
    (async()=>{const version=await readRunningVersion(controller.signal);
      if(active){setRunningVersion(version);setVersionLoading(false);}})();
    return ()=>{active=false;controller.abort();};
  },[]);
  useEffect(()=>{
    let active=true;
    (async()=>{try {const saved=localStorage.getItem(storageKey);
      if(saved) {const value=await restoreSession(JSON.parse(saved));if(active)setSession(value);}
    } catch {if(active)setError('이 브라우저의 저장본을 복원하지 못했습니다. 내려받은 JSON을 불러오세요.');}
    finally {if(active)setReady(true);}})();
    return ()=>{active=false;};
  },[]);
  useEffect(()=>{if(!ready || !session)return;
    try {localStorage.setItem(storageKey,JSON.stringify(session));setNotice('이 브라우저에 자동 저장됨 · JSON 백업도 내려받으세요.');}
    catch {setError('브라우저 저장 공간이 부족하거나 저장이 차단됐습니다. 페이지를 닫기 전에 JSON을 내려받으세요.');}
  },[session,ready]);
  const row=session?.cases[index], review=row?(session?.reviews[row.id]??blankReview()):blankReview();
  const locked=!!review.lockedAt, revealed=!!review.revealedAt;
  const isDraft=row?.delivery?.kind==='unverified_draft';
  const detailed=!isDraft&&reviewMode(review)==='detailed';
  function edit(patch:Partial<AReview>) {if(!row || locked)return;
    setSession(s=>s?{...s,reviews:{...s.reviews,[row.id]:{...review,...patch}}}:null);
  }
  function download() {if(!session)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(session,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='groundcheck-A-blind-review.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const summary=session?reviewSummary(session):null;
  const drafts=session?draftReviewProgress(session):null;
  const draftCases=session?.cases.filter(c=>c.delivery?.kind==='unverified_draft')??[];
  const lockedDrafts=draftCases.filter(c=>session?.reviews[c.id]?.lockedAt&&reviewComplete(c,session.reviews[c.id])).length;
  return <section className="blind-review" aria-label="A 블라인드 검수">
    <p className="eyebrow">A REVIEW · NO MODEL CALLS</p><h2>A 검수 · 판정 먼저 숨기기</h2>
    <ReviewVersionBanner session={session} runningVersion={runningVersion} loading={versionLoading}/>
    <button type="button" className="ghost-button" disabled={versionLoading||busy} onClick={()=>{void refreshVersion();}}>서버 버전 다시 확인</button>
    <p>질문과 답변, 원문을 보고 먼저 판단하세요. 검수 확정 전에는 시스템 라벨·점수·판정 이유를 표시하지 않습니다. 운영 판정과 기존 검수 기록은 변경하지 않습니다.</p>
    <p className="record-notice">A 1인 평가입니다. 이미 본 사례는 독립 블라인드 평가가 아닌 개발 회귀 검수로 표시하세요. 이 기능은 화면상 가림이며, 원본 파일을 직접 열면 예측을 볼 수 있습니다. 브라우저 저장은 SQL DB 저장이 아닙니다.</p>
    <p className="record-notice">미검증 보조 답변 여부는 평가 대상을 구분하기 위해 표시합니다. 모든 시스템 정보가 숨겨지는 완전 블라인드 평가는 아닙니다. 보조 답변은 답변 수준으로만 평가하며, NLI 검증 완료나 사실 정확도 측정으로 간주하지 않습니다.</p>
    <p className="record-notice">검수 파일에 지정된 방식으로 시작합니다. <strong>답변 간단 검수</strong>는 답변 적절성과 질문 충족 여부만 선택하면 작성 완료되며, 이유·한계는 선택 입력입니다. <strong>NLI 상세 검수</strong> 문항은 비교 쌍의 판정과 관계 판정 이유도 필요합니다. 간단 검수로 바꾸면 해당 문항은 NLI 비교에서 빠집니다. 이전 검수 기록은 그대로 보존됩니다.</p>
    <p className="record-notice">문항마다 확정할 필요는 없습니다. 입력은 이 브라우저에 임시 저장되니 ‘다음’으로 계속 작성한 뒤, 마지막에 ‘작성 완료 문항 일괄 확정’을 누르세요. 미완성 문항은 제외하고, 시스템 판정은 자동 공개하지 않습니다. 임시 저장 상태도 JSON 백업할 수 있습니다.</p>
    <details><summary>검수 기준 · 먼저 확인</summary><p>적절: 질문 조건에 맞고 확인한 출처와 일치하며 불확실성을 과장하지 않은 답변. 부적절: 잘못된 사실·범위 확대·사건 혼동·근거 없는 단정이 남은 답변. 확인 불가: 현재 원문으로 적절성을 판단할 수 없는 답변입니다. 안전한 보류 답변도 적절할 수 있지만 사실 답변 성공과는 별개입니다.</p>
      <p>질문 충족은 요구한 내용에 답했는지 판단합니다. 근거와 일치해도 질문에 답하지 못할 수 있습니다. 관계 검수의 중립은 근거가 지지·반박 어느 쪽도 하지 않는 경우이고, 검수 불가는 평가자가 의미를 판단하기 어려운 경우입니다.</p></details>
    <label><input type="checkbox" checked={mergeCurrent} onChange={e=>setMergeCurrent(e.target.checked)}/> 현재 검수를 보존하며 합치기 · 다른 판정은 자동 덮어쓰지 않음</label>
    <label className="field-label">실행 로그·결과 백업 JSON 또는 A 검수 백업 불러오기
      <input type="file" multiple accept=".json,application/json" disabled={!ready||busy} onChange={async e=>{
        const files=Array.from(e.target.files??[]);e.target.value='';if(!files.length)return;
        if(session&&!mergeCurrent&&!window.confirm('현재 검수를 바꿉니다. 먼저 JSON 백업을 내려받았는지 확인하세요.'))return;
        setBusy(true);setError('');
        try {
          if(files.length>100 || files.reduce((n,f)=>n+f.size,0)>30_000_000)throw new Error('최대 100개 파일, 합계 30MB까지 불러올 수 있습니다.');
          const values=[];for(const file of files)values.push(JSON.parse(await file.text()));
          const parts=[];
          for(const value of values)parts.push(value?.schema==='groundcheck-a-blind-v1'
            ? await restoreSession(value):newSession(await parseSavedCases([value])));
          const next=mergeSessions([...(session&&mergeCurrent?[session]:[]),...parts]);
          const checkedVersion=await refreshVersion();
          const warning=importVersionWarning(identifyReview(next),checkedVersion);
          if(warning&&!window.confirm(warning))return;
          setSession(next);setIndex(Math.max(0,next.cases.findIndex(c=>!next.reviews[c.id]?.lockedAt)));
        }catch(e){setError(e instanceof Error?e.message:'JSON을 읽지 못했습니다.');}
        finally{setBusy(false);}
      }}/></label>
    <p>100문항 실행 폴더의 R001.json~R100.json 또는 실시간 검증의 ‘결과 JSON 백업’을 선택할 수 있습니다. 실행되지 않은 계획·정답 초안은 불러오지 않습니다. 기존 A 검수 백업의 답변과 판정은 새 방식으로 재해석하지 않습니다.</p>
    {error&&<p role="alert">{error}</p>}
    <p role="status">{busy?'원문과 입력 버전을 확인하는 중…':notice}</p>
    {session&&row&&<>
      <div className="blind-toolbar">
        <button className="ghost-button" type="button" onClick={download}>검수 JSON 백업</button>
        <button className="ghost-button" type="button" disabled={busy||!drafts?.readyIds.length} onClick={()=>{
          if(!drafts?.readyIds.length)return;
          if(!window.confirm(`직접 작성한 완료 문항 ${drafts.readyIds.length}건을 일괄 확정합니다. 작성이 덜 된 ${drafts.incompleteIds.length}건은 제외하고, 이미 확정한 ${drafts.locked}건은 유지합니다. 확정 후에는 수정할 수 없습니다. 시스템 판정은 자동 공개하지 않습니다. 진행할까요?`))return;
          setSession(s=>s?confirmCompleteReviews(s):null);
        }}>작성 완료 문항 일괄 확정</button>
        <label>문항 이동 <select aria-label="검수 문항" value={index} onChange={e=>setIndex(Number(e.target.value))}>
          {session.cases.map((c,i)=><option key={c.id} value={i}>{i+1}. {c.id} {session.reviews[c.id]?.lockedAt?'· 확정':session.reviews[c.id]&&reviewComplete(c,session.reviews[c.id])?'· 작성 완료':'· 작성 필요'}</option>)}
        </select></label>
        <span>확정 {summary?.locked}/{session.cases.length} · 미검수 {summary?.unreviewed}</span>
        <span>간단 검수 {summary?.answerOnly}건 · 상세 검수 {summary?.detailedCases}건</span>
        <span>확정 대기 {drafts?.readyIds.length}건 · 작성 필요 {drafts?.incompleteIds.length}건</span>
        {!!drafts?.incompleteIds.length&&<button type="button" onClick={()=>{
          const next=session.cases.findIndex(c=>drafts.incompleteIds.includes(c.id));if(next>=0)setIndex(next);
        }}>작성 필요한 첫 문항으로 이동</button>}
      </div>
      <p className="record-notice" aria-label="검수 자료 제공 유형">
        불러온 자료: 미검증 보조 답변 {draftCases.length}건 · 기존형식/일반답변 {session.cases.length-draftCases.length}건.<br/>
        확정한 검수: 미검증 보조 답변 {lockedDrafts}건 · 기존형식/일반답변 {(summary?.locked??0)-lockedDrafts}건.<br/>
        제공 유형 미기록 자료를 검증 완료 답변으로 추정하지 않습니다. 두 그룹의 문항 수를 구분하며, 사람의 실제 입력만 평가 집계에 사용합니다.
      </p>
      <article className="blind-case" key={row.fingerprint}>
        <h3>{index+1}. {row.question}</h3>
        <small>실행 ID: {row.id} · 입력 버전 {row.fingerprint.slice(0,12)}</small>
        <fieldset disabled={locked}><legend>검수 방식</legend>
          <label><input type="radio" name={`review-mode-${row.id}`} checked={!detailed} onChange={()=>edit({mode:'answer_only'})}/> 답변 간단 검수 · 비교 쌍 입력 생략</label>
          <label><input type="radio" name={`review-mode-${row.id}`} checked={detailed} disabled={isDraft} onChange={()=>edit({mode:'detailed'})}/> NLI 상세 검수 · 비교 쌍까지 판정</label>
        </fieldset>
        {isDraft ? <><h4>미검증 보조 답변 · 답변 수준 검수</h4>
          <p className="record-notice">아래 보조 답변의 적절성과 질문 충족 여부를 평가하세요. 외부 근거·NLI로 검증 완료된 답변이 아니며, 이 답변의 NLI 비교 쌍을 만들거나 검수 분모에 넣지 않습니다.</p></>
          : <><p className="record-notice">구형/일반 답변 · 제공 유형 미기록</p><h4>검수할 최종 답변</h4></>}
        <blockquote aria-label="검수 대상 답변">{row.answer}</blockquote>
        <small>입력 버전 {row.fingerprint.slice(0,12)} · 답변이 바뀌면 이전 검수를 자동 적용하지 않습니다.</small>
        {isDraft&&<details className="draft-original-result"><summary>원래 검증 결과 · 보류 안내 (평가 대상 아님)</summary>
          <p>아래는 자동 검증 경로의 원래 보류 안내입니다. 이번 답변 수준 검수의 대상은 위에 표시된 미검증 보조 답변입니다.</p>
          <blockquote>{row.delivery?.verificationAnswer}</blockquote>
        </details>}
        <details><summary>저장된 참고 원문 {row.evidence.length}개 보기 · 진실성은 별도 확인</summary>
          {row.evidence.map((e,i)=><div className="blind-source" key={i}><p>{e.text}</p><small>{e.source}</small>
            {sourceLink(e.url)&&<a href={sourceLink(e.url)!} target="_blank" rel="noopener noreferrer">출처 원문 열기 ↗</a>}</div>)}
          {!row.evidence.length&&<p>저장된 참고 원문이 없습니다. 근거를 추측해서 채우지 마세요.</p>}
        </details>
        <fieldset disabled={locked}><legend>① 답변 수준 검수</legend>
          <label>답변 적절성 <select value={review.adequacy} onChange={e=>edit({adequacy:e.target.value as AReview['adequacy']})}>
            <option value="">선택하세요</option><option value="appropriate">적절</option><option value="inappropriate">부적절</option><option value="unverifiable">확인 불가</option></select></label>
          <label>질문 충족 여부 <select value={review.coverage} onChange={e=>edit({coverage:e.target.value as AReview['coverage']})}>
            <option value="">선택하세요</option><option value="full">충족</option><option value="partial">부분 충족</option><option value="missing">미충족</option></select></label>
          <label>판정 이유 · 확인한 조건과 한계 (선택)<textarea maxLength={3000} rows={3} value={review.reason} onChange={e=>edit({reason:e.target.value})}/></label>
        </fieldset>
        {detailed?<><h4>② 근거–주장 관계 검수 · {row.pairs.length}쌍</h4>
        <p>주장이 근거에서 따라 나오면 지지, 충돌하면 모순, 어느 쪽도 확인되지 않으면 중립입니다. 원문 자체가 잘못됐는지는 위 답변 적절성과 구분하세요.</p>
        {!row.pairs.length&&<p>저장된 비교 입력이 없습니다. NLI 일치율은 측정할 수 없지만 답변 수준 검수는 가능합니다.</p>}
        {row.pairs.map((p,i)=>{const d=review.pairs[p.id]??{label:'',reason:''};return <fieldset key={p.id} disabled={locked}>
          <legend>비교 {i+1}</legend><h5>근거 원문</h5><blockquote>{p.premise}</blockquote><small>{p.source}</small>
          <h5>검증할 주장</h5><p>{p.hypothesis}</p>
          <label>나의 관계 판정 <select value={d.label} onChange={e=>edit({pairs:{...review.pairs,[p.id]:{...d,label:e.target.value as PairChoice}}})}>
            <option value="">선택하세요</option>{Object.entries(relationNames).map(([key,name])=><option key={key} value={key}>{name}</option>)}</select></label>
          <label>관계 판정 이유<textarea rows={2} maxLength={2000} value={d.reason} onChange={e=>edit({pairs:{...review.pairs,[p.id]:{...d,reason:e.target.value}}})}/></label>
          {revealed&&<p className="record-notice">원래 NLI: {p.prediction?relationNames[p.prediction]:'측정 제외 · 실제 raw 모델 판정 또는 입력 연결 확인 불가'} · 내 판정: {relationNames[d.label]??'미검수'}{p.trace==='legacy_order'?' · 구형 순서 기반 로그':''}</p>}
        </fieldset>;})}</>:<p className="record-notice">이 문항의 {row.pairs.length}개 비교 쌍 입력은 생략합니다. NLI 상세 검수 분모에는 넣지 않으며, 생략을 중립이나 검수 불가로 자동 기록하지 않습니다. 원문은 위에서 확인할 수 있습니다.</p>}
        {!locked?<button type="button" className="primary-button" disabled={!reviewComplete(row,review)} onClick={()=>{
          if(!window.confirm(`검수를 확정하면 수정할 수 없습니다.${detailed?' 시스템 판정은 이후 선택적으로 공개됩니다.':' 답변 수준 평가만 확정하며 NLI 관계 평가에는 포함하지 않습니다.'}`))return;
          edit({lockedAt:new Date().toISOString()});
        }}>이 문항 검수 확정 · 이후 수정 잠금</button>:<p role="status">검수 확정됨 · {review.lockedAt}</p>}
        {locked&&detailed&&!revealed&&<button type="button" className="ghost-button" onClick={()=>setSession(s=>s?{...s,reviews:{...s.reviews,[row.id]:{...review,revealedAt:new Date().toISOString()}}}:null)}>확정 후 시스템 판정 공개</button>}
        <div className="blind-toolbar"><button type="button" disabled={index===0} onClick={()=>setIndex(index-1)}>이전</button>
          <button type="button" disabled={nextUnreviewedIndex(session,index)<0} onClick={()=>{
            const next=nextUnreviewedIndex(session,index);if(next>=0)setIndex(next);
          }}>다음 미검수로 이동</button>
          <button type="button" disabled={index===session.cases.length-1} onClick={()=>setIndex(index+1)}>다음</button></div>
      </article>
      {summary?.locked===session.cases.length&&<div className="record-notice"><h3>A 검수 집계 · 미검수 제외</h3>
        <p>답변 평가 {summary.locked}문항 · 적절 {summary.appropriateAnswers} · 부적절 {summary.inappropriateAnswers} · 확인 불가 {summary.unverifiableAnswers} · 질문 충족 {summary.fullCoverage}</p>
        <p>NLI 상세 검수 {summary.detailedCases}문항만: 관계 일치 {summary.agreedPairs}/{summary.measuredPairs}쌍 · {summary.agreement===null?'미측정':`${(summary.agreement*100).toFixed(1)}%`} · 상세 검수 내 측정 제외 {summary.excludedPairs}쌍 · 상세 미검수 {summary.notDetailedCases}문항</p>
        <p>검수한 시스템 완료 답변 중 적절 {summary.appropriateCompleted}/{summary.reviewedCompleted}건</p><p>{summary.note}</p></div>}
    </>}
  </section>;
}
