import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {Readable,Writable} from 'node:stream'
import {mkdtempSync,rmSync,readFileSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {fileURLToPath} from 'node:url'
import crypto from 'node:crypto'
import {syncBuiltinESMExports} from 'node:module'
import {performance} from 'node:perf_hooks'
let serial=0
crypto.randomUUID=()=>{const s=(++serial).toString(16).padStart(32,'0');return s.slice(0,8)+'-'+s.slice(8,12)+'-'+s.slice(12,16)+'-'+s.slice(16,20)+'-'+s.slice(20)}
syncBuiltinESMExports()
const {asyncDocumentSession,executableDocumentStore,residentDocumentStore,serveResidentStorage}=await import('../sdk/janus_compose.mjs')
const python=process.env.JANUS_PYTHON
assert(python?.startsWith('/'),'supply the existing absolute Python executable as JANUS_PYTHON')
const owner=fileURLToPath(new URL('./resident-storage-owner.py',import.meta.url))
const root=mkdtempSync(join(tmpdir(),'janus-resident-'))
function seed(file,count){
  const db=new DatabaseSync(file)
  db.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
   CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT,WITHOUT ROWID;
   CREATE TABLE scopes(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
   CREATE TABLE items(scope TEXT,id INTEGER,qty INTEGER NOT NULL,used INTEGER NOT NULL CHECK(used BETWEEN 0 AND qty),PRIMARY KEY(scope,id));
   INSERT INTO scopes VALUES('main',0),('other',9);
   INSERT INTO items VALUES('other',1,99,9);
   INSERT INTO janus_projection_journal VALUES('other','{"keep":true}');`)
  for(let i=0;i<count;i++)db.prepare('INSERT INTO items VALUES(?,?,?,?)').run('main',i,7+(i*13)%23,0)
  return db
}
function store(file,mode,audit,loss=false){
  const args=['-B',owner,file,mode,audit,...(loss?['lose']:[])]
  return mode==='resident'?residentDocumentStore(python,args):executableDocumentStore(python,args)
}
const plan={schema:'compose.json/1',write:'rows',metric:'score',order:'max',
 score:'export default s=>({score:s.rows.reduce((n,r)=>n+r.used,0)})',
 policies:{small:'export default s=>s.rows.map(r=>({...r,used:Math.min(r.qty,2)}))',large:'export default s=>s.rows.map(r=>({...r,used:Math.min(r.qty,5)}))'},
 routes:[['small'],['large']]}
function untouched(db){
 assert.equal(db.prepare("SELECT used FROM items WHERE scope='other'").get().used,9)
 assert.equal(db.prepare("SELECT body FROM janus_projection_journal WHERE resource='other'").get().body,'{"keep":true}')
}
async function exercise(label,count,mode){
 const file=join(root,label+'-'+mode+'.db'),audit=join(root,label+'-'+mode+'.pid')
 const db=seed(file,count),s=store(file,mode,audit);serial=0
 let session
 const start=performance.now(),cpu=process.cpuUsage(),ids=[]
 try{
   session=await asyncDocumentSession(s,{create:true})
   const initial=await session.state();assert.equal(initial.rows.length,count)
   let r
   for(let i=0;i<5;i++){r=await session.compare(plan);ids.push(r.id);assert.equal(r.winner,2)}
   const t=performance.now()
   for(let i=0;i<12;i++)assert.deepEqual(await session.state(),initial)
   const reads=performance.now()-t
   db.exec("UPDATE items SET qty=qty+1 WHERE scope='main' AND id=1")
   await assert.rejects(session.approve(r.id,1,'stale'))
   const changed=await session.state()
   r=await session.compare(plan);ids.push(r.id)
   const prior=await s.read()
   const adopted=await session.approve(r.id,1,'choice')
   assert.deepEqual(adopted.state,{revision:1,rows:changed.rows.map(x=>({...x,used:2}))})
   assert.deepEqual(await session.recover(r.id,'adopt','choice'),adopted)
   assert.equal(await s.commit(prior,{state:prior.state,meta:prior.meta}),false)
   const reversed=await session.undo(r.id,'reverse','choice')
   assert.equal(reversed.parent,adopted.id);assert.deepEqual(reversed.state,{...changed,revision:2})
   untouched(db)
   const journal=db.prepare("SELECT body FROM janus_projection_journal WHERE resource='main'").get().body
   const elapsed=performance.now()-start,d=process.cpuUsage(cpu)
   const processes=readFileSync(audit,'utf8').trim().split('\n').length
   return {proof:{ids,owner:session.owner,adopted,reversed,journal:crypto.createHash('sha256').update(journal).digest('hex')},elapsed,reads,consumerCpu:(d.user+d.system)/1e3,processes}
 }finally{session?.close();s.close?.();db.close()}
}
try{
 for(const [label,count] of [['inventory',46],['work-orders',130]]){
   const a=await exercise(label,count,'oneshot'),b=await exercise(label,count,'resident')
   assert.deepEqual(a.proof,b.proof);assert.equal(b.processes,1);assert(a.processes>10)
   console.log(label,'exact matched receipt/journal',a.proof.journal,'wallMs',a.elapsed,b.elapsed,'12-readsMs',a.reads,b.reads,'processes',a.processes,b.processes,'consumerCpuMs',a.consumerCpu,b.consumerCpu)
 }
 const file=join(root,'lost.db'),audit=join(root,'lost.pid'),db=seed(file,17)
 let s=store(file,'resident',audit,true),p=await asyncDocumentSession(s,{create:true})
 const ownerId=p.owner,r=await p.compare(plan)
 await assert.rejects(p.approve(r.id,1,'original'),/uncertain/)
 assert.equal(db.prepare("SELECT rev FROM scopes WHERE id='main'").get().rev,1)
 await assert.rejects(p.approve(r.id,1,'different'))
 assert.equal(readFileSync(audit,'utf8').trim().split('\n').length,1)
 p.close();s.close()
 s=store(file,'resident',audit);p=await asyncDocumentSession(s,{owner:ownerId})
 const a=await p.recover(r.id,'adopt','original');assert.equal(a.state.revision,1)
 await assert.rejects(p.recover(r.id,'adopt','different'))
 const u=await p.undo(r.id,'undo','original');assert.equal(u.parent,a.id);assert.equal(u.state.revision,2)
 untouched(db);p.close();s.close();db.close()
 console.log('real owner exit after actual commit: exact original recovery and reversal PASS')
 // Direct Node producer receives split frames and returns exact sequence. No
 // extra transport/DB integration needed to prove strict parser behavior.
 let bytes=[],calls=0
 const out=new Writable({write(chunk,_,cb){bytes.push(Buffer.from(chunk));cb()}})
 const chunks=Readable.from([Buffer.from('0\t{"op":"re'),Buffer.from('ad","args":[]}\n1\t{"op":"read","args":[]}\n')])
 await serveResidentStorage({read:()=>{calls++;return {state:{revision:calls}}},commit:()=>false},{stdin:chunks,stdout:out})
 assert.equal(Buffer.concat(bytes).toString(),'0\t{"result":{"state":{"revision":1}}}\n1\t{"result":{"state":{"revision":2}}}\n')
 assert.equal(calls,2)
 await assert.rejects(serveResidentStorage({read:()=>{throw Error('callback called')},commit:()=>false},{stdin:Readable.from([Buffer.from('2\t{"op":"read","args":[]}\n')]),stdout:out}),/sequence/)
 for(const reply of ['1\t{"result":{"state":{}}}\n','0\t{"result":{"state":{}}}\n0\t{"result":{"state":{}}}\n','0\t{"result":false}\n','0\t{"result":{"state":{"x":1,"x":2}}}\n']){
   const f=residentDocumentStore(process.execPath,['--input-type=module','-e','process.stdin.once("data",()=>process.stdout.write('+JSON.stringify(reply)+'))'],{timeoutMs:500})
   try{await assert.rejects(f.read());await assert.rejects(f.read(),/closed/)}finally{f.close()}
 }
 const stalled=residentDocumentStore(process.execPath,['--input-type=module','-e','process.stdin.once("data",()=>setTimeout(()=>{},10000))'],{timeoutMs:100})
 try{const pending=stalled.read();await assert.rejects(stalled.read(),/busy/);await assert.rejects(pending,/deadline/);await assert.rejects(stalled.read(),/closed/)}finally{stalled.close()}
 console.log('Node producer split/sequence and consumer malformed/duplicate/deadline/exclusive controls PASS')
}finally{rmSync(root,{recursive:true,force:true})}
