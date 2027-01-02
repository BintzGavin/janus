import assert from 'node:assert/strict'
const {memorySession,documentSession,asyncDocumentSession}=await import('../sdk/janus_compose.mjs')
const {memoryProvider,documentProvider,asyncDocumentProvider}=await import('../sdk/janus.mjs')
const initial={revision:0,rows:[{id:'A',value:0},{id:'B',value:1}]}
const plan={schema:'compose.json/1',write:'rows',metric:'score',order:'max',
  score:'export default s=>({score:s.rows.reduce((n,r)=>n+r.value,0)})',
  policies:{one:'export default s=>s.rows.map(r=>({...r,value:r.value+1}))',two:'export default s=>s.rows.map(r=>({...r,value:r.value+2}))'},
  routes:[['one'],['two']]}
for(const mode of ['memory','document','async']){
  let pair={state:structuredClone(initial)},poison=false,commits=0
  const local={read(){const x=structuredClone(pair);if(poison)x.meta.reviews[0]=new Proxy(x.meta.reviews[0],{});return x},
    commit(p,n){assert.deepEqual(p,pair);commits++;pair=structuredClone(n);return true}}
  let gate=null
  const storage={async read(){if(gate){const wait=gate;gate=null;await wait}return local.read()},async commit(p,n){return local.commit(p,n)}}
  const s=mode==='memory'?memorySession(initial):mode==='document'?documentSession(local,{create:true}):await asyncDocumentSession(storage,{create:true})
  const r=await s.compare(plan),exact=structuredClone(await s.evidence(r.id)),history=structuredClone(await s.history())
  const state=await s.state();state.rows[0].value=999;assert.deepEqual(await s.state(),initial)
  const evidence=await s.evidence(r.id);evidence.spec.base.rows[0].value=999;evidence.variants[1].draft[0].value=999;evidence.variants[1].metrics.score=999
  assert.deepEqual(await s.evidence(r.id),exact)
  const cards=await s.history();cards[0].id='tampered';cards[0].winner=0;assert.deepEqual(await s.history(),history)
  r.quotes[1].score=999;assert.equal((await s.evidence(history[0].id)).variants[1].metrics.score,3)
  if(mode!=='memory'){
    poison=true;const c=commits
    await assert.rejects(async()=>s.evidence(history[0].id),e=>e.name==='DataCloneError')
    await assert.rejects(async()=>s.compare(plan),e=>e.name==='DataCloneError')
    assert.equal(commits,c);poison=false
    assert.deepEqual(await s.evidence(history[0].id),exact)
  }
  let repeated
  if(mode==='async'){
    let release;gate=new Promise(r=>release=r);const callerPlan=structuredClone(plan)
    const pending=s.compare(callerPlan);callerPlan.policies.one='export default s=>[]';release();repeated=await pending
  }else repeated=await s.compare(plan)
  assert.equal(repeated.pin,r.pin)
  const a=await s.approve(repeated.id,1,'choice');assert.deepEqual(a.state,{revision:1,rows:[{id:'A',value:1},{id:'B',value:2}]})
  const receipt=structuredClone(a);a.state.rows[0].value=42;assert.deepEqual(await s.recover(repeated.id,'adopt','choice'),receipt)
  const u=await s.undo(repeated.id,'reverse','choice');assert.equal(u.parent,receipt.id);assert.deepEqual(u.state,{...initial,revision:2})
  s.close()
}
// Unknown generic app Proxy and ordinary app-owned storage remain outside the
// exact internal WeakSet. All app callback input/state clones and order stay.
for(const mode of ['memory','document','async']){
  const trace=[],refs=[]
  const app=new Proxy({
    view(s){trace.push('view');refs.push(s);return s},
    quote(s,x){trace.push('quote:'+x.value);refs.push(s,x);const v=x.value;s.value=99;x.value=99;return {ok:true,score:v}},
    apply(s,x){trace.push('apply');refs.push(x);s.value=x.value;s.revision++},
    undo(s){trace.push('undo');s.value=0;s.revision++}
  },{get(target,key,receiver){if(typeof key==='symbol')throw Error('unexpected application probe');return Reflect.get(target,key,receiver)}})
  let pair={state:{revision:0,value:0}}
  const local={read:()=>structuredClone(pair),commit(p,n){assert.deepEqual(p,pair);pair=structuredClone(n);return true}}
  const s=mode==='memory'?memoryProvider(pair.state,app):mode==='document'?documentProvider(local,app,{create:true,contract:'ordinary/v1'}):
    await asyncDocumentProvider({async read(){return local.read()},async commit(p,n){return local.commit(p,n)}},app,{create:true,contract:'ordinary/v1'})
  const r=await s.review([{value:3},{value:7}],'score','max')
  assert.equal(r.winner,1);assert.deepEqual(trace.filter(x=>x.startsWith('quote')),['quote:3','quote:7'])
  for(const x of refs)if(Object.hasOwn(x,'value'))x.value=-900
  assert.deepEqual(await s.state(),{revision:0,value:0})
  const h=await s.inspect(r.id);assert.deepEqual(h.inputs,[{value:3},{value:7}]);h.inputs[0].value=999
  assert.deepEqual((await s.inspect(r.id)).inputs,[{value:3},{value:7}])
  const approved=await s.approveKeyed(r.id,0,'original');assert.equal(approved.index,0)
  const receipt=await s.recover(r.id,'adopt','original');assert.equal(receipt.state.value,3)
  await s.undoKeyed(r.id,'reverse','original');assert.deepEqual(await s.state(),{revision:2,value:0});await s.close()
}
console.log('actual detached state/evidence/history/receipt, external Proxy row refusal, generic callback order and isolation PASS')
