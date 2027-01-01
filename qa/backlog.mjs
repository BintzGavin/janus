import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,executableDocumentStore,serveExecutableStorage,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
import {fileURLToPath} from 'node:url'
const [file,mode='normal',owner='',...args]=process.argv.slice(2)
const db=new DatabaseSync(file);db.exec('PRAGMA busy_timeout=1000;PRAGMA synchronous=FULL')
const config={resource:'maintenance-floor-a',revision:{table:'floors',keyColumn:'id',key:'A',column:'revision'},collections:{
 backlog:{table:'backlog',scopeColumn:'floor',scopeValue:'A',keyColumn:'id',fields:['id','hours','urgency','technician','description'],writable:['technician']},
 shift:{table:'shift',scopeColumn:'floor',scopeValue:'A',keyColumn:'id',fields:['id','hours'],writable:[]}}}
const plan={schema:'compose.json/1',write:'backlog',metric:'covered',order:'max',score:'export default s=>({covered:s.backlog.reduce((n,x)=>n+(x.technician?x.urgency:0),0)})',
 policies:{critical:'export default s=>s.backlog.map(x=>({...x,technician:x.id===101&&x.hours<=s.shift[0].hours?s.shift[0].id:null}))',
 quick:'export default s=>s.backlog.map(x=>({...x,technician:x.id===102&&x.hours<=s.shift[0].hours?s.shift[0].id:null}))'},routes:[['critical'],['quick']]}
if(['init','compare','recover','undo','approve'].includes(mode)){
 const s=await asyncDocumentSession(executableDocumentStore(process.execPath,[fileURLToPath(import.meta.url),file,'normal']),mode==='init'?{create:true}:{owner})
 try{console.log(JSON.stringify(mode==='init'?{owner:s.owner}:mode==='compare'?await s.compare(plan):await s[mode](...args.map(JSON.parse))))}finally{s.close();db.close()}
}else{
 const store=sqliteTableProjectionStore(db,config)
 try{await serveExecutableStorage({async read(){const pair=await store.read();if(pair.meta===undefined){const{meta,...unenrolled}=pair;return unenrolled}return pair},async commit(p,n){
 if(mode==='before')db.exec("CREATE TEMP TRIGGER fault BEFORE UPDATE OF technician ON backlog BEGIN INSERT INTO audit VALUES('fault');SELECT RAISE(ABORT,'fault');END")
 try{const ok=await store.commit(p,n);if(ok&&mode==='after')process.exit(91);return ok}finally{if(mode==='before')db.exec('DROP TRIGGER fault')}
 }})}finally{db.close()}
}
