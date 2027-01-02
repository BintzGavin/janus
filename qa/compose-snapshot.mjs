import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
// The optional module URL permits the same controls against an installed package.
const src=process.argv[2]??new URL('../sdk/janus_compose.mjs',import.meta.url).href
const {memorySession,documentSession,asyncDocumentSession}=await import(src.startsWith('file:')||src.startsWith('@')?src:pathToFileURL(resolve(src)))
const initial={revision:0,items:[{id:'a',value:8,active:false},{id:'b',value:4,active:false}]}
const plan={schema:'compose.json/1',write:'items',metric:'value',order:'max',
 score:'export default s=>({value:s.items.reduce((n,x)=>n+(x.active?x.value:0),0)})',
 policies:{a:'export default s=>s.items.map(x=>({...x,active:x.id==="a"}))',b:'export default s=>s.items.map(x=>({...x,active:x.id==="b"}))'},routes:[['a'],['b']]}
const memory=memorySession(initial);const m1=await memory.compare(plan),m2=await memory.compare(plan)
assert.equal(m1.pin,m2.pin);assert.deepEqual(m2.reused,['current','a','b']);assert.equal(memory.history().length,2)
memory.close()
for(const asynchronous of [false,true]){
 let pair={state:structuredClone(initial)},reads=0,commits=0,race=false
 const store={read(){reads++;const result=structuredClone(pair);if(race){race=false;pair.state.items[0].value++}return result},
  commit(prior,next){commits++;if(JSON.stringify(pair)!==JSON.stringify(prior))return false;pair=structuredClone(next);return true}}
 const open=options=>asynchronous?asyncDocumentSession(store,options):documentSession(store,options)
 let s=await open({create:true});const owner=s.owner
 async function comparison(opts){const before=reads,c=commits;const r=await s.compare(plan,opts);assert.equal(reads-before,2,'compare must read snapshot and fresh write pair only');assert.equal(commits-c,1);return r}
 const r1=await comparison()
 assert.equal(r1.pin,m1.pin);assert.deepEqual(r1.reused,[])
 const r2=await comparison();assert.equal(r2.pin,m1.pin);assert.deepEqual(r2.reused,['current','a','b'])
 const r3=await comparison({reuse:false});assert.equal(r3.pin,m1.pin);assert.deepEqual(r3.reused,[])
 const h=await s.history();assert.equal(h.length,3)
 const alternate={...plan,routes:[['b']]}
 const alt=await s.compare(alternate);assert.deepEqual(alt.reused,['current','b'])
 const revisit=await comparison({reuseReview:r1.id,worker:true})
 assert.equal(revisit.pin,r1.pin);assert.notEqual(revisit.id,r1.id);assert.deepEqual(revisit.reused,['current','a','b'])
 const unchanged=structuredClone(pair),writes=commits
 for(const options of [{reuseReview:'0'.repeat(64)},{reuseReview:r1.id,reuse:false},{reuseReview:null}]){
  await assert.rejects(s.compare(plan,options),/unknown or damaged|expected reuseReview/)
  assert.deepEqual(pair,unchanged);assert.equal(commits,writes)
 }
 await assert.rejects(async()=>s.approve(r1.id,r1.winner,'stale'),/changed|recompare/)
 assert.deepEqual(pair,unchanged);assert.equal(commits,writes)
 // A selected old review is not trusted after its evidence is corrupted.
 pair.meta.reviews[0].plan.inputs[0].bundle.spec.base.items[0].value=0
 const corrupted=structuredClone(pair)
 await assert.rejects(s.compare(plan,{reuseReview:r1.id}),/unknown or damaged|invalid evidence/)
 assert.deepEqual(pair,corrupted);assert.equal(commits,writes)
 pair=unchanged
 // Detached returned evidence cannot poison the saved latest review.
 const e=await s.evidence(r3.id);e.spec.base.items[0].value=0
 const r4=await comparison();assert.equal(r4.pin,m1.pin);assert.deepEqual(r4.reused,['current','a','b'])
 // An independent edit after the snapshot read must stop the fresh write.
 const previous=structuredClone(pair.meta),before=commits
 race=true;await assert.rejects(s.compare(plan),/state changed|document changed/)
 assert.equal(commits,before);assert.deepEqual(pair.meta,previous);assert.equal(pair.state.items[0].value,9)
 const r5=await comparison();assert.notEqual(r5.pin,m1.pin);assert.deepEqual(r5.reused,[])
 // A damaged saved latest review cannot be silently trusted for reuse.
 const valid=structuredClone(pair);pair.meta.reviews.at(-1).plan.inputs[0].bundle.spec.base.items[0].value=1
 const b=commits,rd=reads
 await assert.rejects(s.compare(plan),/unknown or damaged decision|invalid evidence/)
 assert.equal(commits,b);assert.equal(reads-rd,1)
 pair=valid
 const receipt=await s.approve(r5.id,r5.winner,'adopt');assert.equal(receipt.state.revision,1);s.close()
 s=await open({owner});assert.deepEqual(await s.recover(r5.id,'adopt','adopt'),receipt)
 const undo=await s.undo(r5.id,'undo','adopt');assert.equal(undo.parent,receipt.id);assert.equal(undo.state.revision,2)
 assert.deepEqual(await s.recover(r5.id,'undo','undo'),undo);assert.equal(undo.state.items[0].value,9)
 s.close()
}
console.log('Compose one-read input: memory/sync/async exact pins, reuse on/off, two reads per compare, isolated evidence, post-snapshot race, corruption refusal, reopen and keyed recovery PASS')
