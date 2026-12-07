"use client";
import {useEffect,useState} from 'react';
import {parseObservedReview,validateObservedHashes,observedProgress,type ObservedReview,type HumanNliLabel} from '../lib/observedNliReview';

export function ObservedNliReviewPanel(){
  const [pack,setPack]=useState<ObservedReview|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const progress=pack?observedProgress(pack):null;
  useEffect(()=>{if(pack)try{localStorage.setItem('groundcheck-observed-A-'+pack.plan_sha256,JSON.stringify(pack));}
    catch{setError('브라우저 저장 실패: 검수 JSON을 내려받아 보관하세요.');}},[pack]);
  async function load(value:unknown,restore=false){
    if(pack&&!window.confirm('현재 검수 내용을 교체합니다. JSON 백업을 보관했나요?'))return;
    let next=await validateObservedHashes(parseObservedReview(value));
    if(restore){let saved:string|null=null;try{saved=localStorage.getItem('groundcheck-observed-A-'+next.plan_sha256);}catch{}
      if(saved&&window.confirm('이 브라우저에 같은 계획의 저장본이 있습니다. 복원할까요?')){
        const parsed=await validateObservedHashes(parseObservedReview(JSON.parse(saved)));
        if(parsed.plan_sha256!==next.plan_sha256||JSON.stringify(parsed.pairs.map(r=>r.input_sha256))!==JSON.stringify(next.pairs.map(r=>r.input_sha256)))throw new Error('저장본의 입력쌍이 다릅니다.');
        next=parsed;
      }}
    setPack(next);setError('');
  }
  async function fetchSet(id:string){setBusy(true);try{const r=await fetch('/api/nli-observed-review?set='+id,{cache:'no-store'});
    if(!r.ok)throw new Error('고정 검수셋을 읽지 못했습니다.');await load(await r.json(),true);
    }catch(e){setError(e instanceof Error?e.message:'읽기 실패');}finally{setBusy(false);}}
  function edit(id:string,label:HumanNliLabel,reason?:string,category?:string|null){
    setPack(p=>p&&p.review_status!=='confirmed'?{...p,pairs:p.pairs.map(r=>r.id===id?{...r,human_label:label,
      reason:reason??r.reason,category:category===undefined?r.category:category}:r)}:p);
  }
  function download(confirm=false){if(!pack)return;
    if(confirm&&(!pack.reviewer_id.trim()||pack.pairs.some(r=>r.human_label===null)))return;
    const next={...pack,review_status:confirm?'confirmed' as const:pack.review_status};
    if(confirm)setPack(next);
    const url=URL.createObjectURL(new Blob([JSON.stringify(next,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='groundcheck-observed-A-'+next.plan_sha256.slice(0,8)+'.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <section className="record-notice" aria-label="단일 A 원문 NLI 검수">
    <h3>실제 입력쌍 · A 한 명 검수</h3>
    <p>모델 예측을 보지 않고 전제와 가설의 관계를 판단합니다. 현실의 참거짓과는 다릅니다. B 검수나 독립 2인 합의를 만들지 않습니다.</p>
    <button type="button" className="ghost-button" disabled={busy} onClick={()=>void fetchSet('observed32')}>실제 오류 진단 32쌍 열기 · API 비용 없음</button>{' '}
    <button type="button" className="ghost-button" disabled={busy} onClick={()=>void fetchSet('controls8')}>합성 언어 대조 8쌍 열기 · 실세계 지식 아님</button>
    <label>이 도구의 A 검수 JSON 복원 <input type="file" accept=".json,application/json" disabled={busy} onChange={async e=>{
      const input=e.target,file=input.files?.[0];if(!file)return;setBusy(true);
      try{if(file.size>2_000_000)throw new Error('2MB 이하 파일만 가능합니다.');await load(JSON.parse(await file.text()));}
      catch(err){setError(err instanceof Error?err.message:'복원 실패');}finally{setBusy(false);input.value='';}
    }}/></label>
    {error&&<p role="alert">{error}</p>}
    {pack&&progress&&<>
      <p>검수 {progress.completed}/{progress.total} · 검수 불가 {progress.unreviewable} · {pack.review_status==='confirmed'?'사람 검수 확정':'진행 중'} · 계획 {pack.plan_sha256.slice(0,12)}</p>
      <p>{pack.dataset_role==='synthetic_language_controls_not_holdout'?'합성 문장 대조입니다. 외부 사실이나 독립 정답셋이 아닙니다.':'오류 사례 중심 개발 자료입니다. 전체 100건의 정확도나 비공개 평가 결과가 아닙니다.'}</p>
      <label>A 이름/식별자 <input value={pack.reviewer_id} disabled={pack.review_status==='confirmed'} onChange={e=>setPack({...pack,reviewer_id:e.target.value})}/></label>
      <button type="button" onClick={()=>download()}>진행 JSON 백업</button>{' '}
      <button type="button" disabled={progress.completed!==progress.total||!pack.reviewer_id.trim()||pack.review_status==='confirmed'} onClick={()=>download(true)}>전체 검수 확정 · JSON 한 번 내려받기</button>
      <p>브라우저 자동 저장과 JSON 백업을 지원합니다. 판정 이유는 선택 사항이며 ‘검수 불가’는 정확도 계산에서 제외됩니다. 비교 수치는 고정 계획과 원본 모델 결과를 대조한 뒤 산출합니다.</p>
      {pack.pairs.map((row,i)=><details key={row.id}><summary>{i+1}. {row.human_label?({supported:'지지',refuted:'모순',neutral:'중립',unreviewable:'검수 불가'} as Record<string,string>)[row.human_label]:'미검수'} · {row.id.slice(0,18)}</summary>
        <p><strong>전제</strong></p><blockquote>{row.premise}</blockquote><p><strong>가설</strong></p><blockquote>{row.hypothesis}</blockquote>
        <label>A 판정 <select disabled={pack.review_status==='confirmed'} value={row.human_label??''} onChange={e=>edit(row.id,(e.target.value||null) as HumanNliLabel)}>
          <option value="">미검수</option><option value="supported">지지</option><option value="refuted">모순</option><option value="neutral">중립</option><option value="unreviewable">검수 불가</option>
        </select></label>
        <label>오류 분석 범주(선택) <select disabled={pack.review_status==='confirmed'} value={row.category??''} onChange={e=>edit(row.id,row.human_label,undefined,e.target.value||null)}>
          <option value="">미분류</option><option value="event">사건</option><option value="number">수치</option><option value="negation">부정</option><option value="classification">분류</option><option value="unassigned">기타</option>
        </select></label>
        <label>이유(선택) <textarea disabled={pack.review_status==='confirmed'} value={row.reason} onChange={e=>edit(row.id,row.human_label,e.target.value)}/></label>
      </details>)}
    </>}
  </section>;
}
