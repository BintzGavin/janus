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
const routeEngine='a4ec751057571169d3807ca3e33c521d5cc2445090d075900cf73c40192dfb5b'
const prefixEngine='c937806a1f0bcc49ee4b919037bdba6b750aab848848440a41a89da045891e4f'
const extensionEngine='5355a6bea41b6249a1dc0d04aedfd80a2e8e9902c93abc9ed7e632d3bb568589'
const prefixBudget=4*1024*1024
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
  const {schema,write,score,metric,order,policies,maximum={},routes,prefixReuse}=JSON.parse(readFileSync(file))
  need(schema==='compose.json/1' && name(write) && write!=='revision' && Object.hasOwn(state,write),'expected an existing draft field')
  need(name(metric) && ['min','max'].includes(order) && plain(maximum) && Object.values(maximum).every(Number.isSafeInteger),'expected metric, order and integer limits')
  need(prefixReuse===undefined||typeof prefixReuse==='boolean','prefixReuse must be boolean')
  const names=Object.keys(policies)
  need(names.length && names.length<=6 && names.every(k=>name(k)&&k!=='current'),'expected 1–6 named policies')
  return {engine,node:process.version,schema,write,metric,order,maximum,names,base:JSON.parse(canonical(state)),score:read(score),
          programs:Object.fromEntries(names.map(k=>[k,read(policies[k])])),
          ...(routes===undefined?{}:{routes:explicitRoutes(routes,names)}),
          ...(prefixReuse===undefined?{}:{prefixReuse})}
}
// Extend a saved candidate using the exact archived programs and base, not
// mutable policy files on disk. The parent remains an explicit candidate.
export function extendSpec(bundle,id,index,suffixes,state){
  need(Number.isInteger(index)&&index>0&&index<bundle.variants.length,'choose a saved non-current branch')
  const {spec}=bundle
  need(digest(spec.base)===digest(state),'live state changed, compare again')
  const parent=bundle.variants[index], prefix=parent.label.split('+')
  need(prefix.length&&prefix.every(k=>Object.hasOwn(spec.programs,k)),'invalid saved route')
  let names=spec.names,programs=spec.programs
  if(plain(suffixes)){
    const request=suffixes
    need(Object.keys(request).length===2&&plain(request.policies)&&Object.hasOwn(request,'routes'),'expected routes and policies')
    const fresh=Object.keys(request.policies)
    need(fresh.length>=1&&fresh.length<=6&&names.length+fresh.length<=24&&fresh.every(k=>name(k)&&k!=='current'&&!Object.hasOwn(programs,k)&&typeof request.policies[k]==='string'&&request.policies[k].length>0),'expected 1–6 new policy names, at most 24 total')
    names=[...names,...fresh]
    suffixes=request.routes
    explicitRoutes(suffixes,names)
    need(fresh.every(k=>suffixes.some(path=>path.includes(k))),'every new policy must occur in a suffix')
    programs={...programs,...Object.fromEntries(fresh.map(k=>[k,readFileSync(request.policies[k],'utf8')]))}
  }
  need(Array.isArray(suffixes)&&suffixes.length<=63,'expected 1–63 suffix routes')
  const extra=explicitRoutes(suffixes,names)
  const routes=explicitRoutes([prefix,...extra.map(path=>[...prefix,...path])],names)
  return {...spec,engine,names,programs,routes,extension:{review:id,pin:digest(bundle),index}}
}
async function load(text){
  const m=await import('data:text/javascript;base64,'+Buffer.from(text).toString('base64'))
  need(typeof m.default==='function','expected a default function')
  return m.default
}
export async function evaluate(spec,old){
  const legacy=!Object.hasOwn(spec,'prefixReuse')&&(spec.engine===routeEngine||spec.engine===pairwiseEngine&&!Object.hasOwn(spec,'routes'))
  need((spec.engine===engine||spec.engine===prefixEngine||spec.engine===extensionEngine||legacy)&&spec.node===process.version,'use the original engine and Node version')
  need(spec.prefixReuse===undefined||typeof spec.prefixReuse==='boolean','prefixReuse must be boolean')
  const {base,names,write,maximum,programs,metric}=freeze(spec)
  const routes=Object.hasOwn(spec,'routes')?[[],...explicitRoutes(spec.routes,names)]:[[],...names.map(n=>[n]),...names.flatMap(a=>names.filter(b=>b!==a).map(b=>[a,b]))]
  const {programs:omit,names:other,routes:enumeration,prefixReuse:reuseOption,...constant}=spec
  const scope=digest(constant), reused=[], variants=[]
  const cache=old?.scope===scope?old.variants:[]
  // Opt-in for pure state transforms. Reuse only prefixes that actually
  // occur in two or more routes of this same frozen comparison.
  const counts=new Map(), prefixes=new Map()
  const execution={steps:0,skippedPrefixSteps:0,skippedWholeRouteSteps:0,prefixBytes:0}
  if(spec.prefixReuse){
    for(const route of routes)for(let i=1;i<=route.length;i++){
      const key=route.slice(0,i).join('+')
      counts.set(key,(counts.get(key)||0)+1)
    }
  }
  function remember(key,draft,encoded){
    if((counts.get(key)||0)<2||prefixes.has(key))return
    const size=Buffer.byteLength(encoded===undefined?canonical(draft):encoded)
    if(size>prefixBudget-execution.prefixBytes)return
    prefixes.set(key,freeze(draft))
    execution.prefixBytes+=size
  }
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
      reused.push(label);variants.push(prior);execution.skippedWholeRouteSteps+=route.length;remember(label,prior.draft);continue
    }
    let draft=base[write],start=0
    if(spec.prefixReuse){
      for(let i=route.length;i>0;i--){
        const key=route.slice(0,i).join('+')
        if(prefixes.has(key)){
          draft=prefixes.get(key);start=i;execution.skippedPrefixSteps+=i;break
        }
      }
    }
    for(let i=start;i<route.length;i++){
      const run=await load(programs[route[i]])
      const encoded=canonical(run(freeze({...base,[write]:draft}),x=>measure(structuredClone(x))))
      draft=JSON.parse(encoded)
      execution.steps++
      if(spec.prefixReuse)remember(route.slice(0,i+1).join('+'),draft,encoded)
    }
    const metrics=measure(draft)
    const excess=Object.fromEntries(Object.entries(maximum).filter(([k,n])=>metrics[k]>n).map(([k,n])=>[k,metrics[k]-n]))
    const changed=canonical(draft)!==canonical(base[write])
    variants.push({label,metrics,draft,excess,changed,eligible:changed&&!Object.keys(excess).length})
  }
  return {bundle:{spec,scope,variants},reused,execution}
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
