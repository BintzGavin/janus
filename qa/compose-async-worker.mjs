import {Worker} from 'node:worker_threads'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import assert from 'node:assert/strict'
import {asyncDocumentSession,memorySession,documentSession} from '../sdk/janus_compose.mjs'
import {seed,buildPlan} from '../examples/repair-queue/compare.mjs'

const dir=mkdtempSync(join(tmpdir(),'janus-async-worker-'))
const file=join(dir,'repairs.db')
const worker=`
const {parentPort,workerData}=require('node:worker_threads')
const {DatabaseSync}=require('node:sqlite')
const {isDeepStrictEqual}=require('node:util')
const db=new DatabaseSync(workerData.file)
db.exec('PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000')
if(workerData.seed){
  db.exec("CREATE TABLE companies(id TEXT PRIMARY KEY, revision INTEGER NOT NULL, technician TEXT NOT NULL);CREATE TABLE jobs(company TEXT NOT NULL,id TEXT NOT NULL,position INTEGER NOT NULL,minutes INTEGER NOT NULL CHECK(minutes>0),priority INTEGER NOT NULL,zone TEXT NOT NULL,schedule INTEGER,PRIMARY KEY(company,id));CREATE TABLE decision_journal(company TEXT PRIMARY KEY,body TEXT NOT NULL);CREATE TABLE audit(v TEXT NOT NULL);INSERT INTO audit VALUES('untouched');INSERT INTO companies VALUES('repair',0,'evening'),('other',0,'other tenant');INSERT INTO jobs VALUES('other','Z',0,10,1,'north',NULL)")
  const ins=db.prepare("INSERT INTO jobs VALUES('repair',?,?,?,?,?,NULL)")
  workerData.seed.work.remaining.forEach((j,i)=>ins.run(j.id,i,j.minutes,j.priority,j.zone))
}
function read(){
 const app=db.prepare("SELECT revision,technician FROM companies WHERE id='repair'").get()
 const jobs=db.prepare("SELECT id,minutes,priority,zone,schedule FROM jobs WHERE company='repair' ORDER BY position").all()
 const toJob=({schedule,...j})=>j
 const state={revision:app.revision,work:{remaining:jobs.filter(j=>j.schedule===null).map(toJob),scheduled:jobs.filter(j=>j.schedule!==null).sort((a,b)=>a.schedule-b.schedule).map(toJob)},technician:app.technician}
 const journal=db.prepare("SELECT body FROM decision_journal WHERE company='repair'").get()
 return {state,...(journal?{meta:JSON.parse(journal.body)}:{})}
}
function consistentRead(){db.exec('BEGIN');try{const value=read();db.exec('COMMIT');return value}catch(e){if(db.isTransaction)db.exec('ROLLBACK');throw e}}
function commit(prior,next){
 db.exec('BEGIN IMMEDIATE')
 try{
   const now=read()
   if(JSON.stringify(now)!==JSON.stringify(prior)){db.exec('ROLLBACK');return false}
   const planned=next.state
   if(planned.revision!==now.state.revision){
     if(planned.revision!==now.state.revision+1)throw Error('unexpected application revision')
     const all=[...planned.work.remaining,...planned.work.scheduled]
     if(all.length!==now.state.work.remaining.length+now.state.work.scheduled.length||new Set(all.map(j=>j.id)).size!==all.length)throw Error('invalid job set')
     const upd=db.prepare("UPDATE jobs SET schedule=? WHERE company='repair' AND id=? AND minutes=? AND priority=? AND zone=?")
     for(const [i,j] of all.entries()){
       const schedule=i<planned.work.remaining.length?null:i-planned.work.remaining.length
       if(upd.run(schedule,j.id,j.minutes,j.priority,j.zone).changes!==1)throw Error('invalid job data')
     }
     db.prepare("UPDATE companies SET revision=?,technician=? WHERE id='repair'").run(planned.revision,planned.technician)
   }else if(JSON.stringify(planned)!==JSON.stringify(now.state))throw Error('business write without revision')
   db.prepare("INSERT INTO decision_journal VALUES('repair',?) ON CONFLICT(company) DO UPDATE SET body=excluded.body").run(JSON.stringify(next.meta))
   if(!isDeepStrictEqual(read(),next))throw Error('adapter did not produce exactly the proposed state and journal')
   db.exec('COMMIT');return true
 }catch(e){if(db.isTransaction)db.exec('ROLLBACK');throw e}
}
parentPort.on('message',({id,op,args})=>{
 try{
 let value
 if(op==='read')value=consistentRead()
 if(op==='commit'){value=commit(args[0],args[1]);if(args[2]&&value===true)process.exit(17)}
 if(op==='editSameRevision'){db.exec("UPDATE companies SET technician='same revision edit' WHERE id='repair'");value=true}
 if(op==='edit'){db.exec("BEGIN IMMEDIATE;UPDATE companies SET revision=revision+1,technician='ordinary app edit' WHERE id='repair';COMMIT");value=true}
 if(op==='other')value={company:db.prepare("SELECT * FROM companies WHERE id='other'").get(),job:db.prepare("SELECT * FROM jobs WHERE company='other'").get(),audit:db.prepare('SELECT * FROM audit').all()}
 parentPort.postMessage({id,value})
 }catch(e){parentPort.postMessage({id,error:e.message})}
})
`
function open(initial,dbFile=file){
 const w=new Worker(worker,{eval:true,workerData:{file:dbFile,seed:initial}})
 let id=0,dead=false
 const pending=new Map()
 const fail=e=>{dead=true;for(const p of pending.values())p.reject(e);pending.clear()}
 w.on('error',fail);w.on('exit',code=>fail(Error('storage process exited '+code)))
 w.on('message',({id,value,error})=>{const p=pending.get(id);pending.delete(id);error?p.reject(Error(error)):p.resolve(value)})
 return {request(op,...args){if(dead)return Promise.reject(Error('storage process exited'));return new Promise((resolve,reject)=>{const n=id++;pending.set(n,{resolve,reject});w.postMessage({id:n,op,args})})},close:()=>w.terminate()}
}
let app=open(seed),other,s,lose=false,beforeCommit,commitCalls=0,failRead=false,failNextReadAfterCommit=false
const storage={
 read:()=>{if(failRead){failRead=false;throw Error('injected next read failed')}return app.request('read')},
 async commit(prior,next){
   commitCalls++
   if(beforeCommit){const hook=beforeCommit;beforeCommit=undefined;await hook()}
   const flag=lose;lose=false
   const result=await app.request('commit',prior,next,flag)
   if(result&&failNextReadAfterCommit){failNextReadAfterCommit=false;failRead=true}
   return result
 }
}
try{
 // The real async worker is incompatible with the old synchronous storage API.
 assert.throws(()=>documentSession(storage,{create:true}),/invalid application document/)
 s=await asyncDocumentSession(storage,{create:true})
 const owner=s.owner
 other=open()
 const untouched=await other.request('other')
 const plan=buildPlan(dir,[['urgent','short'],['short','urgent']])
 const original=await s.state()
 assert.deepEqual(original,seed)
 const r=await s.compare(plan)
 const b=await s.evidence(r.id)
 assert.deepEqual(b.variants[1].draft.scheduled.map(j=>j.id),['C','G'])
 assert.deepEqual(b.variants[2].draft.scheduled.map(j=>j.id),['G','C'])
 assert.deepEqual(b.variants[1].metrics,{minutes:60,weighted:12,remaining:6})
 assert.deepEqual(b.variants[2].metrics,{minutes:60,weighted:12,remaining:6})
 assert.deepEqual(await s.state(),seed)
 const mem=memorySession(seed),mr=await mem.compare(plan);assert.equal(mr.pin,r.pin);mem.close()
 assert.equal((await s.replay(r.id)).matches,true)
 // An actual separate application connection writes after the snapshot but
 // before CAS. Neither new journal entry nor business draft may be published.
 beforeCommit=()=>other.request('edit')
 const calls=commitCalls
 await assert.rejects(s.compare(plan),/document changed/)
 assert.equal(commitCalls,calls+1)
 assert.equal((await s.history()).length,1)
 assert.equal((await s.state()).technician,'ordinary app edit')
 await assert.rejects(s.approve(r.id,1,'stale'),/changed|revision/)
 beforeCommit=()=>other.request('editSameRevision')
 await assert.rejects(s.compare(plan),/document changed/)
 assert.equal((await s.history()).length,1)
 assert.equal((await s.state()).technician,'same revision edit')
 const fresh=await s.compare(plan)
 const p=s.state();await assert.rejects(s.history(),/busy/);await p
 // Failure after SQL COMMIT but before receiving a reply.
 lose=true
 const attempts=commitCalls
 await assert.rejects(s.approve(fresh.id,1,'dispatch'),/outcome uncertain/)
 assert.equal(commitCalls,attempts+1)
 // Direct update cannot enter another transaction after an unknown commit.
 await assert.rejects(s.update(draft=>{draft.revision++}),/outcome uncertain/)
 assert.equal(commitCalls,attempts+1)
 s.close()
 await app.close()
 app=open()
 await assert.rejects(asyncDocumentSession(storage,{owner:'wrong'}),/different owner/)
 s=await asyncDocumentSession(storage,{owner})
 const a=await s.recover(fresh.id,'adopt','dispatch')
 assert.equal(a.state.revision,2)
 assert.deepEqual(a.state.work.scheduled.map(j=>j.id),['C','G'])
 assert.deepEqual(await s.state(),a.state)
 await assert.rejects(s.recover(fresh.id,'adopt','wrong'),/matching/)
 lose=true
 await assert.rejects(s.undo(fresh.id,'reverse','dispatch'),/outcome uncertain/)
 s.close();await app.close();app=open();s=await asyncDocumentSession(storage,{owner})
 const u=await s.recover(fresh.id,'undo','reverse')
 assert.equal(u.state.revision,3)
 assert.deepEqual(u.state.work,seed.work)
 assert.equal(u.state.technician,'same revision edit')
 assert.deepEqual(await s.recover(fresh.id,'undo','reverse'),u)
 assert.deepEqual(await other.request('other'),untouched)
 const imported=await s.compareArchived(b,{expectedPin:r.pin,compatible:(old,next)=>Array.isArray(old.work.remaining)&&Array.isArray(next.work.remaining)})
 assert.equal(imported.sourcePin,r.pin)
 assert.equal((await s.evidence(imported.id)).spec.portable.sourcePin,r.pin)
 const extended=await s.extend(imported.id,1,[['zone']])
 assert.equal((await s.replay(extended.id)).matches,true)
 const frontier=await s.frontier(extended.id,{weighted:'max',minutes:'min'})
 assert.ok(frontier.frontier.length)
 // A successful CAS returns its confirmed receipt without an extra
 // database read, so losing reachability immediately after ACK cannot
 // retroactively turn a confirmed mutation into an approval failure.
 const confirmed=await s.compare(plan)
 failNextReadAfterCommit=true
 const exact=await s.approve(confirmed.id,1,'confirmed')
 assert.ok(exact.id)
 await assert.rejects(s.recover(confirmed.id,'adopt','confirmed'),/injected next read failed/)
 assert.deepEqual(await s.recover(confirmed.id,'adopt','confirmed'),exact)
 await s.undo(confirmed.id,'confirmed-reverse','confirmed')
 const next=await s.compare(plan)
 await other.request('edit')
 await assert.rejects(s.approve(next.id,1,'late'),/changed|revision/)
 assert.deepEqual(await s.recover(fresh.id,'adopt','dispatch'),a)
 // Enrollment uncertainty returns the attempted identity, so no retry
 // create is needed to locate the committed journal.
 const enrollmentFile=join(dir,'enrollment.db')
 let enrollApp=open(seed,enrollmentFile),enrollmentOwner
 try{
  const enrollStorage={read:()=>enrollApp.request('read'),commit:(prior,next)=>enrollApp.request('commit',prior,next,true)}
  try{await asyncDocumentSession(enrollStorage,{create:true});assert.fail('expected uncertain enrollment')}
  catch(error){assert.match(error.message,/outcome uncertain/);assert.match(error.owner,/^[0-9a-f-]{36}$/);enrollmentOwner=error.owner}
  await enrollApp.close();enrollApp=open(null,enrollmentFile)
  const check=await asyncDocumentSession({read:()=>enrollApp.request('read'),commit:(prior,next)=>enrollApp.request('commit',prior,next)},{owner:enrollmentOwner})
  assert.deepEqual(await check.state(),seed);assert.equal((await check.history()).length,0);check.close()
 }finally{await enrollApp.close()}
 console.log('Actual async SQLite worker normalized repair tables: independent 2-route oracle + matching memory pin, CAS race, no blind retry, lost reply after commit, owner reconnect, keyed recovery/reversal, stale refusal, unrelated rows, one in-flight call PASS')
}finally{s?.close();await app.close();await other?.close();rmSync(dir,{recursive:true,force:true})}
