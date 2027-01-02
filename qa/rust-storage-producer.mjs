import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtempSync,rmSync,readFileSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {asyncDocumentSession,memorySession,executableDocumentStore} from '../sdk/janus_compose.mjs'
const exe=resolve(process.argv[2]),dir=mkdtempSync(join(tmpdir(),'janus-rust-dispatch-')),file=join(dir,'dispatch.json')
const initial={revision:0,jobs:[{id:'A',priority:4,assigned:false},{id:'B',priority:3,assigned:false},{id:'C',priority:1,assigned:false}]}
const east={state:{revision:19,jobs:[{id:'Z',priority:9,assigned:true}]},stamp:'99',meta:{unrelated:'keep'}}
writeFileSync(file,JSON.stringify({west:{state:initial,stamp:'0'},east}),{mode:0o600})
const plan={schema:'compose.json/1',write:'jobs',metric:'assigned',order:'max',score:'export default s=>({assigned:s.jobs.filter(x=>x.assigned).length})',policies:{small:'export default s=>s.jobs.map(x=>({...x,assigned:x.id==="A"}))',large:'export default s=>s.jobs.map(x=>({...x,assigned:x.id!=="C"}))'},routes:[['small'],['large']]}
const db=()=>JSON.parse(readFileSync(file,'utf8')),state=()=>db().west.state,journal=()=>db().west.meta,store=(mode='normal')=>executableDocumentStore(exe,[file,mode])
let s,mem
try{
 const base=store();let intercept=false,calls=0
 const wrapped={read:base.read,async commit(p,n){calls++;if(intercept){intercept=false;execFileSync(exe,[file,'peer'])}return base.commit(p,n)}}
 s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
 const first=await s.compare(plan),ev=await s.evidence(first.id);assert.equal(first.winner,2)
 assert.deepEqual(ev.variants[1].draft,initial.jobs.map((x,i)=>({...x,assigned:i===0})))
 assert.deepEqual(ev.variants[2].draft,initial.jobs.map((x,i)=>({...x,assigned:i<2})))
 assert.deepEqual(state(),initial)
 mem=memorySession(initial);assert.equal(first.pin,(await mem.compare(plan)).pin);mem.close();mem=null
 const before=journal(),stamp=db().west.stamp,count=calls
 intercept=true;await assert.rejects(s.compare(plan,{reuse:false}),/document changed/)
 assert.equal(calls,count+1);assert.deepEqual(journal(),before);assert.equal(db().west.stamp,stamp)
 await assert.rejects(s.approve(first.id,1,'stale'),/state changed|review changed|stale/)
 const live=state();assert.equal(live.revision,0);assert.equal(live.jobs[0].priority,7)
 const fresh=await s.compare(plan);assert.notEqual(fresh.pin,first.pin);s.close()
 const beforeDeath=db()
 s=await asyncDocumentSession(store('before'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'rolled-back'),/outcome uncertain/)
 assert.deepEqual(db(),beforeDeath)
 await assert.rejects(s.recover(fresh.id,'adopt','rolled-back'),/no matching/)
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 s=await asyncDocumentSession(store('after'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'original-choice'),/outcome uncertain/)
 const committed={revision:1,jobs:live.jobs.map((x,i)=>({...x,assigned:i===0}))}
 assert.deepEqual(state(),committed);assert.deepEqual(db().east,east)
 const saved=journal().reviews.find(r=>r.id===fresh.id)
 const receipt=await s.recover(fresh.id,'adopt','original-choice');assert.equal(receipt.input.index,1);assert.deepEqual(receipt.state,committed);assert.deepEqual(receipt,saved.adopt)
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 await assert.rejects(asyncDocumentSession(base,{owner:'wrong-owner'}),/different owner/)
 s=await asyncDocumentSession(base,{owner});assert.deepEqual(await s.recover(fresh.id,'adopt','original-choice'),receipt)
 await assert.rejects(s.recover(fresh.id,'adopt','wrong-key'),/no matching/)
 const undone=await s.undo(fresh.id,'reversal','original-choice');assert.equal(undone.parent,receipt.id);assert.deepEqual(await s.recover(fresh.id,'undo','reversal'),undone)
 assert.deepEqual(state(),{...live,revision:2});assert.deepEqual(db().east,east)
 console.log('Native Rust application-owned dispatch: exact compare pin, independent same-revision stale CAS, pre/post publication exit, original receipt/undo, unrelated resource PASS')
}finally{try{s?.close()}catch{};try{mem?.close()}catch{};rmSync(dir,{recursive:true,force:true})}
