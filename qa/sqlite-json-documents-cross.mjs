import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
const sdk=process.env.JANUS_TEST_SDK
const {asyncDocumentSession,sqliteJSONDocumentProjectionStore}=await import(sdk?pathToFileURL(join(sdk,'janus_compose.mjs')):new URL('../sdk/janus_compose.mjs',import.meta.url))
const [file,op,owner,...args]=process.argv.slice(2)
const m=(table,column)=>({table,keys:{site:'west'},column})
const config={resource:'dispatch',group:'change',revision:m('revisions','rev'),documents:{routes:m('policies','routes'),limits:m('policies','limits')}}
const safe={routes:{used:4},limits:{max:4}}
const plan={schema:'compose.json/1',write:'change',metric:'load',order:'min',score:'export default s=>({load:s.change.routes.used,invalid:Number(s.change.routes.used!==s.change.limits.max||s.change.routes.used<0)})',maximum:{invalid:0},drafts:{safe,bad:{routes:{used:-1},limits:{max:4}}}}
const db=new DatabaseSync(file);db.exec('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL;PRAGMA busy_timeout=5000')
const storage=sqliteJSONDocumentProjectionStore(db,config);let c
try{
 if(op==='snapshot')console.log(JSON.stringify(await storage.read()))
 else{
  const st=op==='lose'?{read:()=>storage.read(),commit:async(p,n)=>{const ok=await storage.commit(p,n);if(ok)process.exit(92);return ok}}:storage
  c=await asyncDocumentSession(st,op==='init'?{create:true}:{owner})
  const out=op==='init'?{owner:c.owner}:op==='compare'?await c.compare(plan):await c[op==='lose'?'approve':op](...args.map(JSON.parse))
  if(op==='lose')throw Error('expected committed process exit')
  console.log(JSON.stringify(out))
 }
}finally{c?.close();db.close()}
