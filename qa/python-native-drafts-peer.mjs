import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
const sdk=process.env.JANUS_TEST_SDK
const {asyncDocumentSession,sqliteJSONColumnStore}=await import(sdk?pathToFileURL(join(sdk,'janus_compose.mjs')):new URL('../sdk/janus_compose.mjs',import.meta.url))
const [file,mode,owner,id]=process.argv.slice(2),db=new DatabaseSync(file)
db.exec('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL;PRAGMA busy_timeout=5000')
const base=sqliteJSONColumnStore(db,{resource:'west',table:'jobs',keys:{id:'west'},column:'body'})
const storage=mode==='lose'?{read:()=>base.read(),commit:async(p,n)=>{const ok=await base.commit(p,n);if(ok)process.exit(91);return ok}}:base
let c
try{
 c=await asyncDocumentSession(storage,{owner})
 const h=await c.inspect(id)
 assert.equal(h.bundle.spec.engine,'compose.native-python-drafts/1')
 assert.equal(h.bundle.spec.policyIdentity,'dispatch/v1')
 if(mode==='inspect'){
  assert.equal(h.winner,2);assert.deepEqual((await c.frontier(id,{coverage:'max',count:'min'})).frontier,[0,1,2])
  assert.equal((await c.previewChanges(id,2)).changes.length,2)
  let called=false
  await assert.rejects(c.replay(id),/no replayable JavaScript/)
  await assert.rejects(c.extend(id,2,{routes:[['x']],policySources:{x:'export default s=>s.schedule'}}),/no replayable JavaScript/)
  await assert.rejects(c.compareArchived(h.bundle,{expectedPin:h.pin,compatible:()=>{called=true;return true}}),/no replayable JavaScript/)
  assert(!called);console.log(JSON.stringify({pin:h.pin,engine:h.bundle.spec.engine}))
 }else if(mode==='lose'){
  await c.approve(id,2,'node-lost');throw Error('expected committed process exit')
 }else if(mode==='reverse'){
  const a=await c.recover(id,'adopt','py-lost'),u=await c.undo(id,'node-reverse','py-lost')
  assert.equal(u.parent,a.id);assert.deepEqual(await c.recover(id,'undo','node-reverse'),u)
  console.log(JSON.stringify({a,u}))
 }else if(mode==='js'){
  const state=await c.state(),j=await c.compare({schema:'compose.json/1',write:'schedule',metric:'n',order:'max',score:'export default s=>({n:s.schedule.filter(x=>x.assigned).length})',drafts:{js:state.schedule.map(x=>({...x,assigned:x.id==="A"}))}})
  assert.equal(j.winner,1);assert.deepEqual(j.reused,[]);assert((await c.replay(j.id)).matches)
  console.log(JSON.stringify({id:j.id,pass:true}))
 }else throw Error('unknown mode')
}finally{c?.close();db.close()}
