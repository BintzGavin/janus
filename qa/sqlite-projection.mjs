import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'
import {asyncDocumentSession,memorySession,sqliteProjectionStore} from '../sdk/janus_compose.mjs'
const tenant='west'
function open(file){const db=new DatabaseSync(file);db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL');return db}
function readState(db){
 const w=db.prepare('SELECT revision FROM warehouses WHERE id=?').get(tenant)
 return {revision:w.revision,inventory:db.prepare('SELECT sku,available,reserved FROM bins WHERE warehouse=? ORDER BY sku COLLATE BINARY').all(tenant).map(r=>({...r}))}
}
function mapper(db,next,prior,fail=false){
 assert.deepEqual(next.inventory.map(x=>x.sku),prior.inventory.map(x=>x.sku))
 const up=db.prepare('UPDATE bins SET available=?,reserved=? WHERE warehouse=? AND sku=?')
 for(const x of next.inventory){assert.equal(up.run(x.available,x.reserved,tenant,x.sku).changes,1);if(fail)throw Error('injected mapper failure after real row update')}
 assert.equal(db.prepare('UPDATE warehouses SET revision=? WHERE id=?').run(next.revision,tenant).changes,1)
}
function store(db,fail=false){return sqliteProjectionStore(db,{resource:tenant,readState,writeState:(d,n,p)=>{mapper(d,n,p,fail)}})}
const plan={schema:'compose.json/1',write:'inventory',metric:'reserved',order:'max',score:'export default s=>({reserved:s.inventory.reduce((n,x)=>n+x.reserved,0)})',policies:{small:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?2:1),reserved:x.reserved+(x.sku==="A"?2:1)}))',large:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?4:2),reserved:x.reserved+(x.sku==="A"?4:2)}))'},routes:[['small'],['large']]}
if(process.argv[2]==='lost'){
 const [, , ,file,owner,id,key]=process.argv,db=open(file),base=store(db)
 const s=await asyncDocumentSession({read:base.read,async commit(p,n){const ok=await base.commit(p,n);if(ok)process.exit(91);return ok}},{owner})
 await s.approve(id,1,key);throw Error('commit should have exited before ACK')
}
const dir=mkdtempSync(join(tmpdir(),'janus-projection-')),file=join(dir,'warehouse.db')
let db,peer,s
try{
 db=open(file);db.exec(`PRAGMA journal_mode=WAL; CREATE TABLE warehouses(id TEXT PRIMARY KEY, revision INTEGER NOT NULL);CREATE TABLE bins(warehouse TEXT,sku TEXT,available INTEGER NOT NULL CHECK(available>=0),reserved INTEGER NOT NULL CHECK(reserved>=0),PRIMARY KEY(warehouse,sku));CREATE TABLE main.janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;INSERT INTO warehouses VALUES('west',0),('east',11);INSERT INTO bins VALUES('west','A',8,0),('west','B',5,0),('east','A',60,3);INSERT INTO janus_projection_journal VALUES('unrelated','{"leave":"alone"}');`)
 peer=open(file)
 const unrelated=()=>[...peer.prepare("SELECT * FROM warehouses WHERE id='east'").all(),...peer.prepare("SELECT * FROM bins WHERE warehouse='east'").all(),...peer.prepare("SELECT * FROM janus_projection_journal WHERE resource='unrelated'").all()].map(x=>({...x}))
 const untouched=unrelated(),base=store(db),initial=readState(peer)
 let commits=0,intercept=null
 const wrapped={read:base.read,async commit(p,n){commits++;if(intercept){const fn=intercept;intercept=null;fn()}return base.commit(p,n)}}
 s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
 const first=await s.compare(plan),e=await s.evidence(first.id);assert.equal(first.winner,2)
 assert.deepEqual(e.variants[1].draft,[{sku:'A',available:6,reserved:2},{sku:'B',available:4,reserved:1}])
 assert.deepEqual(e.variants[2].draft,[{sku:'A',available:4,reserved:4},{sku:'B',available:3,reserved:2}])
 assert.deepEqual(readState(peer),initial)
 const mem=memorySession(initial),mr=await mem.compare(plan);assert.equal(first.pin,mr.pin);mem.close()
 const originalJournal=(await base.read()).journal
 const count=commits;intercept=()=>peer.exec("UPDATE bins SET available=9 WHERE warehouse='west' AND sku='A'")
 await assert.rejects(s.compare(plan,{reuse:false}),/document changed/);assert.equal(commits,count+1);assert.equal((await base.read()).journal,originalJournal)
 await assert.rejects(s.approve(first.id,1,'stale'),/state changed|review changed|stale/)
 const live=readState(peer);assert.equal(live.revision,0);assert.equal(live.inventory[0].available,9)
 const next=await s.compare(plan);assert.notEqual(next.pin,first.pin);s.close()
 const before=(await base.read()).journal
 s=await asyncDocumentSession(store(db,true),{owner})
 await assert.rejects(s.approve(next.id,1,'rolled-back'),/outcome uncertain/)
 assert.deepEqual(readState(peer),live);assert.equal((await base.read()).journal,before)
 await assert.rejects(s.recover(next.id,'adopt','rolled-back'),/no matching/)
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 const child=spawnSync(process.execPath,[fileURLToPath(import.meta.url),'lost',file,owner,next.id,'original-choice'],{encoding:'utf8',timeout:15000});assert.equal(child.status,91,child.stderr);assert.equal(child.stdout,'')
 const committed=readState(peer);assert.deepEqual(committed,{revision:1,inventory:[{sku:'A',available:7,reserved:2},{sku:'B',available:4,reserved:1}]})
 await assert.rejects(asyncDocumentSession(base,{owner:'wrong-owner'}),/different owner/)
 s=await asyncDocumentSession(base,{owner})
 const receipt=await s.recover(next.id,'adopt','original-choice');assert.equal(s.owner,owner);assert.equal(receipt.input.index,1);assert.deepEqual(receipt.state,committed)
 await assert.rejects(s.recover(next.id,'adopt','wrong-key'),/no matching/)
 const journal=JSON.parse((await base.read()).journal),saved=journal.reviews.find(r=>r.id===next.id);assert.deepEqual(receipt,saved.adopt)
 const undone=await s.undo(next.id,'reversal','original-choice');assert.equal(undone.parent,receipt.id);assert.deepEqual(await s.recover(next.id,'undo','reversal'),undone)
 assert.deepEqual(readState(peer),{...live,revision:2});assert.deepEqual(unrelated(),untouched);assert.equal(db.isTransaction,false);assert.equal(peer.isTransaction,false)
 s.close();console.log('Normalized SQLite projection: independent route outcomes and pin, unchanged compare, ordinary writer CAS conflict, stale selection, real mapper rollback, process exit after durable publication, original receipt recovery, undo, unrelated rows PASS')
}finally{try{s?.close()}catch{};peer?.close();db?.close();rmSync(dir,{recursive:true,force:true})}
