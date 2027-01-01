import {DatabaseSync} from 'node:sqlite'
import {readFileSync} from 'node:fs'
import {asyncDocumentSession,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
const [file,op,owner,...args]=process.argv.slice(2)
const read=name=>JSON.parse(readFileSync(new URL('./view-projection-fixtures/view-'+name+'.json',import.meta.url),'utf8'))
const db=new DatabaseSync(file);db.exec('PRAGMA busy_timeout=1000;PRAGMA synchronous=FULL')
const st=sqliteTableProjectionStore(db,read('config'));let s
try{
 if(op==='snapshot')console.log(JSON.stringify(await st.read()))
 else{
  s=await asyncDocumentSession(st,op==='init'?{create:true}:{owner})
  const val=op==='init'?{owner:s.owner}:op==='compare'?await s.compare(read('plan')):await s[op==='lose'?'approve':op](...args.map(JSON.parse))
  if(op==='lose')process.exit(92)
  console.log(JSON.stringify(val))
 }
}finally{s?.close();db.close()}
