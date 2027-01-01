// A separate clinic appointment allocator; exact application projection and transaction owned here.
import {DatabaseSync} from 'node:sqlite'
import {Writable} from 'node:stream'
import {asyncDocumentSession,executableDocumentStore,serveExecutableStorage,sqliteTableProjectionStore} from '../../../sdk/janus_compose.mjs'
import {fileURLToPath} from 'node:url'
const [file,mode='normal',owner='',...args]=process.argv.slice(2)
const db=new DatabaseSync(file)
db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL')
const resource='clinic-north'
const config={resource,revision:{table:'clinics',keyColumn:'id',key:'north',column:'revision'},collections:{
 visits:{table:'visits',scopeColumn:'clinic',scopeValue:'north',keyColumn:'id',fields:['id','minutes','priority','slot','label'],writable:['slot']},
 slots:{table:'slots',scopeColumn:'clinic',scopeValue:'north',keyColumn:'id',fields:['id','minutes'],writable:[]}}}
const plan={schema:'compose.json/1',write:'visits',metric:'priority',order:'max',score:'export default s=>({priority:s.visits.reduce((n,v)=>n+(v.slot?v.priority:0),0)})',
 policies:{urgent:'export default s=>s.visits.map(v=>({...v,slot:v.id==="A"&&v.minutes<=s.slots[0].minutes?s.slots[0].id:null}))',short:'export default s=>s.visits.map(v=>({...v,slot:v.id==="B"&&v.minutes<=s.slots[0].minutes?s.slots[0].id:null}))'},routes:[['urgent'],['short']]}
if(['init','compare','recover','undo','approve'].includes(mode)){
  const storage=executableDocumentStore(process.execPath,[fileURLToPath(import.meta.url),file,'normal'])
  const s=await asyncDocumentSession(storage,mode==='init'?{create:true}:{owner})
  try{
    const result=mode==='init'?{owner:s.owner}:mode==='compare'?await s.compare(plan):await s[mode](...args.map(JSON.parse))
    console.log(JSON.stringify(result))
  }finally{s.close();db.close()}
}else{
 const store=sqliteTableProjectionStore(db,config);let committed=false
 if(mode==='before')db.exec("CREATE TEMP TRIGGER fault BEFORE UPDATE OF slot ON visits BEGIN INSERT INTO audit VALUES('fault'); SELECT RAISE(ABORT,'injected precommit failure'); END")
 const stdout=mode==='partial'?new Writable({write(chunk,_,done){
  if(!committed)return process.stdout.write(chunk,done)
  process.stdout.write(chunk.subarray(0,10),err=>done(err??Error('partial ACK')))
 }}):process.stdout
 try{
  await serveExecutableStorage({
   async read(){const pair=await store.read();if(pair.meta===undefined){const {meta,...unenrolled}=pair;return unenrolled}return pair},
   async commit(p,n){
    const result=await store.commit(p,n);committed=result
    if(result&&mode==='after')process.exit(91)
    if(result&&mode==='pause-after')await new Promise(resolve=>setTimeout(resolve,10000))
    return result
   },stdout})
 }finally{db.close()}
}
