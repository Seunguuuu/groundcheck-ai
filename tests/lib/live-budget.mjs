import fs from 'node:fs/promises';

export class LiveBudget {
  static async open(file,policy){
    let data;
    try{data=JSON.parse(await fs.readFile(file,'utf8'));}
    catch(e){if(e.code!=='ENOENT')throw e;data={policy,events:[]};
      await fs.writeFile(file,JSON.stringify(data,null,2),{flag:'wx'});}
    if(JSON.stringify(data.policy)!==JSON.stringify(policy))throw new Error('Approved budget/code changed');
    if(data.retired)throw new Error('Budget retired; do not submit more requests under this version');
    const b=new LiveBudget();b.file=file;b.data=data;b.queue=Promise.resolve();return b;
  }
  get retriesUsed(){return this.data.events.filter(e=>e.retry).length;}
  async retire(reason){
    this.data.retired={at:new Date().toISOString(),reason};
    await this.queue;await fs.writeFile(this.file+'.tmp',JSON.stringify(this.data,null,2));
    await fs.rename(this.file+'.tmp',this.file);
  }
  async request(id,questionHash,{retry=false,run}={}){
    const previous=this.data.events.filter(e=>e.id===id);
    if(previous.some(e=>e.questionHash!==questionHash))throw new Error('Question changed under same budget ID');
    if(!retry&&previous.length)throw new Error('Duplicate first request refused; reuse saved result');
    if(retry&&!previous.length)throw new Error('Retry has no initial request');
    if(retry&&this.retriesUsed>=this.data.policy.maxConnectionRetries)throw new Error('Approved retries exhausted');
    if(!retry&&new Set(this.data.events.map(e=>e.id)).size>=this.data.policy.maxUniqueQuestions)throw new Error('Approved questions exhausted');
    this.data.events.push({id,questionHash,retry,run,startedAt:new Date().toISOString()});
    const bytes=JSON.stringify(this.data,null,2);
    this.queue=this.queue.then(async()=>{await fs.writeFile(this.file+'.tmp',bytes);await fs.rename(this.file+'.tmp',this.file);});
    await this.queue;
  }
}
