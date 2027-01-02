import assert from 'node:assert/strict'
import {readFileSync as read} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {asyncDocumentSession,asyncGroupedDocumentStore,executableDocumentStore,groupedDocumentStore,documentSession} from '../../sdk/janus_compose.mjs'
import {fileStore} from '../../sdk/janus_document.mjs'
const [file,mode,owner,id,python]=process.argv.slice(2)
const alternatives=JSON.parse(read(new URL('alternatives.json',import.meta.url)))
const score='export default s=>({served:s.dispatch.routes.reduce((n,r)=>n+(r.truck===null?0:r.load),0),mismatch:Object.entries(s.dispatch.reservations).reduce((n,[k,v])=>n+Math.abs(v-s.dispatch.routes.filter(r=>r.truck===k).reduce((x,r)=>x+r.load,0)),0),overload:Object.entries(s.dispatch.reservations).reduce((n,[k,v])=>n+Math.max(0,v-s.fleet[k]),0)})'
const plan={schema:'compose.json/1',write:'dispatch',metric:'served',order:'max',score,maximum:{mismatch:0,overload:0},drafts:alternatives}
const opts={group:'dispatch',fields:['routes','reservations']}
const raw=executableDocumentStore(python,[fileURLToPath(new URL('producer.py',import.meta.url)),file,mode==='lost'?'lost':'normal'])
const storage=asyncGroupedDocumentStore(raw,opts)
if(mode==='cas'){
 const old=await storage.read(), original=await raw.read()
 const changed={...original.state,audit:{sequence:99,notes:['external writer']}}
 assert.equal(await raw.commit(original,{state:changed,meta:original.meta}),true)
 assert.equal(await storage.commit(old,{state:{...old.state,revision:old.state.revision+1},meta:old.meta}),false)
 assert.deepEqual((await raw.read()).state,changed)
 console.log(JSON.stringify({casConflict:true}));process.exit(0)
}
if(mode==='controls'){
  const b=await storage.read()
  for(const o of [{...opts,group:'fleet'},{...opts,fields:['routes','fleet']}])await assert.rejects(asyncGroupedDocumentStore(raw,o).read(),/mapping|collides/)
  await assert.rejects(asyncDocumentSession(raw,{owner}),/contract/)
  await assert.rejects(asyncGroupedDocumentStore(raw,opts).commit(b,{state:b.state,meta:b.meta}),/prior/)
  await assert.rejects(storage.commit(b,{state:{...b.state,dispatch:{routes:[]}},meta:b.meta}),/exactly/)
  const reordered=asyncGroupedDocumentStore(raw,{...opts,fields:[...opts.fields].reverse()});assert.deepEqual((await reordered.read()).state,b.state)
  console.log(JSON.stringify({controls:true}));process.exit(0)
}
if(mode==='sync'){
 const c=documentSession(groupedDocumentStore(fileStore(file),opts),{owner})
 try{assert.equal(c.state().revision,13);assert.equal(c.state().dispatch.routes[1].truck,null);console.log(JSON.stringify({sync:true}))}finally{c.close()}process.exit(0)
}
const c=await asyncDocumentSession(storage,mode==='init'?{create:true}:{owner})
try{
 if(mode==='init'||mode==='review'){
  const h=await c.compare(plan);assert.deepEqual(h.quotes.map(q=>[q.served,q.mismatch,q.overload,q.eligible]),[[60,0,0,false],[110,0,0,true],[150,0,0,true],[110,0,10,false]]);assert.equal(h.winner,2);console.log(JSON.stringify({owner:c.owner,id:h.id,pin:h.pin,quotes:h.quotes}))
 }else if(mode==='stale'){
  await assert.rejects(c.approve(id,1,'stale'),/changed|recompare/);console.log(JSON.stringify({stale:true}))
 }else if(mode==='lost'){
  await assert.rejects(c.approve(id,1,'lost'),/uncertain/);await assert.rejects(c.update(()=>{}),/uncertain/);console.log(JSON.stringify({lost:true}))
 }else if(mode==='recover'){
  const a=await c.recover(id,'adopt','lost');assert.deepEqual(a.state.dispatch,alternatives.steady);console.log(JSON.stringify(a))
 }else throw Error('unknown mode')
}finally{c.close()}
