import fs from 'node:fs/promises';
const dir='test-results/v13-phrasing-20261010';
const plan=JSON.parse(await fs.readFile(`${dir}/plan.json`));
const rows=[];
for(const c of plan.cases){const raw=JSON.parse(await fs.readFile(`${dir}/${c.id}.json`));const id=raw.result?.thread_id;if(!id){rows.push({id:c.id,matched:false,note:'no run id'});continue;}
const response=await fetch(`http://127.0.0.1:8000/history/${id}`);const saved=await response.json();rows.push({id:c.id,run_id:id,httpStatus:response.status,matched:response.ok&&saved.answer===raw.result.answer&&saved.status===raw.result.status});}
await fs.writeFile(`${dir}/history-check.json`,JSON.stringify(rows,null,2),{flag:'wx'});
console.log({saved:rows.filter(r=>r.matched).length,total:rows.length});
