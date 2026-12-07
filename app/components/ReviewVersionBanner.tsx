import type {BlindSession} from '../lib/blindReview';
import {identifyReview} from '../lib/reviewProvenance';
import {developmentPipelineVersion} from '../lib/reviewCatalog.generated';

export function ReviewVersionBanner({session,runningVersion,loading}:{session:BlindSession|null;runningVersion:string|null;loading:boolean}){
  const identity=session?identifyReview(session):null;
  const mismatch=!!identity&&!loading&&(!runningVersion||identity.kind==='mixed'||identity.kind==='unknown'||identity.kind==='ambiguous'||
    (identity.pipelineVersion?runningVersion!==identity.pipelineVersion:!identity.isLatestRegistered));
  return <aside className="record-notice" aria-label="검수 자료 버전 안내"
    style={{border:mismatch?'2px solid #c49123':'1px solid #cbd7ed',background:mismatch?'#fff9ee':'#f4f7ff',padding:18,fontSize:14,lineHeight:1.6}}>
    <h3 style={{fontSize:18,margin:'0 0 12px',color:'#1f2c49'}}>검수 자료와 실행 서버는 별개입니다</h3>
    <p style={{fontSize:16}}><strong>현재 검수 자료:</strong> {identity?identity.label:'아직 불러오지 않음'}
      {identity&&(identity.kind==='known'||identity.kind==='partial')&&` · 입력 전체 일치 ${identity.matchedCases}/${identity.total}`}
      {identity?.kind==='partial'&&` · 등록 ${identity.catalogCases}건 중 일부 자료`}</p>
    <p><strong>최근 확인한 실행 서버:</strong> {loading?'확인 중':runningVersion??'연결 미확인 · 버전을 추정하지 않음'}</p>
    <p><strong>개발 코드:</strong> {developmentPipelineVersion} · 서버에 적용됐다는 뜻이 아닙니다.</p>
    {mismatch&&<p role="note"><strong>버전 주의:</strong> 이 자료의 답변·근거에 대해서만 검수합니다. 최신 서버 결과로 자동 바꾸거나 판정을 이전하지 않습니다. 기존 자료를 계속 검수해도 됩니다.</p>}
    {identity?.kind==='mixed'&&<p>일부 입력만 알려진 자료와 일치합니다. 하나의 버전 성능으로 묶어 보고하지 마세요.</p>}
    {identity?.kind==='ambiguous'&&<p>같은 입력이 여러 버전에 있어 현재 부분 자료만으로 어느 실행인지 단정할 수 없습니다.</p>}
    {identity?.catalogCases!==null&&identity?.catalogCases!==undefined&&identity.catalogCases<100&&
      <p><strong>선별 표본 {identity.catalogCases}문항:</strong> 전체 100건 검수셋이 아니며 전체 성능으로 보고하지 않습니다.</p>}
    <small>버전 식별은 질문·답변·근거·비교 입력의 해시 대조입니다. 파일명·판정 값·현재 서버 이름만으로 추정하지 않습니다. 파일을 가져올 때 서버 버전을 다시 확인하며, 서버 변경 후에는 ‘서버 버전 다시 확인’을 누르세요. 이 확인은 모델을 호출하지 않습니다.</small>
  </aside>;
}
