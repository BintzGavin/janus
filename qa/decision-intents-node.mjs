import {DatabaseSync} from 'node:sqlite';
import {DecisionJournal} from '../sdk/janus_intents.mjs';
const [path,mode,arg,...rest]=process.argv.slice(2);
let db;
try {
 db=new DatabaseSync(path);db.exec('PRAGMA synchronous=FULL;PRAGMA busy_timeout=10000');
 const trigger=(temporary)=>db.exec(`CREATE ${temporary?'TEMP ':''}TRIGGER bad_claim AFTER UPDATE OF phase ON main.janus_client_intents WHEN NEW.phase='uncertain' BEGIN UPDATE janus_client_intents SET request_key='different-application-key' WHERE id=NEW.id; END`);
 if(mode==='temp-before')trigger(true);
 const j=new DecisionJournal(db,{create:mode==='create'});
 if(mode==='temp-after')trigger(true);
 if(mode==='main-after')trigger(false);
 if(mode==='crash'){const prepare=db.prepare.bind(db);db.prepare=sql=>{if(sql.startsWith("UPDATE main.janus_client_intents SET phase='confirmed'"))process.exit(91);return prepare(sql)};}
 const v=mode==='record'?j.recordAdoption(JSON.parse(arg),rest[0],Number(rest[1])):
 mode==='recordUndo'?j.recordUndo(arg):mode==='reconcile'?await j.reconcile(arg):mode==='get'?j.get(arg):
 mode==='create'||mode==='list'?j.list():await j.dispatch(arg);
 console.log(JSON.stringify(v));
} catch(e) {console.error(e.message);process.exitCode=2} finally {db?.close()}
