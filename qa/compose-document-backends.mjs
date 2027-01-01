import assert from 'node:assert/strict'
import {mkdtempSync,writeFileSync,readFileSync,rmSync,unlinkSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {DatabaseSync} from 'node:sqlite'
import {performance} from 'node:perf_hooks'
import {session,memorySession,documentSession,sqliteDocumentSession} from '../sdk/janus_compose.mjs'
import {seed,buildPlan} from '../examples/repair-queue/compare.mjs'
const names=['urgent','short','zone','long']
const routes=names.flatMap(a=>names.flatMap(b=>names.map(c=>[a,b,c])))
const clone=x=>structuredClone(x)
function oracle(route){
 const remaining=clone(seed.work.remaining),scheduled=[]
 for(const name of route){
  const last=scheduled.at(-1)?.zone||'east'
  // Independently select by rank tuple in a single pass, rather than sorting.
  function rank(x){
   if(name==='urgent')return [-x.priority,x.minutes,x.id]
   if(name==='short')return [x.minutes,-x.priority,x.id]
   if(name==='zone')return [x.zone===last?0:1,-x.priority,x.id]
   if(name==='first')return [x.id]
   return [-x.minutes,-x.priority,x.id]
  }
  function less(a,b){for(let i=0;i<a.length;i++){if(a[i]<b[i])return true;if(a[i]>b[i])return false}return false}
  let best=0;for(let i=1;i<remaining.length;i++)if(less(rank(remaining[i]),rank(remaining[best])))best=i
  scheduled.push(remaining.splice(best,1)[0])
 }
 let minutes=scheduled.reduce((acc,x,i)=>acc+x.minutes+(x.zone===(scheduled[i-1]?.zone??'east')?0:12),0)
 return {draft:{remaining,scheduled},metrics:{minutes,weighted:scheduled.reduce((sum,j)=>sum+j.priority,0),remaining:remaining.length},eligible:route.length>0&&minutes<=150}
}
async function backend(kind,dir,index='single'){
 if(kind==='memory'){const s=memorySession(seed);return {s,close:()=>s.close()}}
 if(kind==='file'){
  const f=join(dir,index+'.json');writeFileSync(f,JSON.stringify(seed))
  let s=await session(f,{create:true});return {get s(){return s},reopen:async()=>{const owner=s.owner;s.close();await assert.rejects(session(f,{owner:'wrong'}),/different owner/);s=await session(f,{owner})},close:()=>s.close()}
 }
 if(kind==='sqlite'){
  const db=new DatabaseSync(join(dir,index+'.db'))
  db.exec("PRAGMA journal_mode=WAL;CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE unrelated(v TEXT);INSERT INTO unrelated VALUES('keep')")
  db.prepare('INSERT INTO documents VALUES(?,?)').run('repair',JSON.stringify(seed))
  db.prepare('INSERT INTO documents VALUES(?,?)').run('other','{"untouched":true}')
  let s=sqliteDocumentSession(db,{table:'documents',id:'repair',create:true})
  return {get s(){return s},reopen:async()=>{const owner=s.owner;s.close();assert.throws(()=>sqliteDocumentSession(db,{table:'documents',id:'repair',owner:'wrong'}),/different owner/);s=sqliteDocumentSession(db,{table:'documents',id:'repair',owner})},close:()=>{s.close();assert.equal(db.prepare('SELECT body FROM documents WHERE id=?').get('other').body,'{"untouched":true}');assert.equal(db.prepare('SELECT v FROM unrelated').get().v,'keep');db.close()}}
 }
 // An ordinary application-owned process-memory document, independent of the Janus
 // implementation. One synchronous CAS publishes state and receipts together.
 let pair={state:clone(seed),epoch:0}
 const storage={read:()=>clone(pair),commit:(prior,next)=>{
  if(prior.epoch!==pair.epoch)return false
  pair={...clone(next),epoch:pair.epoch+1};return true
 }}
 let s=documentSession(storage,{create:true})
 return {get s(){return s},reopen:async()=>{const owner=s.owner;s.close();assert.throws(()=>documentSession(storage,{owner:'wrong'}),/different owner/);s=documentSession(storage,{owner})},close:()=>{assert.deepEqual(s.state(),pair.state);s.close()}}
}
function verifyBundle(bundle,paths){
 assert.equal(bundle.variants.length,paths.length+1)
 for(const [i,route]of [[],...paths].entries()){
  const want=oracle(route),v=bundle.variants[i]
  assert.deepEqual(v.draft,want.draft)
  assert.deepEqual(v.metrics,want.metrics)
  assert.equal(v.eligible,want.eligible)
 }
}
async function functional(root){
 const pins=[]
 for(const kind of ['memory','file','sqlite','document']){
  const dir=join(root,kind);(await import('node:fs')).mkdirSync(dir)
  const plan=buildPlan(dir,routes), b=await backend(kind,dir)
  let s=b.s
  const r=await s.compare(plan);pins.push(r.pin)
  assert.deepEqual(s.state(),seed)
  verifyBundle(s.evidence(r.id),routes)
  assert.equal(r.winner,s.evidence(r.id).variants.map((v,i)=>[v,i]).filter(([v])=>v.eligible).sort(([a],[b])=>b.metrics.weighted-a.metrics.weighted)[0][1])
  assert.equal((await s.replay(r.id)).matches,true)
  const frontier=s.frontier(r.id,{weighted:'max',minutes:'min'})
  assert.ok(frontier.frontier.length>0)
  const first=routes.findIndex(r=>r.join('+')==='short+zone+urgent')+1
  const source=join(dir,'first.mjs')
  writeFileSync(source,'export default s=>({remaining:s.work.remaining.slice(1),scheduled:[...s.work.scheduled,s.work.remaining[0]]})')
  const extended=await s.extend(r.id,first,{routes:[['first']],policies:{first:source}})
  const route=routes[first-1]
  verifyBundle(s.evidence(extended.id),[route,[...route,'first']])
  for(const name of [...names,'first','score'])unlinkSync(join(dir,name+'.mjs'))
  unlinkSync(plan)
  assert.equal((await s.replay(extended.id)).matches,true)
  assert.deepEqual(s.state(),seed)
  const idx=1;assert.ok(s.evidence(extended.id).variants[idx].eligible)
  const a=s.approve(extended.id,idx,'choose')
  assert.deepEqual(a.state,{...seed,revision:1,work:oracle(route).draft})
  if(b.reopen){await b.reopen();s=b.s}
  assert.deepEqual(s.recover(extended.id,'adopt','choose'),a)
  assert.throws(()=>s.recover(extended.id,'adopt','other-key'),/matching/)
  const u=s.undo(extended.id,'reverse','choose')
  assert.equal(u.parent,a.id);assert.deepEqual(u.state,{...seed,revision:2})
  assert.deepEqual(s.recover(extended.id,'undo','reverse'),u)
  const fresh=buildPlan(dir,routes.slice(0,8)), stale=await s.compare(fresh)
  s.update(draft=>{draft.technician='night';draft.revision++})
  const after=s.state()
  assert.throws(()=>s.approve(stale.id,stale.winner,'stale'),/changed|revision|stale/i)
  assert.deepEqual(s.state(),after)
  b.close()
  console.log(kind,'64 route oracle, new saved policy, replay after source deletion, approval/recovery/reversal, stale-state refusal PASS')
 }
 assert.ok(pins.every(p=>p===pins[0]),'identical frozen evidence across storage')
}
async function measure(root){
 const rows=[]
 for(const n of [8,32,64]){
  const dir=join(root,'perf-'+n);(await import('node:fs')).mkdirSync(dir)
  const selected=routes.slice(0,n),plan=buildPlan(dir,selected)
  const samples={memory:[],file:[],sqlite:[]};let pin
  for(let j=0;j<7;j++){
   const kinds=['memory','file','sqlite'],order=kinds.slice(j%3).concat(kinds.slice(0,j%3));if(j%2)order.reverse()
   for(const kind of order){
    const b=await backend(kind,dir,kind+'-'+j),t=performance.now(),r=await b.s.compare(plan);samples[kind].push(performance.now()-t)
    if(pin)assert.equal(r.pin,pin);else pin=r.pin
    verifyBundle(b.s.evidence(r.id),selected);assert.deepEqual(b.s.state(),seed);b.close()
   }
  }
  const median=v=>[...v].sort((a,b)=>a-b)[Math.floor(v.length/2)]
  rows.push({routes:n,medianMs:Object.fromEntries(Object.entries(samples).map(([k,v])=>[k,median(v)])),samplesMs:samples})
 }
 console.log(JSON.stringify({performance:rows}))
}
const root=mkdtempSync(join(tmpdir(),'compose-backends-'))
try{await functional(root);await measure(root)}finally{rmSync(root,{recursive:true,force:true})}
