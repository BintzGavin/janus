// Logical grouped draft over a trusted existing document CAS. The stored
// application's flat shape and the adapter's original opaque prior stay intact.
import {check,record,raw,hash} from './jh1.mjs'
const alias=s=>typeof s==='string'&&/^[A-Za-z][A-Za-z0-9_]*$/.test(s)&&s!=='revision'
const field=s=>typeof s==='string'&&/^[\x20-\x7e]+$/.test(s)&&s!=='revision'&&s!=='_janus'
function mapping(storage,{group,fields}={}){
  check(storage&&typeof storage.read==='function'&&typeof storage.commit==='function','expected document storage')
  check(alias(group)&&Array.isArray(fields)&&fields.length>=2&&fields.length<=64&&
    fields.every(f=>field(f)&&f!==group)&&new Set(fields).size===fields.length,'invalid document group')
  const names=[...fields].sort(),keys=new Set(names)
  const prefix='grouped.document/1:'+hash({group,fields:names})+':'
  const previous=new WeakMap()
  function projectOriginal(p){
    check(record(p)&&record(p.state)&&!Object.hasOwn(p.state,group)&&names.every(k=>Object.hasOwn(p.state,k)),'document group missing or collides')
    raw(p.state)
    const state=Object.fromEntries([...Object.entries(p.state).filter(([k])=>!keys.has(k)),[group,Object.fromEntries(names.map(k=>[k,p.state[k]]))]])
    const result={state:structuredClone(state)}
    raw(result.state)
    if(p.meta!==undefined){
      const meta=structuredClone(p.meta),contract=meta?.spec?.contract
      check(record(meta)&&record(meta.spec)&&typeof contract==='string'&&contract.startsWith(prefix)&&contract.length>prefix.length,'different document group mapping')
      meta.spec.contract=contract.slice(prefix.length);result.meta=meta
    }
    return result
  }
  function project(p){
    const result=projectOriginal(p);previous.set(result,p);return result
  }
  function flatten(prior,next){
    const original=previous.get(prior)
    check(original&&raw(prior.state)===raw(projectOriginal(original).state),'invalid grouped document prior')
    check(record(next?.state)&&record(next.state[group])&&Object.keys(next.state[group]).length===names.length&&
      names.every(k=>Object.hasOwn(next.state[group],k)&&!Object.hasOwn(next.state,k)),'group must contain exactly its mapped fields')
    const state=Object.fromEntries([...Object.entries(next.state).filter(([k])=>k!==group),...names.map(k=>[k,next.state[group][k]])])
    raw(state)
    const meta=structuredClone(next.meta),contract=meta?.spec?.contract
    check(record(meta)&&record(meta.spec)&&typeof contract==='string'&&contract.length>0&&!contract.startsWith('grouped.document/1:'),'invalid grouped document contract')
    // Persist an adapter-bound contract. An unwrapped provider cannot attach
    // to the same owner with an ordinary Compose contract.
    meta.spec.contract=prefix+contract
    return [original,{state,meta}]
  }
  return {project,flatten}
}
export function groupedDocumentStore(storage,options){
  const m=mapping(storage,options)
  return Object.freeze({read(){return m.project(storage.read())},commit(prior,next){return storage.commit(...m.flatten(prior,next))}})
}
export function asyncGroupedDocumentStore(storage,options){
  const m=mapping(storage,options)
  return Object.freeze({async read(){return m.project(await storage.read())},async commit(prior,next){return await storage.commit(...m.flatten(prior,next))}})
}
