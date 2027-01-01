// Trusted, deterministic, self-contained policy modules. No sandbox.
import {readFileSync} from 'node:fs'
import {dirname,resolve} from 'node:path'
import {createHash} from 'node:crypto'
export function need(ok,msg){if(!ok)throw Error(msg)}
export const plain=x=>x!==null && typeof x==='object' && Object.getPrototypeOf(x)===Object.prototype
const name=k=>/^[a-zA-Z][a-zA-Z0-9_]*$/.test(k)
export function canonical(x){
  if(x===null || typeof x==='boolean' || Number.isSafeInteger(x))return JSON.stringify(x)
  if(typeof x==='string' && x.isWellFormed())return JSON.stringify(x)
  if(Array.isArray(x))return '['+Array.from(x,canonical).join(',')+']'
  need(plain(x),'use simple JSON values and safe integers')
  return '{'+Object.keys(x).sort().map(k=>{
    need(/^[\x20-\x7e]+$/.test(k),'use printable ASCII keys')
    return JSON.stringify(k)+':'+canonical(x[k])
  }).join(',')+'}'
}
export const digest=x=>createHash('sha256').update(canonical(x)).digest('hex')
const engine=digest(readFileSync(new URL(import.meta.url),'utf8'))
// Exact RC14 pairwise engine identity. Its frozen spec and evaluation order
// remain readable and replayable without changing earlier receipt hashes.
const pairwiseEngine='b7ff4b2d4b6b7dc04b09eb5d64f16e009272775048adfbfa9253a387dc00ba80'
function explicitRoutes(routes,names){
  need(Array.isArray(routes)&&routes.length>=1&&routes.length<=64,'expected 1–64 explicit routes')
  const known=new Set(names), seen=new Set()
  for(const path of routes){
    need(Array.isArray(path)&&path.length>=1&&path.length<=12&&path.every(k=>known.has(k)),'expected route of 1–12 known policy names')
    const label=path.join('+')
    need(!seen.has(label),'duplicate route')
    seen.add(label)
  }
  return routes
}
const freeze=x=>{
  if(x && typeof x==='object'){Object.values(x).forEach(freeze);Object.freeze(x)}
  return x
}
export function source(file,state){
  const read=p=>readFileSync(resolve(dirname(file),p),'utf8')
  const {schema,write,score,metric,order,policies,maximum={},routes}=JSON.parse(readFileSync(file))
  need(schema==='compose.json/1' && name(write) && write!=='revision' && Object.hasOwn(state,write),'expected an existing draft field')
  need(name(metric) && ['min','max'].includes(order) && plain(maximum) && Object.values(maximum).every(Number.isSafeInteger),'expected metric, order and integer limits')
  const names=Object.keys(policies)
  need(names.length && names.length<=6 && names.every(k=>name(k)&&k!=='current'),'expected 1–6 named policies')
  return {engine,node:process.version,schema,write,metric,order,maximum,names,base:JSON.parse(canonical(state)),score:read(score),
          programs:Object.fromEntries(names.map(k=>[k,read(policies[k])])),
          ...(routes===undefined?{}:{routes:explicitRoutes(routes,names)})}
}
async function load(text){
  const m=await import('data:text/javascript;base64,'+Buffer.from(text).toString('base64'))
  need(typeof m.default==='function','expected a default function')
  return m.default
}
export async function evaluate(spec,old){
  need((spec.engine===engine||spec.engine===pairwiseEngine&&!Object.hasOwn(spec,'routes')) && spec.node===process.version,'use the original engine and Node version')
  const {base,names,write,maximum,programs,metric}=freeze(spec)
  const routes=Object.hasOwn(spec,'routes')?[[],...explicitRoutes(spec.routes,names)]:[[],...names.map(n=>[n]),...names.flatMap(a=>names.filter(b=>b!==a).map(b=>[a,b]))]
  const {programs:omit,names:other,routes:enumeration,...constant}=spec
  const scope=digest(constant), reused=[], variants=[]
  const cache=old?.scope===scope?old.variants:[]
  const score=await load(spec.score)
  const measure=draft=>{
    const metrics=score(freeze({...base,[write]:draft}))
    need(plain(metrics)&&Object.values(metrics).every(Number.isSafeInteger)&&
         [metric,...Object.keys(maximum)].every(k=>Object.hasOwn(metrics,k)),'missing or non-integer metric')
    return metrics
  }
  for(const route of routes){
    const label=route.join('+')||'current'
    const prior=cache.find(v=>v.label===label)
    if(prior && route.every(k=>old.spec.programs[k]===programs[k])){
      reused.push(label);variants.push(prior);continue
    }
    let draft=base[write]
    for(const k of route){
      const run=await load(programs[k])
      draft=JSON.parse(canonical(run(freeze({...base,[write]:draft}),x=>measure(structuredClone(x)))))
    }
    const metrics=measure(draft)
    const excess=Object.fromEntries(Object.entries(maximum).filter(([k,n])=>metrics[k]>n).map(([k,n])=>[k,metrics[k]-n]))
    const changed=canonical(draft)!==canonical(base[write])
    variants.push({label,metrics,draft,excess,changed,eligible:changed&&!Object.keys(excess).length})
  }
  return {bundle:{spec,scope,variants},reused}
}
export function offers(b){
  return b.variants.map(({label,metrics,draft,eligible,excess,changed})=>{
    need(!['strategy','eligible','excess','changed','effect'].some(k=>Object.hasOwn(metrics,k)),'reserved metric')
    return {...metrics,strategy:label,eligible,excess,changed,effect:digest(draft)}
  })
}
export function project(b,i){
  need(Number.isInteger(i)&&b.variants[i]?.eligible,'ineligible selection')
  const {base,write}=b.spec
  return {...base,[write]:b.variants[i].draft,revision:base.revision+1}
}
export function apply(state,b,i,undo=false){
  const {base,write}=b.spec,selected=project(b,i)
  need(digest(state)===digest(undo?selected:base),'state changed, recompare')
  state[write]=structuredClone((undo?base:selected)[write])
  state.revision++
}
