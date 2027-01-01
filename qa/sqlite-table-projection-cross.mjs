import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
const [file,op,owner,...args]=process.argv.slice(2)
const db=new DatabaseSync(file)
db.exec('PRAGMA busy_timeout=5000;PRAGMA synchronous=FULL')
const config={resource:'medialab-1',revision:{table:'labs',keyColumn:'id',key:1,column:'rev'},collections:{
 requests:{table:'requests',scopeColumn:'lab',scopeValue:1,keyColumn:'id',fields:['id','minutes','priority','assigned','label'],writable:['assigned']},
 staff:{table:'staff',scopeColumn:'lab',scopeValue:1,keyColumn:'id',fields:['id','capacity'],writable:[]}}}
const plan={schema:'compose.json/1',write:'requests',metric:'priority',order:'max',score:'export default s=>({priority:s.requests.reduce((n,r)=>n+(r.assigned?r.priority:0),0)})',
 policies:{first:'export default s=>s.requests.map(r=>({...r,assigned:r.id===3?s.staff[0].id:null}))',second:'export default s=>s.requests.map(r=>({...r,assigned:r.id===5?s.staff[0].id:null}))'},routes:[['first'],['second']]}
if(op==='real-roundtrip')config.collections.requests.writable.push('minutes')
const st=sqliteTableProjectionStore(db,config)
let session
try{
 if(op==='snapshot'){console.log(JSON.stringify(await st.read()));}
 else if(op==='real-roundtrip'){
  const prior=await st.read()
  if(prior.state.requests[0].minutes!==12)throw Error('expected integral REAL read as Number')
  const state=structuredClone(prior.state);state.revision++;state.requests[0].minutes=13
  if(!await st.commit(prior,{state,meta:{schema:'integral REAL control'}}))throw Error('expected direct commit')
  console.log(JSON.stringify({before:prior.state.requests[0].minutes,after:(await st.read()).state.requests[0].minutes,sql:db.prepare('SELECT typeof(minutes) AS kind FROM requests WHERE lab=1 AND id=3').get().kind}))
 }
 else{
  session=await asyncDocumentSession(st,op==='init'?{create:true}:{owner})
  const a=args.map(JSON.parse)
  const output=op==='init'?{owner:session.owner}:op==='compare'?await session.compare(plan):op==='lose'?await session.approve(...a):await session[op](...a)
  if(op==='lose')process.exit(92)
  console.log(JSON.stringify(output))
 }
}finally{session?.close();db.close()}
