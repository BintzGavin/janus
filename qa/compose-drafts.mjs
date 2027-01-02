// Synthetic inventory application; the proposed alternatives are data, not policy code.
import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,memorySession,sqliteTableProjectionStore,compareScenarios} from '../sdk/janus_compose.mjs'
import {digest,canonical} from '../sdk/compose_engine.mjs'
const [mode,file,owner,id]=process.argv.slice(2)
const config={resource:'inventory-north',revision:{table:'warehouses',keyColumn:'id',key:'north',column:'rev'},collections:{
  inventory:{table:'stock',scopeColumn:'warehouse',scopeValue:'north',keyColumn:'sku',fields:['sku','qty','price'],writable:['qty'],membership:'owned'}
}}
const row=(sku,qty,price)=>({sku,qty,price})
const plan={schema:'compose.json/1',write:'inventory',metric:'units',order:'max',
  score:'export default s=>({units:s.inventory.reduce((n,r)=>n+r.qty,0),cost:s.inventory.reduce((n,r)=>n+r.qty*r.price,0)})',
  maximum:{cost:40},drafts:{
    careful:[row('B',4,2),row('C',3,3)],
    larger:[row('A',5,2),row('B',8,2),row('C',3,3)],
    tooMuch:[row('A',30,2),row('B',8,2)]
  }}
if(mode==='data-controls'){
  const s=memorySession({revision:0,draft:null})
  const nested=JSON.parse('{"__proto__":{"flag":true},"literal":"\\\"; throw Error(1); //","unicode":"雪🌲","zero":null}')
  const p={schema:'compose.json/1',write:'draft',metric:'ok',order:'max',
    score:'export default s=>({ok:s.draft===null?0:1})',drafts:{object:nested,empty:false}}
  const first=await s.compare(p),b=s.evidence(first.id)
  assert.deepEqual(b.variants[1].draft,nested)
  assert.equal(Object.hasOwn(b.variants[1].draft,'__proto__'),true)
  assert.equal(b.variants[2].draft,false);assert.equal(first.quotes.length,3)
  assert.equal((await s.replay(first.id)).matches,true)
  assert.equal((await s.compare(p,{reuse:false,worker:true})).pin,first.pin)
  const cases=[{id:'empty',state:{revision:0,draft:null}},{id:'present',state:{revision:3,draft:true}}]
  const serial=await compareScenarios(p,cases),parallel=await compareScenarios(p,cases,{workers:2})
  assert.equal(serial.pin,parallel.pin);assert.equal(serial.rows.length,3);assert.equal(serial.cases[0].pin,first.pin)
  for(const x of [{...p,policies:{}},{...p,routes:[['object']]},{...p,prefixReuse:false},{...p,drafts:{}},{...p,drafts:{current:1}},{...p,drafts:{x:Infinity}},{...p,drafts:{x:()=>1}}]){
    const before=s.history().length
    await assert.rejects(s.compare(x));assert.equal(s.history().length,before)
  }
  const prior=s.state();assert.deepEqual(prior,{revision:0,draft:null})
  // Direct data generates ordinary archived source and old-compatible exact evidence.
  const {drafts,...common}=p
  const equivalent={...common,policies:Object.fromEntries(Object.entries(drafts).map(([k,v])=>[k,'export default ()=>JSON.parse('+JSON.stringify(canonical(v))+')'])),routes:Object.keys(drafts).map(k=>[k])}
  assert.equal((await s.compare(equivalent,{reuse:false})).pin,first.pin)
  s.close()
  console.log(JSON.stringify({dataControls:true}))
}else{
  const db=new DatabaseSync(file);db.exec('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL')
  const st=sqliteTableProjectionStore(db,config),c=await asyncDocumentSession(st,mode==='init'?{create:true}:{owner})
  try{
    if(mode==='init'||mode==='review'){
      const frozen=structuredClone(plan)
      const pending=c.compare(frozen)
      frozen.drafts.careful[0].qty=999
      const review=await pending,h=await c.inspect(review.id)
      assert.equal(review.winner,2)
      assert.deepEqual(review.quotes.map(q=>[q.strategy,q.units,q.cost,q.eligible]),[['current',4,8,false],['careful',7,17,true],['larger',16,35,true],['tooMuch',38,76,false]])
      assert.deepEqual(h.bundle.variants[1].draft,plan.drafts.careful)
      assert.equal(h.pin,digest(h.bundle))
      assert.equal((await c.replay(review.id)).matches,true)
      assert.equal((await c.state()).inventory[0].qty,1)
      console.log(JSON.stringify({owner:c.owner,id:review.id,pin:h.pin,quotes:review.quotes,
        dataPlanBytes:Buffer.byteLength(JSON.stringify(plan)),equivalentSourcePlanBytes:Buffer.byteLength(JSON.stringify({...plan,drafts:undefined,policies:h.bundle.spec.programs,routes:h.bundle.spec.routes}))}))
    }else if(mode==='recover'){
      const a=await c.recover(id,'adopt','crash-key')
      assert.deepEqual(a.state.inventory,plan.drafts.careful)
      const u=await c.undo(id,'reverse-key','crash-key')
      assert.equal(u.parent,a.id)
      console.log(JSON.stringify({adopt:a,undo:u}))
    }else if(mode==='stale'){
      await assert.rejects(c.approve(id,1,'stale-key'),/changed/)
      console.log(JSON.stringify({stale:true}))
    }else throw Error('unknown mode')
  }finally{c.close();db.close()}
}
