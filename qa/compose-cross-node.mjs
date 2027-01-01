import {Worker} from 'node:worker_threads'
import {asyncDocumentSession} from '../sdk/janus_compose.mjs'
import {digest} from '../sdk/compose_engine.mjs'
import {buildPlan} from '../examples/repair-queue/compare.mjs'
const [file,op,owner,...argumentsJson]=process.argv.slice(2),args=argumentsJson.map(JSON.parse)
const routes=[['urgent','short'],['short','urgent']]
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
const w=new Worker(worker,{eval:true,workerData:{file,seed:null}})
let id=0,dead=false
const pending=new Map()
const fail=e=>{dead=true;for(const p of pending.values())p.reject(e);pending.clear()}
w.on('error',fail);w.on('exit',code=>fail(Error('storage process exited '+code)))
w.on('message',({id,value,error})=>{const p=pending.get(id);pending.delete(id);error?p.reject(Error(error)):p.resolve(value)})
function request(op,...args){if(dead)return Promise.reject(Error('storage process exited'));return new Promise((resolve,reject)=>{const n=id++;pending.set(n,{resolve,reject});w.postMessage({id:n,op,args})})}
const storage={read:()=>request('read'),commit:(prior,next)=>request('commit',prior,next,op==='lost-approve'||op==='lost-undo')}
let s
try{
 if(op==='digest')console.log(JSON.stringify(digest(args[0])))
 else{
  s=await asyncDocumentSession(storage,op==='init'?{create:true}:{owner})
  let result
  if(op==='init')result={owner:s.owner}
  else if(op==='compare')result=await s.compare(buildPlan(args[0],routes))
  else if(op==='lost-approve')result=await s.approve(...args)
  else if(op==='lost-undo')result=await s.undo(...args)
  else result=await s[op](...args)
  console.log(JSON.stringify(result))
 }
}catch(e){
 if((op==='lost-approve'||op==='lost-undo')&&/outcome uncertain/.test(e.message))process.exitCode=17
 else{console.error(e.stack);process.exitCode=1}
}finally{s?.close();await w.terminate()}
