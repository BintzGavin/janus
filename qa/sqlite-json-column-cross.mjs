import {DatabaseSync} from 'node:sqlite';
import {asyncDocumentSession,sqliteJSONColumnStore} from '../sdk/janus_compose.mjs';
import {cases} from './sqlite-json-column-fixtures.mjs';
const [name,file,op,owner,...args]=process.argv.slice(2);
if(op==='fixture'){console.log(JSON.stringify(cases));process.exit(0)}
const x=cases.find(x=>x.name===name),db=new DatabaseSync(file);db.exec('PRAGMA busy_timeout=5000;PRAGMA synchronous=FULL');
const config={resource:x.name+'-west',table:x.table,column:x.column,keys:x.keys};
const store=sqliteJSONColumnStore(db,config);let s;
try{
 if(op==='snapshot'){console.log(JSON.stringify(await store.read()));}
 else{
  s=await asyncDocumentSession(store,op==='init'?{create:true}:{owner});
  const plan={schema:'compose.json/1',write:'work',metric:'value',order:'max',score:x.score,drafts:{chosen:x.chosen,invalid:x.invalid}};
  const decoded=args.map(JSON.parse);
  const out=op==='init'?{owner:s.owner}:op==='compare'?await s.compare(plan):await s[op==='lose'?'approve':op](...decoded);
  if(op==='lose')process.exit(92);
  console.log(JSON.stringify(out));
 }
}finally{s?.close();db.close()}
