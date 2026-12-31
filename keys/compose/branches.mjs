// Only synchronous, deterministic, self-contained, reviewed ES modules.
import {readFileSync} from 'node:fs'
import {resolve,dirname} from 'node:path'
import {canonical,digest,need,plain,offers} from '../../sdk/compose_engine.mjs'
import {raw,hash} from '../../sdk/jh1.mjs'
const version=digest(readFileSync(new URL(import.meta.url),'utf8'))
const norm=x=>JSON.parse(raw(x))
export const put=(key,value)=>({type:'put',key,value})
export const del=key=>({type:'del',key})
export function schema(config){
  const {read,write}=config
  need([read,write].every(set=>Array.isArray(set)&&set.length&&set.every(k=>/^[A-Za-z0-9_-]+\/$/.test(k))),'use named top-level prefixes ending in /')
  need(new Set(read).size===read.length&&write.every(k=>read.includes(k)),'write scope must be readable')
  return {read:read.slice().sort(),write:write.slice().sort()}
}
export function plan(file){
  const src=path=>readFileSync(resolve(dirname(file),path),'utf8')
  const cfg=JSON.parse(readFileSync(file))
  const {metric,order,policies,maximum={}}=cfg,names=Object.keys(policies)
  need(cfg.schema==='compose.keys/1'&&names.length&&names.length<=6&&names.every(n=>/^[a-z][a-z0-9_]*$/.test(n)&&n!=='current'),'use 1–6 named policies')
  need(typeof metric==='string'&&['min','max'].includes(order)&&plain(maximum)&&Object.values(maximum).every(Number.isSafeInteger),'invalid scoring rule')
  return {version,node:process.version,scope:schema(cfg),metric,order,maximum,names,
    programs:Object.fromEntries(names.map(n=>[n,src(policies[n])])),score:src(cfg.score)}
}
async function load(text){
  const fn=(await import('data:text/javascript;base64,'+Buffer.from(text).toString('base64'))).default
  need(typeof fn==='function','default export must be a function')
  return fn
}
const allowed=(k,set)=>typeof k==='string'&&k.isWellFormed()&&set.some(p=>k.startsWith(p))
function metric(q){const {effect,...fields}=q;return fields}
export async function evaluate(spec,revision,read,prior){
  need(spec.node===process.version&&spec.version===version,'replay needs original Node and engine')
  const {names,programs,scope,maximum}=spec
  const routes=[[],...names.map(n=>[n]),...names.flatMap(a=>names.filter(b=>a!==b).map(b=>[a,b]))]
  const {programs:omit,names:unused,...common}=spec
  const base=new Map(), variants=[],reused=[],score=await load(spec.score)
  const signature=digest({common,revision})
  function value(key){
    need(allowed(key,scope.read),'outside read scope')
    if(!base.has(key)){
      const data=read(key)
      need(data!==null,'use non-null business values')
      base.set(key,data===undefined?null:norm(data))
    }
    return base.get(key)
  }
  for(const path of routes){
    const label=path.join('+')||'current'
    const old=prior?.signature===signature&&prior.variants.find(v=>v.label===label)
    if(old&&path.every(n=>programs[n]===prior.spec.programs[n])){
      const before=new Map(prior.before)
      if(old.keys.every(k=>canonical(value(k))===canonical(before.get(k)))){
        variants.push(old);reused.push(label);continue
      }
    }
    const staged=new Map(),keys=new Set()
    const get=k=>{
      const original=value(k)
      keys.add(k)
      const v=staged.has(k)?staged.get(k):original
      return v===null?undefined:structuredClone(v)
    }
    function change(k,v){
      need(allowed(k,scope.write),'outside write scope')
      get(k)
      staged.set(k,v)
    }
    const tx=Object.freeze({get,put(k,v){need(v!=null,'use del for removal');change(k,norm(v))},del(k){change(k,null)}})
    for(const n of path)need((await load(programs[n]))(tx)===undefined,'policy must be synchronous and return nothing')
    const scores=score(get)
    need(plain(scores)&&Object.values(scores).every(Number.isSafeInteger)&&
      [spec.metric,...Object.keys(maximum)].every(k=>Object.hasOwn(scores,k))&&!Object.hasOwn(scores,'ok'),'invalid metrics')
    const excess=Object.fromEntries(Object.entries(maximum).filter(([k,v])=>scores[k]>v).map(([k,v])=>[k,scores[k]-v]))
    const changes=[]
    for(const k of [...staged.keys()].sort()){
      const next=staged.get(k)
      if(canonical(next)!==canonical(base.get(k)))changes.push(next===null?del(k):put(k,next))
    }
    need(changes.length<=1024,'too many changed keys')
    const [q]=offers({variants:[{label,metrics:scores,draft:changes,changed:!!changes.length,excess,eligible:!!changes.length&&!Object.keys(excess).length}]})
    variants.push({label,quote:{...metric(q),ok:q.eligible},keys:[...keys].sort(),changes})
  }
  const before=[...base.keys()].sort().map(k=>[k,base.get(k)])
  const bundle={spec,revision,signature,before,variants}
  const pin=digest(bundle)
  const inputs=variants.map((_,index)=>({pin,index}))
  inputs[0].bundle=bundle
  need(raw(inputs).length<=240000,'too much evidence for RC14')
  const quotes=variants.map(v=>({...v.quote,effect:hash(v.changes)}))
  const winner=quotes.map((_,i)=>i).filter(i=>quotes[i].ok).sort((a,b)=>
    (quotes[a][spec.metric]-quotes[b][spec.metric])*(spec.order==='min'?1:-1))[0]??null
  return {pin,inputs,bundle,reused,quotes,winner}
}
export async function replay(b){
  const source=new Map(b.before)
  const {pin}=await evaluate(b.spec,b.revision,k=>{
    need(source.has(k),'uncaptured dependency')
    return source.get(k)??undefined
  })
  need(pin===digest(b),'different replay')
  return pin
}
export function validate(get,b,idx){
  need(get('revision')===b.revision,'stale snapshot, compare again')
  const deps=idx===undefined?b.before:new Map(b.before)
  const pairs=idx===undefined?deps:b.variants[idx].keys.map(k=>[k,deps.get(k)])
  for(const [k,v]of pairs)need(canonical(get(k)??null)===canonical(v),'input changed, compare again')
}
export function diff(bundle,index){
  const map=new Map(bundle.before)
  return bundle.variants[index].changes.map(op=>[op.key,map.get(op.key),op.value??null])
}
