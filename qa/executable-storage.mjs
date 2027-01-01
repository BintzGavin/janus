import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync,readFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {asyncDocumentSession,memorySession,executableDocumentStore} from '../sdk/janus_compose.mjs'
const python='/usr/bin/python3',script=fileURLToPath(new URL('../examples/executable-storage/warehouse.py',import.meta.url))
const dir=mkdtempSync(join(tmpdir(),'janus-executable-')),file=join(dir,'warehouse.db')
const plan={schema:'compose.json/1',write:'inventory',metric:'reserved',order:'max',score:'export default s=>({reserved:s.inventory.reduce((n,x)=>n+x.reserved,0)})',policies:{small:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?2:1),reserved:x.reserved+(x.sku==="A"?2:1)}))',large:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?4:2),reserved:x.reserved+(x.sku==="A"?4:2)}))'},routes:[['small'],['large']]}
let peer,s
try{
 peer=new DatabaseSync(file);peer.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE warehouses(id TEXT PRIMARY KEY, revision INTEGER NOT NULL);CREATE TABLE bins(warehouse TEXT,sku TEXT,available INTEGER NOT NULL CHECK(available>=0),reserved INTEGER NOT NULL CHECK(reserved>=0),PRIMARY KEY(warehouse,sku));CREATE TABLE journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;INSERT INTO warehouses VALUES('west',0),('east',11);INSERT INTO bins VALUES('west','A',8,0),('west','B',5,0),('east','A',60,3);INSERT INTO journal VALUES('unrelated','{"leave":"alone"}');`)
 const store=(mode='normal',timeoutMs=5000)=>executableDocumentStore(python,[script,file,mode],{timeoutMs})
 const state=()=>({revision:peer.prepare("SELECT revision FROM warehouses WHERE id='west'").get().revision,inventory:peer.prepare("SELECT sku,available,reserved FROM bins WHERE warehouse='west' ORDER BY sku").all().map(x=>({...x}))})
 const journal=()=>peer.prepare("SELECT body FROM journal WHERE resource='west'").get()?.body
 const unrelated=()=>[...peer.prepare("SELECT * FROM warehouses WHERE id='east'").all(),...peer.prepare("SELECT * FROM bins WHERE warehouse='east'").all(),...peer.prepare("SELECT * FROM journal WHERE resource='unrelated'").all()].map(x=>({...x}))
 const initial=state(),untouched=unrelated(),base=store()
 let commits=0,intercept=null
 const wrapped={read:base.read,async commit(p,n){commits++;if(intercept){const fn=intercept;intercept=null;fn()}return base.commit(p,n)}}
 s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
 const first=await s.compare(plan),e=await s.evidence(first.id);assert.equal(first.winner,2)
 assert.deepEqual(e.variants[1].draft,[{sku:'A',available:6,reserved:2},{sku:'B',available:4,reserved:1}]);assert.deepEqual(e.variants[2].draft,[{sku:'A',available:4,reserved:4},{sku:'B',available:3,reserved:2}]);assert.deepEqual(state(),initial)
 const mem=memorySession(initial);assert.equal(first.pin,(await mem.compare(plan)).pin);mem.close()
 const originalJournal=journal(),count=commits
 intercept=()=>peer.exec("UPDATE bins SET available=9 WHERE warehouse='west' AND sku='A'")
 await assert.rejects(s.compare(plan,{reuse:false}),/document changed/);assert.equal(commits,count+1);assert.equal(journal(),originalJournal)
 await assert.rejects(s.approve(first.id,1,'stale'),/state changed|review changed|stale/)
 const live=state();assert.equal(live.revision,0);assert.equal(live.inventory[0].available,9)
 const fresh=await s.compare(plan);assert.notEqual(fresh.pin,first.pin);s.close()
 const before=journal()
 s=await asyncDocumentSession(store('before'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'rolled-back'),/outcome uncertain/)
 assert.deepEqual(state(),live);assert.equal(journal(),before)
 await assert.rejects(s.recover(fresh.id,'adopt','rolled-back'),/no matching/)
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 s=await asyncDocumentSession(store('after'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'original-choice'),/outcome uncertain/)
 const committed=state();assert.deepEqual(committed,{revision:1,inventory:[{sku:'A',available:7,reserved:2},{sku:'B',available:4,reserved:1}]})
 const saved=JSON.parse(journal()).reviews.find(r=>r.id===fresh.id)
 const receipt=await s.recover(fresh.id,'adopt','original-choice');assert.equal(receipt.input.index,1);assert.deepEqual(receipt.state,committed);assert.deepEqual(receipt,saved.adopt)
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 await assert.rejects(asyncDocumentSession(base,{owner:'wrong-owner'}),/different owner/)
 s=await asyncDocumentSession(base,{owner});assert.deepEqual(await s.recover(fresh.id,'adopt','original-choice'),receipt)
 await assert.rejects(s.recover(fresh.id,'adopt','wrong-key'),/no matching/)
 const undone=await s.undo(fresh.id,'reversal','original-choice');assert.equal(undone.parent,receipt.id);assert.deepEqual(await s.recover(fresh.id,'undo','reversal'),undone)
 assert.deepEqual(state(),{...live,revision:2});assert.deepEqual(unrelated(),untouched)
 const ambiguityReview=await s.compare(plan);s.close()
 const ambiguityState=state(),ambiguityJournal=journal()
 for(const mode of ['duplicate-false-true','duplicate-true-false']){
   s=await asyncDocumentSession(store(mode),{owner})
   await assert.rejects(s.approve(ambiguityReview.id,1,mode),/outcome uncertain/)
   await assert.rejects(s.recover(ambiguityReview.id,'adopt',mode),/no matching/)
   await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/)
   assert.deepEqual(state(),ambiguityState);assert.equal(journal(),ambiguityJournal);s.close()
 }
 await assert.rejects(store('duplicate-read').read(),/invalid storage reply/)
 assert.throws(()=>executableDocumentStore('relative'),/absolute/)
 await assert.rejects(store('bad').read(),/invalid storage reply/)
 await assert.rejects(store('oversize').read(),/exceeds/)
 const start=performance.now();await assert.rejects(store('sleep',1000).read(),/deadline/);assert.ok(performance.now()-start<3000)
 const pid=Number(readFileSync(file+'.pid','utf8'));let alive=true
 for(let i=0;i<100;i++){try{process.kill(pid,0)}catch(e){assert.equal(e.code,'ESRCH');alive=false;break}await new Promise(r=>setTimeout(r,10))}assert.equal(alive,false,'timed-out direct child still exists')
 console.log('External executable storage: native application SQLite + independent writer, exact pin and row outcome, stale CAS, actual pre/post-commit process death, original receipt, undo, frame/cap/deadline, duplicate reply quarantine and child reaping PASS')
}finally{try{s?.close()}catch{};peer?.close();rmSync(dir,{recursive:true,force:true})}
