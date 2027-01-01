// Trusted detached workload cases. Reuse the exact existing evaluator and
// portable evidence format; this module never creates an owner or review.
import {canonical,digest,evaluate,need,offers,plain} from './compose_engine.mjs'
import {planSource,snapshotPlan} from './compose_sources.mjs'
import {raw,num} from './jh1.mjs'
import {evaluateConcurrent,workerDeadline} from './compose_worker.mjs'
const MAX_CASES=16, MAX_STATES=512*1024, MAX_REPORT=4*1024*1024, MAX_REVIEW=240000
const caseName=s=>typeof s==='string'&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(s)
function snapshotCases(input){
  need(Array.isArray(input)&&input.length>=1&&input.length<=MAX_CASES,'expected 1–16 detached scenario cases')
  let bytes=0;const seen=new Set()
  return Array.from(input,c=>{
    need(plain(c)&&Object.keys(c).length===2&&Object.hasOwn(c,'id')&&Object.hasOwn(c,'state')&&caseName(c.id)&&!seen.has(c.id),'expected unique scenario case ID and state')
    seen.add(c.id)
    need(plain(c.state)&&Object.hasOwn(c.state,'revision')&&num(c.state.revision)&&!Object.hasOwn(c.state,'_janus'),'expected detached scenario state with safe revision')
    const state=JSON.parse(canonical(c.state));bytes+=raw(state).length
    need(bytes<=MAX_STATES,'scenario state budget exceeded')
    return {id:c.id,state}
  })
}
function relation(value,baseline,order){return value===baseline?'equal':(order==='min'?value<baseline:value>baseline)?'better':'worse'}
export async function compareScenarios(plan,input,{workers=0,timeoutMs=30000}={}){
  need(Number.isInteger(workers)&&workers>=0&&workers<=4,'expected 0–4 scenario workers');if(workers)workerDeadline(timeoutMs)
  // Freeze score/policy source and caller-owned state before the first await.
  const cases=snapshotCases(input), spec=planSource(snapshotPlan(plan),cases[0].state)
  const {base:omit,...common}=spec
  need(raw(common).length<=MAX_REVIEW,'scenario plan exceeds review limit')
  for(const c of cases)need(Object.hasOwn(c.state,common.write),'scenario missing writable field')
  const planPin=digest(common), evaluated=[]
  let bytes=0
  const results=workers?await evaluateConcurrent(cases.map(({state})=>({...structuredClone(common),base:state})),workers,timeoutMs):null
  for(const [index,{id,state}] of cases.entries()){
    const {bundle}=results?results[index]:await evaluate({...structuredClone(common),base:state})
    const pin=digest(bundle), quotes=offers(bundle)
    // Exact ordinary review input limit; each case is standard portable evidence.
    const inputs=bundle.variants.map((_,index)=>({pin,index}));inputs[0].bundle=bundle
    need(raw(inputs).length<=MAX_REVIEW,'scenario case evidence exceeds review limit')
    bytes+=Buffer.byteLength(canonical(bundle))
    need(bytes<=MAX_REPORT,'scenario evidence budget exceeded')
    evaluated.push({id,revision:state.revision,basePin:digest(state),pin,evidence:bundle,quotes})
  }
  const {metric,order}=common
  const rows=evaluated[0].evidence.variants.map(({label},index)=>{
    const cases=evaluated.map(c=>{
      const current=c.evidence.variants[0], variant=c.evidence.variants[index]
      need(variant?.label===label,'scenario route order changed')
      const value=variant.metrics[metric],baseline=current.metrics[metric]
      return {id:c.id,value,baseline,relation:relation(value,baseline,order),
        feasible:Object.keys(variant.excess).length===0,changed:variant.changed,eligible:variant.eligible,excess:variant.excess}
    })
    const count=f=>cases.filter(f).length
    const better=count(c=>c.relation==='better'),equal=count(c=>c.relation==='equal'),worse=count(c=>c.relation==='worse')
    const feasible=count(c=>c.feasible),changed=count(c=>c.changed),eligible=count(c=>c.eligible)
    const uniformlyFeasible=feasible===cases.length
    return {index,strategy:label,cases,better,equal,worse,feasible,changed,eligible,uniformlyFeasible,
      improvesWithoutRegression:index>0&&uniformlyFeasible&&better>0&&worse===0}
  })
  const report={schema:'compose.scenarios/1',planPin,metric,order,cases:evaluated,rows}
  const result={...report,pin:digest(report)}
  need(Buffer.byteLength(canonical(result))<=MAX_REPORT,'scenario report budget exceeded')
  return result
}
