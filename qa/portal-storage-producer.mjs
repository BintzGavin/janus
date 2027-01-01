import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'
import {asyncDocumentSession,memorySession,executableDocumentStore} from '../sdk/janus_compose.mjs'
const script=fileURLToPath(new URL('../examples/executable-storage/warehouse.mjs',import.meta.url))
const py=fileURLToPath(new URL('../examples/executable-storage/warehouse.py',import.meta.url))
const dir=mkdtempSync(join(tmpdir(),'janus-portal-storage-')),file=join(dir,'warehouse.db')
const plan={schema:'compose.json/1',write:'inventory',metric:'reserved',order:'max',score:'export default s=>({reserved:s.inventory.reduce((n,x)=>n+x.reserved,0)})',policies:{small:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?2:1),reserved:x.reserved+(x.sku==="A"?2:1)}))',large:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?4:2),reserved:x.reserved+(x.sku==="A"?4:2)}))'},routes:[['small'],['large']]}
let peer,s
try{
 peer=new DatabaseSync(file)
 peer.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE warehouses(id TEXT PRIMARY KEY, revision INTEGER NOT NULL);CREATE TABLE bins(warehouse TEXT,sku TEXT,available INTEGER NOT NULL CHECK(available>=0),reserved INTEGER NOT NULL CHECK(reserved>=0),PRIMARY KEY(warehouse,sku));CREATE TABLE journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;INSERT INTO warehouses VALUES('west',0),('east',11);INSERT INTO bins VALUES('west','A',8,0),('west','B',5,0),('east','A',60,3);INSERT INTO journal VALUES('unrelated','{"leave":"alone"}');`)
 const state=()=>({revision:peer.prepare("SELECT revision FROM warehouses WHERE id='west'").get().revision,inventory:peer.prepare("SELECT sku,available,reserved FROM bins WHERE warehouse='west' ORDER BY sku").all().map(x=>({...x}))})
 const journal=()=>peer.prepare("SELECT body FROM journal WHERE resource='west'").get()?.body
 const unrelated=()=>[...peer.prepare("SELECT * FROM warehouses WHERE id='east'").all(),...peer.prepare("SELECT * FROM bins WHERE warehouse='east'").all(),...peer.prepare("SELECT * FROM journal WHERE resource='unrelated'").all()].map(x=>({...x}))
 const initial=state(),untouched=unrelated()
 const portal=(mode='normal',timeoutMs=5000)=>executableDocumentStore(process.argv[2],[file,mode],{timeoutMs})
 const node=()=>executableDocumentStore(process.execPath,[script,file,'normal'])
 const python=()=>executableDocumentStore('/usr/bin/python3',[py,file,'normal'])
 let n=0,intercept=null
 const base=portal(),wrapped={read:base.read,async commit(p,q){n++;if(intercept){const f=intercept;intercept=null;f()}return base.commit(p,q)}}
 s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
 const first=await s.compare(plan),e=await s.evidence(first.id)
 assert.equal(first.winner,2);assert.deepEqual(state(),initial)
 assert.deepEqual(e.variants[1].draft,[{sku:'A',available:6,reserved:2},{sku:'B',available:4,reserved:1}])
 const mem=memorySession(initial);assert.equal((await mem.compare(plan)).pin,first.pin);mem.close()
 const j=journal(),count=n
 intercept=()=>peer.exec("UPDATE bins SET available=9 WHERE warehouse='west' AND sku='A'")
 await assert.rejects(s.compare(plan,{reuse:false}),/document changed/)
 assert.equal(n,count+1);assert.equal(journal(),j)
 await assert.rejects(s.approve(first.id,1,'stale'),/state changed|review changed|stale/)
 const live=state(),fresh=await s.compare(plan);assert.notEqual(fresh.pin,first.pin);s.close()
 const oldJournal=journal()
 await assert.rejects(asyncDocumentSession(portal(),{owner:"not-original-owner"}),/owner/)
 assert.deepEqual(state(),live);assert.equal(journal(),oldJournal)
 s=await asyncDocumentSession(portal('before'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'before'),/outcome uncertain/)
 assert.deepEqual(state(),live);assert.equal(journal(),oldJournal)
 await assert.rejects(s.recover(fresh.id,'adopt','before'),/no matching/);s.close()
 // Real successful SQLite COMMIT then the Portal application exits unsuccessfully.
 s=await asyncDocumentSession(portal('after'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'portal-after'),/outcome uncertain/)
 const committed=state(),committedJournal=journal();assert.deepEqual(committed,{revision:1,inventory:[{sku:'A',available:7,reserved:2},{sku:'B',available:4,reserved:1}]})
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 // Original owner and key recovered through the existing Python producer,
 // against the same normalized SQLite state/journal, not a copied fixture.
 s=await asyncDocumentSession(python(),{owner})
 const receipt=await s.recover(fresh.id,'adopt','portal-after')
 assert.equal(receipt.input.index,1);assert.deepEqual(receipt.state,committed)
 assert.deepEqual(receipt,JSON.parse(journal()).reviews.find(x=>x.id===fresh.id).adopt)
 await assert.rejects(s.recover(fresh.id,'adopt','wrong-key'),/no matching/)
 assert.deepEqual(state(),committed);assert.equal(journal(),committedJournal)
 const reversed=await s.undo(fresh.id,'py-reversal','portal-after')
 assert.equal(reversed.parent,receipt.id);assert.deepEqual(state(),{...live,revision:2});s.close()
 s=await asyncDocumentSession(portal(),{owner})
 assert.deepEqual(await s.recover(fresh.id,'undo','py-reversal'),reversed)
 const partial=await s.compare(plan);s.close()
 // Actual successful commit then prefix-only stdout and write error.
 s=await asyncDocumentSession(portal('partial'),{owner})
 await assert.rejects(s.approve(partial.id,1,'partial'),/outcome uncertain/)
 const partialState=state(),partialJournal=journal();assert.equal(partialState.revision,3);s.close()
 s=await asyncDocumentSession(node(),{owner})
 const p=await s.recover(partial.id,'adopt','partial')
 assert.deepEqual(p.state,partialState);assert.deepEqual(state(),partialState)
 assert.equal(p.input.index,1);assert.equal(journal(),partialJournal);s.close()
 const savedJournal=journal()
 // Real malformed executable input produces no stdout success acknowledgement.
 const bad=spawnSync(process.argv[2],[file,'normal'],{input:'{"op":"read","op":"commit","args":[]}\n',encoding:'utf8'})
 assert.notEqual(bad.status,0);assert.equal(bad.stdout,'');assert.equal(journal(),savedJournal);assert.deepEqual(state(),partialState)
 assert.deepEqual(unrelated(),untouched)
 console.log('Portal producer normalized SQLite native independent CAS/stale, precommit rollback, actual postcommit failure/partial output, Python/Node recovery/reversal, malformed executable no ACK PASS')
}finally{try{s?.close()}catch{};peer?.close();rmSync(dir,{recursive:true,force:true})}
