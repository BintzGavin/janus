import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
const [file,op,owner,...args]=process.argv.slice(2)
const db=new DatabaseSync(file)
db.exec('PRAGMA busy_timeout=5000;PRAGMA synchronous=FULL;PRAGMA foreign_keys=ON')
const config={resource:'dispatch-west',revision:{table:'depots',keyColumn:'id',key:'west',column:'rev'},collections:{
 jobs:{table:'jobs',scopeColumn:'depot',scopeValue:'west',keyColumn:'id',fields:['id','minutes','label','assigned'],writable:['assigned'],membership:'owned'},
 staff:{table:'staff',scopeColumn:'depot',scopeValue:'west',keyColumn:'id',fields:['id','capacity'],writable:[]}}}
const plan={schema:'compose.json/1',write:'jobs',metric:'scheduled',order:'max',
 score:'export default s=>({scheduled:s.jobs.reduce((n,r)=>n+(r.assigned?r.minutes:0),0)})',
 policies:{
  consolidate:'export default s=>[...s.jobs.filter(r=>r.id!==1).map(r=>({...r,assigned:s.staff[0].id})),{id:3,minutes:5,label:"new – café",assigned:null}]',
  reserve:'export default s=>[...s.jobs.filter(r=>r.id!==1).map(r=>({...r,assigned:s.staff[0].id})),{id:3,minutes:5,label:"new – café",assigned:s.staff[0].id}]'
 },routes:[['consolidate'],['reserve']]}
const sizes={...plan,policies:{
 clear:'export default s=>[]',
 add:'export default s=>[...s.jobs,{id:3,minutes:5,label:"new",assigned:null}]'
},routes:[['clear'],['add']]}
let session
try{
 const st=sqliteTableProjectionStore(db,config)
 if(op==='snapshot')console.log(JSON.stringify(await st.read()))
 else if(op==='invalid'){
  const prior=await st.read(),state=structuredClone(prior.state);state.revision++
  const kind=JSON.parse(args[0])
  const mutate={
   duplicate:()=>state.jobs.push({...state.jobs[0]}),
   readonly:()=>state.jobs[0].label='bad',
   scope:()=>state.jobs[0].depot='east',
   constraint:()=>state.jobs.push({id:3,minutes:-1,label:'bad',assigned:null}),
   order:()=>state.jobs.reverse(),
   cascade:()=>state.jobs.shift(),
  }
  mutate[kind]()
  let refusal
  try{await st.commit(prior,{state,meta:prior.meta})}
  catch(e){refusal=String(e)}
  if(!refusal||JSON.stringify(prior)!==JSON.stringify(await st.read()))throw Error('expected unchanged refusal')
  console.log(JSON.stringify({refusal}))
 }
 else{
  session=await asyncDocumentSession(st,op==='init'?{create:true}:{owner})
  const a=args.map(JSON.parse)
  const output=op==='init'?{owner:session.owner}:op==='compare'?await session.compare(plan):op==='compare-size'?await session.compare(sizes):op==='lose'?await session.approve(...a):await session[op](...a)
  if(op==='lose')process.exit(92)
  console.log(JSON.stringify(output))
 }
}finally{session?.close();db.close()}
