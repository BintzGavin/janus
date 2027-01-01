import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentProvider} from '../sdk/janus.mjs'
import {sqliteProjectionStore} from '../sdk/janus_compose.mjs'

const [file,resource,owner,op,...args]=process.argv.slice(2)
const db=new DatabaseSync(file)
db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL')
function readState(d){
  const team=d.prepare('SELECT revision,capacity,note FROM teams WHERE id=?').get(resource)
  return {...team,jobs:d.prepare('SELECT id,hours,urgency,scheduled FROM repairs WHERE team=? ORDER BY id COLLATE BINARY').all(resource)
    .map(j=>({...j,scheduled:Boolean(j.scheduled)}))}
}
function writeState(d,next,prior){
  assert.deepEqual(next.jobs.map(({scheduled,...row})=>row),prior.jobs.map(({scheduled,...row})=>row))
  const update=d.prepare('UPDATE repairs SET scheduled=? WHERE team=? AND id=?')
  for(const job of next.jobs)assert.equal(update.run(Number(job.scheduled),resource,job.id).changes,1)
  assert.equal(d.prepare('UPDATE teams SET revision=?,capacity=?,note=? WHERE id=?').run(next.revision,next.capacity,next.note,resource).changes,1)
}
const app={
  view:s=>s,
  quote(s,x){
    const j=s.jobs.find(j=>j.id===x.job)
    return {ok:Boolean(j&&!s.jobs.some(x=>x.scheduled)&&j.hours<=s.capacity),
      urgency:j?.urgency??0,remaining:j?s.capacity-j.hours:s.capacity}
  },
  apply(s,x){const j=s.jobs.find(j=>j.id===x.job);j.scheduled=true;s.capacity-=j.hours;s.revision++},
  undo(s){const j=s.jobs.find(j=>j.scheduled);j.scheduled=false;s.capacity+=j.hours;s.revision++}
}
const storage=sqliteProjectionStore(db,{resource,readState,writeState})
let session
try{
 session=await asyncDocumentProvider(storage,app,{contract:'repair.dispatch/1',create:op==='init'})
 if(op!=='init')assert.equal(session.owner,owner,'different document owner')
 const output=op==='init'?{owner:session.owner,state:await session.state()}:await session[op](...args.map(JSON.parse))
 if(op==='approveReceiptKeyed'&&args.includes('"node-no-ack"'))process.exit(92)
 console.log(JSON.stringify(output))
}finally{session?.close();db.close()}
