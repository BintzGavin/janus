// Compare optimized route execution with the ordinary route engine and real app fixtures.
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {performance} from 'node:perf_hooks'
import assert from 'node:assert/strict'
import {source,evaluate,digest} from '../sdk/compose_engine.mjs'
const old=process.argv[2]?await import(pathToFileURL(resolve(process.argv[2],'sdk/compose_engine.mjs'))):{source,evaluate}
const templates=JSON.parse(readFileSync(new URL('../sdk/compose_examples.json',import.meta.url),'utf8')).json
const work=mkdtempSync(join(tmpdir(),'janus-prefix-'))
const names=['sun','price','smooth']
function paths(n,prefix=[]){
 if(!n)return [prefix]
 return names.flatMap(k=>paths(n-1,[...prefix,k]))
}
const workloads=[
 [['sun'],['sun','price'],['sun','price','smooth'],['sun','price','sun'],['price','sun'],['sun','smooth']],
 paths(4,['sun','price','smooth']).slice(0,64),
 paths(3,['smooth','smooth','price']).slice(0,25),
]
function plan(routes,flag){
 const p=JSON.parse(templates['plan.json'])
 p.routes=routes
 if(flag!==undefined)p.prefixReuse=flag
 writeFileSync(join(work,'plan.json'),JSON.stringify(p))
}
function frozen(engine,base,routes,flag){
 plan(routes,flag)
 return engine.source(join(work,'plan.json'),base)
}
function median(a){return [...a].sort((x,y)=>x-y)[Math.floor(a.length/2)]}
try{
 for(const [name,text]of Object.entries(templates))writeFileSync(join(work,name),text)
 const base=JSON.parse(templates['state.json'])
 const measurements=[]
 for(const [i,routes]of workloads.entries()){
  // Freeze prior engine's original results; candidate must not change a quote,
  // proposed draft, branch order, duplicate outcome, or constraint.
  const legacy=frozen(old,base,routes,undefined)
  const prior=await old.evaluate(legacy)
  const standard=frozen({source},base,routes,false)
  const optimized=frozen({source},base,routes,true)
  const a=await evaluate(standard),b=await evaluate(optimized)
  assert.deepEqual(a.bundle.variants,prior.bundle.variants)
  assert.deepEqual(b.bundle.variants,prior.bundle.variants)
  assert.equal(digest((await evaluate(legacy)).bundle),digest(prior.bundle))
  assert.equal(digest((await evaluate(optimized)).bundle),digest(b.bundle))
  assert(b.execution.steps<a.execution.steps)
  assert.equal(b.execution.steps+b.execution.skippedPrefixSteps,a.execution.steps)
  const sample=[[],[]]
  for(let k=0;k<5;k++)for(const j of k%2?[1,0]:[0,1]){
   const t=performance.now();const r=await evaluate(j?optimized:standard)
   sample[j].push(performance.now()-t)
   assert.deepEqual(r.bundle.variants,prior.bundle.variants)
  }
  measurements.push({routes:routes.length,steps:a.execution.steps,optimizedSteps:b.execution.steps,skipped:b.execution.skippedPrefixSteps,ms:sample.map(median)})
 }
 // Changed base gives different results and cannot reuse the prior review.
 const altered=structuredClone(base);altered.revision=1;altered.hours[7].rate+=121
 const routes=workloads[0]
 const orig=await evaluate(frozen({source},base,routes,true))
 const next=await evaluate(frozen({source},altered,routes,true),orig.bundle)
 assert.equal(next.reused.length,0)
 assert.deepEqual(next.bundle.variants,(await old.evaluate(frozen(old,altered,routes,undefined))).bundle.variants)
 // No-prefix plan still takes usual steps.
 const disjoint=[['sun'],['price'],['smooth']]
 const one=await evaluate(frozen({source},base,disjoint,true))
 assert.equal(one.execution.steps,3);assert.equal(one.execution.skippedPrefixSteps,0)
 for(const bad of [null,1,'true',[]]){
  plan(routes,bad)
  assert.throws(()=>source(join(work,'plan.json'),base))
 }
 // Large intermediate drafts exhaust the encoded-prefix budget. A skipped
 // insertion is an ordinary evaluation, never a lost or altered route.
 const large={revision:0,draft:{value:0,pad:'x'.repeat(1500000)}}
 writeFileSync(join(work,'large-score.mjs'),'export default s=>({value:s.draft.value})')
 writeFileSync(join(work,'add.mjs'),'export default s=>({...s.draft,value:s.draft.value+1})')
 writeFileSync(join(work,'double.mjs'),'export default s=>({...s.draft,value:s.draft.value*2})')
 const largePlan={schema:'compose.json/1',write:'draft',score:'large-score.mjs',metric:'value',order:'max',policies:{add:'add.mjs',double:'double.mjs'},routes:[['add','double','add'],['add','double','double'],['double','add','add'],['double','add','double'],['add','add','double'],['add','add','add']]}
 writeFileSync(join(work,'plan.json'),JSON.stringify({...largePlan,prefixReuse:false}))
 const normal=await evaluate(source(join(work,'plan.json'),large))
 writeFileSync(join(work,'plan.json'),JSON.stringify({...largePlan,prefixReuse:true}))
 const limited=await evaluate(source(join(work,'plan.json'),large))
 assert.deepEqual(limited.bundle.variants,normal.bundle.variants)
 assert(limited.execution.prefixBytes<=4*1024*1024)
 assert(limited.execution.prefixBytes>0&&limited.execution.steps>0)
 console.log(JSON.stringify({measurements,negative:4,disjoint:true,revisionControl:true,prefixBudgetControl:limited.execution},null,2))
}finally{rmSync(work,{recursive:true,force:true})}
