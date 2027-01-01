import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,executableDocumentStore,serveExecutableStorage,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
import {fileURLToPath} from 'node:url'
const [file,mode='normal',owner='',...args]=process.argv.slice(2)
const db=new DatabaseSync(file);db.exec('PRAGMA busy_timeout=1000;PRAGMA synchronous=FULL')
const config={resource:'library-east',revision:{table:'branches',keyColumn:'id',key:'east',column:'revision'},collections:{
 requests:{table:'requests',scopeColumn:'branch',scopeValue:'east',keyColumn:'id',fields:['id','copies','priority','allocated','label'],writable:['allocated']},
 shelf:{table:'shelf',scopeColumn:'branch',scopeValue:'east',keyColumn:'id',fields:['id','capacity'],writable:[]}}}
const plan={schema:'compose.json/1',write:'requests',metric:'priority',order:'max',score:'export default s=>({priority:s.requests.reduce((n,x)=>n+(x.allocated?x.priority:0),0)})',
 policies:{urgent:'export default s=>s.requests.map(x=>({...x,allocated:x.id===1&&x.copies<=s.shelf[0].capacity?s.shelf[0].id:null}))',small:'export default s=>s.requests.map(x=>({...x,allocated:x.id===2&&x.copies<=s.shelf[0].capacity?s.shelf[0].id:null}))'},routes:[['urgent'],['small']]}
if(['init','compare','recover','undo','approve'].includes(mode)){
 const s=await asyncDocumentSession(executableDocumentStore(process.execPath,[fileURLToPath(import.meta.url),file,'normal']),mode==='init'?{create:true}:{owner})
 try{console.log(JSON.stringify(mode==='init'?{owner:s.owner}:mode==='compare'?await s.compare(plan):await s[mode](...args.map(JSON.parse))))}finally{s.close();db.close()}
}else{
 const store=sqliteTableProjectionStore(db,config)
 try{await serveExecutableStorage({
  async read(){const pair=await store.read();if(pair.meta===undefined){const{meta,...unenrolled}=pair;return unenrolled}return pair},
  async commit(p,n){
   if(mode==='before')db.exec("CREATE TEMP TRIGGER fault BEFORE UPDATE OF allocated ON requests BEGIN INSERT INTO audit VALUES('fault');SELECT RAISE(ABORT,'fault');END")
   try{const ok=await store.commit(p,n);if(ok&&mode==='after')process.exit(91);return ok}
   finally{if(mode==='before')db.exec('DROP TRIGGER fault')}
  }})}finally{db.close()}
}
