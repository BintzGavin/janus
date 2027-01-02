import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
import {DecisionJournal} from '../sdk/janus_intents.mjs'
const [dbPath,intentsPath,op,owner,...args]=process.argv.slice(2)
const resource='repair-dispatch-west'
const db=new DatabaseSync(dbPath),jd=new DatabaseSync(intentsPath)
db.exec('PRAGMA synchronous=FULL;PRAGMA busy_timeout=10000;PRAGMA foreign_keys=ON')
jd.exec('PRAGMA synchronous=FULL;PRAGMA busy_timeout=10000')
const config={resource,revision:{table:'depots',keyColumn:'id',key:'west',column:'rev'},collections:{jobs:{table:'jobs',scopeColumn:'depot',scopeValue:'west',keyColumn:'id',fields:['id','minutes','assigned'],writable:['assigned']}}}
const plan={schema:'compose.json/1',write:'jobs',metric:'scheduled',order:'max',
 score:'export default s=>({scheduled:s.jobs.reduce((n,r)=>n+(r.assigned?r.minutes:0),0)})',
 policies:{small:'export default s=>s.jobs.map(r=>({...r,assigned:r.id===1?"A":null}))',large:'export default s=>s.jobs.map(r=>({...r,assigned:r.id===2?"A":null}))'},routes:[['small'],['large']]}
let c
try{
 const st=sqliteTableProjectionStore(db,config)
 const j=new DecisionJournal(jd,{create:op==='init'})
 c=await asyncDocumentSession(st,op==='init'?{create:true}:{owner})
 let out,a=args.map(JSON.parse)
 if(op==='init')out={owner:c.owner}
 else if(op==='review'){const review=await c.compare(plan);out=await c.inspect(review.id)}
 else if(op==='stage'){const review=await c.inspect(a[0]);out=j.recordComposeAdoption(resource,review,a[1],{key:a[2]})}
 else if(op==='dispatch')out=await j.dispatchCompose(a[0],resource,c)
 else if(op==='controls'){
  const h=await c.inspect(a[0]),bad=structuredClone(h);bad.quotes[1].scheduled=999
  let refused=0
  try{j.recordComposeAdoption(resource,bad,1,{key:'bad-js'})}catch(e){if(!String(e).includes('different Compose review display'))throw e;refused++}
  const staged=j.recordComposeAdoption(resource,h,1,{key:'js-prewrite'})
  for(const fn of [()=>j.dispatchCompose(staged.id,'wrong',c),()=>j.dispatchCompose(staged.id,resource,{...c,owner:'wrong'}),()=>j.dispatch(staged.id)]){
   try{await fn()}catch(e){if(!/different original|wrong intent dispatch API/.test(String(e)))throw e;refused++}
  }
  if(j.get(staged.id).phase!=='staged')throw Error('wrong API claimed')
  const wrapped={...c,async inspect(id){const x=await c.inspect(id);x.winner=0;return x},async approve(){throw Error('unsafe dispatch')}}
  try{await j.dispatchCompose(staged.id,resource,wrapped)}catch(e){if(!String(e).includes('different Compose winner'))throw e;refused++}
  if(refused!==5||j.get(staged.id).phase!=='uncertain')throw Error('missing refusal')
  out={id:staged.id,refused}
 }
 else if(op==='input-controls'){
  const h=await c.inspect(a[0]),bad=structuredClone(h);bad.inputs[1].index=2
  let refused=0
  try{j.recordComposeAdoption(resource,bad,1,{key:'bad-js-input'})}catch(e){if(!String(e).includes('different Compose input alternatives'))throw e;refused++}
  const extra=structuredClone(h);extra.inputs[1].bundle=extra.bundle
  try{j.recordComposeAdoption(resource,extra,1,{key:'bad-extra-bundle'})}catch(e){if(!String(e).includes('different Compose input alternatives'))throw e;refused++}
  const staged=j.recordComposeAdoption(resource,h,1,{key:'js-input-prewrite'})
  const wrapped={...c,async inspect(id){const x=await c.inspect(id);x.inputs[1].index=2;return x},async approve(){throw Error('unsafe dispatch')}}
  try{await j.dispatchCompose(staged.id,resource,wrapped)}catch(e){if(!String(e).includes('different Compose input alternatives'))throw e;refused++}
  if(refused!==3||j.get(staged.id).phase!=='uncertain')throw Error('missing input refusal')
  out={id:staged.id,refused}
 }
 else if(op==='wrong-receipt-input'){
  let committed=false;
  const wrapped={...c,
   async approve(...params){const r=await c.approve(...params);committed=true;return r},
   async inspect(id){const h=await c.inspect(id);if(committed)h.adopt={...h.adopt,input:{...h.adopt.input,index:2}};return h},
   async recover(...params){const r=await c.recover(...params);return committed?{...r,input:{...r.input,index:2}}:r}
  }
  try{await j.dispatchCompose(a[0],resource,wrapped);throw Error('accepted wrong receipt input')}catch(e){if(!String(e).includes('different selected Compose adoption'))throw e}
  out=j.get(a[0])
 }
 else if(op==='wrong-ack'){
  const wrapped={...c,async approve(...params){const r=await c.approve(...params);return {...r,id:'0'.repeat(32)}}}
  try{await j.dispatchCompose(a[0],resource,wrapped);throw Error('accepted wrong acknowledgement')}catch(e){if(!String(e).includes('unconfirmed Compose acknowledgement'))throw e}
  out=j.get(a[0])
 }
 else if(op==='lose'){
  const wrapped={...c,async approve(...params){await c.approve(...params);process.exit(92)},async undo(...params){await c.undo(...params);process.exit(92)}}
  await j.dispatchCompose(a[0],resource,wrapped);throw Error('not exited')
 }else if(op==='reconcile')out=await j.reconcileCompose(a[0],resource,c)
 else if(op==='undo')out=j.recordUndo(a[0],{key:a[1]})
 else if(op==='state')out=await c.state()
 else throw Error('unknown phase')
 console.log(JSON.stringify(out))
}finally{c?.close();jd.close();db.close()}
