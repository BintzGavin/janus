// Input layer only: keep compose_engine.mjs byte-identical, so existing file
// reviews retain their original engine identity and exact evidence pins.
import {readFileSync} from 'node:fs'
import {source,extendSpec,plain,canonical,digest,need} from './compose_engine.mjs'
const engine=digest(readFileSync(new URL('./compose_engine.mjs',import.meta.url),'utf8'))
const name=k=>/^[a-zA-Z][a-zA-Z0-9_]*$/.test(k)
const code=s=>typeof s==='string'&&s.length>0&&s.isWellFormed()
const fields=['schema','write','score','metric','order','policies','drafts','maximum','routes','prefixReuse']

// Take direct-input snapshots before an asynchronous storage read can yield.
// Keep filename inputs untouched and retain policy declaration order.
function snapshotDrafts(drafts){
  need(plain(drafts),'expected named JSON draft alternatives')
  const names=Object.keys(drafts)
  need(names.length>=1&&names.length<=6&&names.every(k=>name(k)&&k!=='current'),'expected 1–6 named draft alternatives')
  return Object.fromEntries(names.map(k=>[k,JSON.parse(canonical(drafts[k]))]))
}
function draftMode(plan){
  if(!Object.hasOwn(plan,'drafts'))return false
  need(!['policies','routes','prefixReuse'].some(k=>Object.hasOwn(plan,k)),'drafts cannot be combined with policies, routes or prefixReuse')
  return true
}
export function snapshotPlan(plan){
  if(typeof plan==='string')return plan
  need(plain(plan)&&Object.keys(plan).every(k=>fields.includes(k)),'expected a plan file or in-memory Compose plan')
  const isDraft=draftMode(plan)
  return {...plan,...(isDraft?{drafts:snapshotDrafts(plan.drafts)}:{policies:plain(plan.policies)?{...plan.policies}:plan.policies}),
    ...(plain(plan.maximum)?{maximum:{...plan.maximum}}:{}),
    ...(plan.routes===undefined?{}:{routes:structuredClone(plan.routes)})}
}
export function snapshotExtension(suffixes){
  if(!plain(suffixes)||!Object.hasOwn(suffixes,'policySources'))return suffixes
  return {...suffixes,policySources:plain(suffixes.policySources)?{...suffixes.policySources}:suffixes.policySources,
    ...(suffixes.routes===undefined?{}:{routes:structuredClone(suffixes.routes)})}
}

// A string is the existing filename API. An object is explicit in-memory
// source: score and policies are complete trusted module text, never paths.
export function planSource(plan,state){
  if(typeof plan==='string')return source(plan,state)
  need(plain(plan)&&Object.keys(plan).every(k=>fields.includes(k)),
       'expected a plan file or in-memory Compose plan')
  const {schema,write,score,metric,order,policies,maximum={},routes,prefixReuse}=plan
  need(schema==='compose.json/1'&&typeof write==='string'&&name(write)&&write!=='revision'&&Object.hasOwn(state,write),'expected an existing draft field')
  need(typeof metric==='string'&&name(metric)&&['min','max'].includes(order)&&plain(maximum)&&Object.values(maximum).every(Number.isSafeInteger),'expected metric, order and integer limits')
  need(prefixReuse===undefined||typeof prefixReuse==='boolean','prefixReuse must be boolean')
  const isDraft=draftMode(plan)
  if(isDraft){
    need(code(score),'expected trusted in-memory score source text')
    const drafts=snapshotDrafts(plan.drafts),names=Object.keys(drafts)
    // Generate a fixed inert function from JSON text, never interpolate data
    // as JavaScript syntax. JSON.parse also preserves own __proto__ keys.
    const programs=Object.fromEntries(names.map(k=>[k,'export default ()=>JSON.parse('+JSON.stringify(canonical(drafts[k]))+')']))
    return {engine,node:process.version,schema,write,metric,order,maximum:{...maximum},names,base:JSON.parse(canonical(state)),score,programs,routes:names.map(k=>[k])}
  }
  need(plain(policies)&&code(score),'expected trusted in-memory score and policy source text')
  const names=Object.keys(policies)
  need(names.length&&names.length<=6&&names.every(k=>name(k)&&k!=='current'&&code(policies[k])),'expected 1–6 named policy sources')
  // The evaluator validates explicit routes. Copy each caller-owned aggregate
  // so its recursive freeze never freezes the plan supplied by the application.
  return {engine,node:process.version,schema,write,metric,order,maximum:{...maximum},names,base:JSON.parse(canonical(state)),
          score,programs:Object.fromEntries(names.map(k=>[k,policies[k]])),
          ...(routes===undefined?{}:{routes:structuredClone(routes)}),
          ...(prefixReuse===undefined?{}:{prefixReuse})}
}

// Keep the existing suffix-array and {routes,policies:filePaths} API. A
// distinct policySources field opts into source text instead of filenames.
export function extendInput(bundle,id,index,suffixes,state){
  if(!plain(suffixes)||!Object.hasOwn(suffixes,'policySources'))return extendSpec(bundle,id,index,suffixes,state)
  const {routes,policySources}=suffixes,{spec}=bundle
  need(Object.keys(suffixes).length===2&&Object.hasOwn(suffixes,'routes')&&plain(policySources),'expected routes and policySources')
  const fresh=Object.keys(policySources)
  need(fresh.length>=1&&fresh.length<=6&&spec.names.length+fresh.length<=24&&fresh.every(k=>name(k)&&k!=='current'&&!Object.hasOwn(spec.programs,k)&&code(policySources[k])),'expected 1–6 new policy sources, at most 24 total')
  // Reuse the original extension validator on the enlarged policy set. It
  // still validates the selected archived branch, exact live base, suffix
  // routes and combined route bounds. The synthetic parent is never saved:
  // provenance below is pinned to the actual, unmodified archived parent.
  const merged={...bundle,spec:{...spec,names:[...spec.names,...fresh],programs:{...spec.programs,...Object.fromEntries(fresh.map(k=>[k,policySources[k]]))}}}
  const copied=structuredClone(routes),extended=extendSpec(merged,id,index,copied,state)
  need(fresh.every(k=>copied.some(path=>path.includes(k))),'every new policy must occur in a suffix')
  return {...extended,extension:{...extended.extension,pin:digest(bundle)}}
}
