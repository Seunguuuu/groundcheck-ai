export function parseSummaryMarkdown(text){
 const heads=[...text.matchAll(/^##\s+(R\d{3})\s*$/gm)],rows=[];const seen=new Set();
 if(!heads.length)throw Error('R번호 검수 문항을 찾지 못했습니다.');
 const adequacy={'적절':'appropriate','부적절':'inappropriate','확인 불가':'unverifiable'};
 const coverage={'충족':'full','부분 충족':'partial','미충족':'missing'};
 for(let i=0;i<heads.length;i++){
  const id=heads[i][1];if(seen.has(id))throw Error(id+': 중복 문항');seen.add(id);
  const block=text.slice(heads[i].index+heads[i][0].length,heads[i+1]?.index??text.length);
  function field(name){const values=[...block.matchAll(new RegExp('^-\\s*'+name+':[^\\S\\r\\n]*(.*)$','gm'))];
   if(values.length!==1)throw Error(id+': '+name+' 누락 또는 중복');return values[0][1].trim();}
  const a=field('답변 적절성'),c=field('질문 충족 여부');
  if(!Object.hasOwn(adequacy,a)||!Object.hasOwn(coverage,c))throw Error(id+': 판정 형식 확인 필요');
  const reasons=[...block.matchAll(/^-\s*이유·확인한 한계\(선택\):[^\S\r\n]*(.*)$/gm)];
  if(reasons.length>1)throw Error(id+': 이유 중복');
  rows.push({id,adequacy:adequacy[a],coverage:coverage[c],reason:reasons[0]?.[1].trim()??''});
 }
 return rows;
}

export function agreement(rows,field,labels){
 const n=rows.length,matrix=Object.fromEntries(labels.map(a=>[a,Object.fromEntries(labels.map(b=>[b,0]))]));
 const aCounts=Object.fromEntries(labels.map(k=>[k,0])),bCounts={...aCounts};let matched=0;
 for(const row of rows){const a=row.A[field],b=row.B[field];if(!labels.includes(a)||!labels.includes(b))throw Error('알 수 없는 판정');
  matrix[a][b]++;aCounts[a]++;bCounts[b]++;if(a===b)matched++;}
 const dot=labels.reduce((s,k)=>s+aCounts[k]*bCounts[k],0),den=n*n-dot;
 return {total:n,matched,disagreed:n-matched,observedAgreement:n?matched/n:null,
  countsA:aCounts,countsB:bCounts,matrix,expectedAgreement:n?dot/(n*n):null,
  cohensKappa:den?(n*matched-dot)/den:null,kappaDefined:den!==0};
}
