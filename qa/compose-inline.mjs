import assert from 'node:assert/strict'
import {Worker} from 'node:worker_threads'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,mkdirSync,writeFileSync,readdirSync,statSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {memorySession,session,sqliteDocumentSession,documentSession,asyncDocumentSession} from '../sdk/janus_compose.mjs'
const clone=structuredClone
const seed={revision:7,currency:'USD',fulfillment:{stock:9,pending:[
 {id:'A',qty:4,priority:8,zone:'north'},{id:'B',qty:2,priority:5,zone:'east'},
 {id:'C',qty:5,priority:11,zone:'west'},{id:'D',qty:1,priority:2,zone:'north'}
],shipped:[]}}
const sort={
 priority:'(a,b)=>b.priority-a.priority||a.id.localeCompare(b.id)',
 small:'(a,b)=>a.qty-b.qty||b.priority-a.priority||a.id.localeCompare(b.id)',
 near:'(a,b)=>Number(b.zone==="north")-Number(a.zone==="north")||b.priority-a.priority||a.id.localeCompare(b.id)',
 bulk:'(a,b)=>b.qty-a.qty||b.priority-a.priority||a.id.localeCompare(b.id)'
}
const edited='(a,b)=>a.priority-b.priority||a.id.localeCompare(b.id)'
function policy(comparator){return `export default s=>{
 const f=s.fulfillment,order=[...f.pending].filter(x=>x.qty<=f.stock).sort(${comparator})[0]
 if(!order)return f
 return {stock:f.stock-order.qty,pending:f.pending.filter(x=>x.id!==order.id),shipped:[...f.shipped,order]}
}`}
const score=`export default s=>{
 const list=s.fulfillment.shipped,rate={north:1,east:4,west:3}
 return {value:list.reduce((n,x)=>n+x.priority,0),cost:list.reduce((n,x)=>n+x.qty*rate[x.zone],0),units:list.reduce((n,x)=>n+x.qty,0)}
}`
const original={schema:'compose.json/1',write:'fulfillment',score,metric:'value',order:'max',
 maximum:{cost:15},policies:{priority:policy(sort.priority),small:policy(sort.small),near:policy(sort.near)},prefixReuse:true}
const bulk=policy(sort.bulk)
const changed=()=>({...clone(original),policies:{...original.policies,priority:policy(edited)}})
const paths=p=>p.routes||Object.keys(p.policies).map(x=>[x]).concat(Object.keys(p.policies).flatMap(a=>Object.keys(p.policies).filter(b=>a!==b).map(b=>[a,b])))
function oracle(route,changedPriority=false,limit=15){
 const f=clone(seed.fulfillment)
 function rank(j,n){
  if(n==='priority')return [changedPriority?j.priority:-j.priority,j.id]
  if(n==='small')return [j.qty,-j.priority,j.id]
  if(n==='near')return [j.zone==='north'?0:1,-j.priority,j.id]
  return [-j.qty,-j.priority,j.id]
 }
 function less(a,b){for(let i=0;i<a.length;i++){if(a[i]<b[i])return true;if(a[i]>b[i])return false}return false}
 for(const n of route){
  let best=-1
  for(const [i,j] of f.pending.entries())if(j.qty<=f.stock&&(best<0||less(rank(j,n),rank(f.pending[best],n))))best=i
  if(best>=0){const j=f.pending.splice(best,1)[0];f.stock-=j.qty;f.shipped.push(j)}
 }
 const metrics={value:0,cost:0,units:0}
 for(const j of f.shipped){metrics.value+=j.priority;metrics.units+=j.qty;metrics.cost+=j.qty*({north:1,east:4,west:3}[j.zone])}
 return {draft:f,metrics,eligible:f.shipped.length>0&&metrics.cost<=limit,changed:f.shipped.length>0,excess:metrics.cost>limit?{cost:metrics.cost-limit}:{}}
}
function verify(bundle,routes,editedPriority=false){
 assert.equal(bundle.variants.length,routes.length+1)
 for(const [i,route] of [[],...routes].entries()){
  const {label,...v}=bundle.variants[i]
  assert.equal(label,route.join('+')||'current')
  assert.deepEqual(v,oracle(route,editedPriority))
 }
}
function writePlan(dir,p){
 const files={}
 writeFileSync(join(dir,'score.mjs'),p.score)
 for(const [name,code] of Object.entries(p.policies)){const f=name+'.mjs';writeFileSync(join(dir,f),code);files[name]=f}
 const file=join(dir,'plan.json')
 writeFileSync(file,JSON.stringify({...p,score:'score.mjs',policies:files}))
 return file
}
function asyncStore(file){
 const worker=new Worker(`
 const {parentPort,workerData}=require('node:worker_threads')
 const {DatabaseSync}=require('node:sqlite')
 const db=new DatabaseSync(workerData.file)
 db.exec('CREATE TABLE docs(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
 db.prepare('INSERT INTO docs VALUES(?,?)').run('orders',JSON.stringify(workerData.seed))
 db.prepare('INSERT INTO docs VALUES(?,?)').run('other','{"unchanged":true}')
 const select=db.prepare("SELECT body FROM docs WHERE id='orders'")
 const text=()=>select.get().body
 parentPort.on('message',({id,op,args})=>{
  try{
   let value
   if(op==='read'){const prior=text(),{_janus:meta,...state}=JSON.parse(prior);value={state,meta,text:prior}}
   if(op==='commit'){
    const [prior,next]=args;db.exec('BEGIN IMMEDIATE')
    try{
     if(text()!==prior.text){db.exec('ROLLBACK');value=false}
     else{
      const body=JSON.stringify({...next.state,_janus:next.meta})
      const r=db.prepare("UPDATE OR ABORT docs SET body=? WHERE id='orders' AND body=?").run(body,prior.text)
      if(r.changes!==1||text()!==body)throw Error('invalid write')
      db.exec('COMMIT');value=true
     }
    }catch(e){if(db.isTransaction)db.exec('ROLLBACK');throw e}
   }
   if(op==='other')value=db.prepare("SELECT body FROM docs WHERE id='other'").get().body
   parentPort.postMessage({id,value})
  }catch(e){parentPort.postMessage({id,error:e.message})}
 })
 `,{eval:true,workerData:{file,seed}})
 let id=0
 const pending=new Map()
 const fail=error=>{for(const p of pending.values())p.reject(error);pending.clear()}
 worker.on('error',fail);worker.on('exit',n=>fail(Error('worker exited '+n)))
 worker.on('message',({id,value,error})=>{const p=pending.get(id);pending.delete(id);error?p.reject(Error(error)):p.resolve(value)})
 const rpc=(op,...args)=>new Promise((resolve,reject)=>{const n=id++;pending.set(n,{resolve,reject});worker.postMessage({id:n,op,args})})
 return {storage:{read:()=>rpc('read'),commit:(a,b)=>rpc('commit',a,b)},close:async()=>{assert.equal(await rpc('other'),'{"unchanged":true}');await worker.terminate()}}
}
async function backend(kind,dir){
 if(kind==='memory')return {s:memorySession(seed),close:()=>{}}
 if(kind==='file'){const f=join(dir,'state.json');writeFileSync(f,JSON.stringify(seed));return {s:await session(f,{create:true}),close:()=>{}}}
 if(kind==='sqlite'){
  const db=new DatabaseSync(join(dir,'orders.db'))
  db.exec('CREATE TABLE docs(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
  db.prepare('INSERT INTO docs VALUES(?,?)').run('orders',JSON.stringify(seed))
  db.prepare('INSERT INTO docs VALUES(?,?)').run('other','{"unchanged":true}')
  return {s:sqliteDocumentSession(db,{table:'docs',id:'orders',create:true}),close:()=>{assert.equal(db.prepare("SELECT body FROM docs WHERE id='other'").get().body,'{"unchanged":true}');db.close()}}
 }
 if(kind==='generic'){
  let pair={state:clone(seed),epoch:0}
  return {s:documentSession({read:()=>clone(pair),commit:(prior,next)=>{
   if(prior.epoch!==pair.epoch)return false
   pair={...clone(next),epoch:pair.epoch+1};return true
  }},{create:true}),close:()=>{}}
 }
 const b=asyncStore(join(dir,'async.db'))
 try{return {s:await asyncDocumentSession(b.storage,{create:true}),close:b.close}}catch(e){await b.close();throw e}
}
const root=mkdtempSync(join(tmpdir(),'compose-inline-'))
try{
 const fileDir=join(root,'file-input'),editedDir=join(root,'edited'),directDir=join(root,'direct-input')
 for(const d of [fileDir,editedDir,directDir])mkdirSync(d)
 const file=writePlan(fileDir,original),editedFile=writePlan(editedDir,changed())
 const inputFiles=readdirSync(fileDir),bytes=inputFiles.reduce((n,name)=>n+statSync(join(fileDir,name)).size,0)
 const bulkFile=join(fileDir,'bulk.mjs');writeFileSync(bulkFile,bulk)
 const bulkBytes=statSync(bulkFile).size
 const explicit={...clone(original),routes:[['near','small'],['priority']]}
 const explicitDir=join(root,'explicit');mkdirSync(explicitDir)
 const explicitFile=writePlan(explicitDir,explicit)
 let commonPin
 for(const kind of ['memory','file','sqlite','generic','async']){
  const dir=join(root,kind);mkdirSync(dir)
  const {s,close}=await backend(kind,dir)
  try{
   const legacy=await s.compare(file,{reuse:false})
   const directPlan=clone(original)
   const pending=s.compare(directPlan,{reuse:false})
   // Mutate the caller's input immediately after invocation, while async
   // storage is pending. The submitted plan must use its original snapshot.
   directPlan.policies.priority=changed().policies.priority;directPlan.maximum.cost=0
   const direct=await pending
   assert.equal(direct.pin,legacy.pin);assert.deepEqual(await s.evidence(direct.id),await s.evidence(legacy.id))
   assert.ok(!Object.isFrozen(directPlan.maximum)&&!Object.isFrozen(directPlan.policies))
   const bundle=await s.evidence(direct.id);verify(bundle,paths(original))
   assert.deepEqual(bundle.spec.names,['priority','small','near'])
   if(commonPin)assert.equal(direct.pin,commonPin);else commonPin=direct.pin
   assert.equal((await s.replay(direct.id)).matches,true)
   const e1=await s.compare(explicitFile,{reuse:false}),eInput=clone(explicit),eWait=s.compare(eInput,{reuse:false})
   eInput.routes[0].push('priority')
   const e2=await eWait
   assert.equal(e1.pin,e2.pin);assert.ok(!Object.isFrozen(eInput.routes)&&!Object.isFrozen(eInput.routes[0]))
   verify(await s.evidence(e2.id),explicit.routes)
   // Return to original full route set, then edit exactly one policy.
   await s.compare(original,{reuse:false})
   const changedDirect=await s.compare(changed())
   assert.notEqual(changedDirect.pin,direct.pin)
   assert.ok(changedDirect.reused.includes('small+near')&&!changedDirect.reused.some(k=>k.split('+').includes('priority')))
   verify(await s.evidence(changedDirect.id),paths(original),true)
   const changedLegacy=await s.compare(editedFile,{reuse:false})
   assert.equal(changedLegacy.pin,changedDirect.pin)
   // Extend a stored original review with one new source; exact parent
   // provenance and outcomes must match the legacy file-based extension.
   const index=paths(original).findIndex(p=>p.join('+')==='small')+1
   const routes=[['bulk'],['near','bulk']]
   const x1=await s.extend(legacy.id,index,{routes,policies:{bulk:bulkFile}})
   const request={routes:clone(routes),policySources:{bulk}}
   const xWait=s.extend(legacy.id,index,request)
   request.policySources.bulk=policy(sort.priority);request.routes[0].push('near')
   const x2=await xWait
   assert.equal(x1.pin,x2.pin)
   const x=await s.evidence(x2.id);assert.equal(x.spec.extension.pin,legacy.pin)
   verify(x,[['small'],['small','bulk'],['small','near','bulk']])
   assert.equal((await s.replay(x2.id)).matches,true)
   assert.ok(!Object.isFrozen(request.routes[0])&&!Object.isFrozen(request.policySources))
   // Invalid direct inputs do not create journal entries or mutate business state.
   const before=await s.history()
   for(const p of [{...original,score:17},{...original,policies:{current:bulk}},{...original,routes:[['missing']]},{...original,unexpected:true}]){
    await assert.rejects(s.compare(p));assert.deepEqual(await s.history(),before)
   }
   for(const suffix of [{routes:[['bulk']],policySources:{bulk},policies:{bulk:bulkFile}},
       {routes:[['near']],policySources:{bulk}},{routes:[['near']],policySources:{near:bulk}}]){
    await assert.rejects(s.extend(legacy.id,index,suffix));assert.deepEqual(await s.history(),before)
   }
   assert.deepEqual(await s.state(),seed)
   const adopted=await s.approve(x2.id,3,'explicit-choice')
   assert.deepEqual(adopted.state,{...seed,revision:8,fulfillment:oracle(['small','near','bulk']).draft})
   assert.deepEqual(await s.recover(x2.id,'adopt','explicit-choice'),adopted)
   const undone=await s.undo(x2.id,'reverse','explicit-choice')
   assert.deepEqual(undone.state,{...seed,revision:9})
   console.log(kind,'direct/file pin, ordered routes, snapshots, source edit reuse, new policy extension, recovery/reversal, no invalid writes PASS')
  }finally{s.close();await close()}
 }
 // Native previous wrapper creates a persisted review, then the candidate
 // opens it, replays it, and extends it using direct source; old wrapper
 // subsequently opens, replays and adopts that new review.
 if(process.argv[2]){
  const old=await import(pathToFileURL(join(resolve(process.argv[2]),'sdk/janus_compose.mjs')))
  const doc=join(root,'old.json');writeFileSync(doc,JSON.stringify(seed))
  let s=await old.session(doc,{create:true})
  const r=await s.compare(file,{reuse:false}),owner=s.owner
  assert.equal(r.pin,commonPin);s.close()
  s=await session(doc,{owner});assert.equal((await s.replay(r.id)).matches,true)
  const x=await s.extend(r.id,2,{routes:[['near','bulk']],policySources:{bulk}})
  const saved=await s.evidence(x.id);assert.equal(saved.spec.extension.pin,r.pin)
  s.close();s=await old.session(doc,{owner})
  assert.equal((await s.replay(x.id)).matches,true)
  const a=s.approve(x.id,2,'previous-approve');s.close()
  s=await session(doc,{owner});assert.deepEqual(s.recover(x.id,'adopt','previous-approve'),a)
  s.undo(x.id,'candidate-undo','previous-approve');s.close()
  console.log('Exact previous wrapper: saved old review replay, candidate direct extension, old replay/adoption, candidate recovery/reversal PASS')
 }
 // Remove all policy/plan files. A pure direct input can still run, extend,
 // and replay, without creating any replacement files at all.
 for(const d of [fileDir,editedDir,explicitDir])rmSync(d,{recursive:true})
 const cwd=process.cwd();process.chdir(directDir)
 try{
  const m=memorySession(seed)
  const direct=await m.compare(original)
  assert.equal(direct.pin,commonPin)
  const extended=await m.extend(direct.id,2,{routes:[['bulk']],policySources:{bulk}})
  assert.equal((await m.replay(extended.id)).matches,true);m.close()
  assert.deepEqual(readdirSync('.'),[])
 }finally{process.chdir(cwd)}
 console.log(JSON.stringify({fileInput:{files:inputFiles.length,bytes},fileExtension:{files:1,bytes:bulkBytes},directInput:{files:0,bytesWritten:0,serializedPlanBytes:Buffer.byteLength(JSON.stringify(original))},directExtension:{files:0,bytesWritten:0,serializedRequestBytes:Buffer.byteLength(JSON.stringify({routes:[['bulk']],policySources:{bulk}}))}}))
}finally{rmSync(root,{recursive:true,force:true})}
