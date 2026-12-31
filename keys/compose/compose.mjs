// Explicit application-owned handle, single controller, no service or implicit dispatch.
import {readFileSync} from 'node:fs'
import {keys} from '../index.mjs'
import {digest,need} from '../../sdk/compose_engine.mjs'
import {plan,evaluate,validate,replay,diff,schema} from './branches.mjs'
export function driver(dir){return keys(dir)}
export async function open(db,{driver,owner,create=false,manifest}){
  const scope=schema(JSON.parse(readFileSync(manifest)))
  need(typeof create==='boolean'&&(create?!owner:!!owner),'pin original owner on reopen')
  const contract='compose.keys/1/'+digest(scope)
  let active
  const app={
    view:()=>({}),
    plan(get,x){
      need(active&&x.pin===active.pin,'missing active proposal')
      const b=active.bundle
      if(x.index===0)validate(get,b)
      else if(active.selected!==undefined){
        need(active.selected===x.index,'different selection')
        validate(get,b,x.index)
      }
      const {quote,changes}=b.variants[x.index]
      return {quote,changes}
    }
  }
  const opts={create,contract,expectedOwner:owner}
  const provider=await driver.bindLevel(db,app,opts)
  let busy=false,closed=false
  async function exclusive(fn){
    need(!busy&&!closed,'session unavailable');busy=true
    try{return await fn()}finally{active=undefined;busy=false}
  }
  async function saved(id){
    const h=await provider.inspect(id)
    const {bundle,pin}=h.inputs[0]
    need(h.owner===provider.owner&&h.id===id&&digest(bundle)===pin&&
      h.inputs.every((x,i)=>x.pin===pin&&x.index===i),'wrong owner or evidence')
    return {bundle,pin,h}
  }
  async function recover(id,action,key){
    const {h}=await saved(id)
    need(['adopt','undo'].includes(action)&&key&&h.requests?.[action]===key&&h[action],'no matching receipt')
    if(action==='undo')need(h.undo.parent===h.adopt.id,'wrong adoption')
    return h[action]
  }
  async function run({mode='lazy',reuse,afterSnapshot,record=true}={}){
    need(['lazy','prefix'].includes(mode),'choose lazy or prefix')
    const spec=plan(manifest)
    need(digest(spec.scope)===digest(scope),'changed application scope')
    const old=reuse?(await saved(reuse)).bundle:null
    const snapshot=db.snapshot()
    let result,reads=0
    try{
      const opts={snapshot,fillCache:false}
      const revision=db.getSync('revision',opts)
      if(afterSnapshot)await afterSnapshot(revision)
      const range=new Map()
      if(mode==='prefix')for(const p of scope.read){
        for await(const [key,value]of db.iterator({...opts,gte:p,lt:p.slice(0,-1)+'0'})){
          range.set(key,value);reads++
        }
      }
      result=await evaluate(spec,revision,k=>{
        if(mode==='prefix')return range.get(k)
        reads++;return db.getSync(k,opts)
      },old)
    }finally{await snapshot.close()}
    const {pin,bundle,inputs,quotes,reused,winner}=result
    const summary={pin,revision:bundle.revision,quotes,winner,reused,reads,touched:bundle.before.length}
    if(!record)return {...summary,bundle}
    active={pin,bundle}
    const r=await provider.review(inputs,spec.metric,spec.order)
    need(digest(r.quotes)===digest(quotes)&&winner===r.winner,'inconsistent review')
    return {...summary,id:r.id}
  }
  return Object.freeze({
    owner:provider.owner,history:provider.history,update:provider.update,recover,
    compare:options=>exclusive(()=>run(options)),
    evidence:async id=>(await saved(id)).bundle,
    diff:async(id,i)=>diff((await saved(id)).bundle,i),
    replay:async id=>replay((await saved(id)).bundle),
    approve:(id,i,key)=>exclusive(async()=>{
      const {pin,bundle}=await saved(id)
      need(Number.isSafeInteger(i)&&bundle.variants[i]?.quote.ok,'ineligible')
      active={pin,bundle,selected:i}
      await provider.approveKeyed(id,i,key)
      return recover(id,'adopt',key)
    }),
    undo:(id,key,parent)=>exclusive(async()=>{
      await provider.undoKeyed(id,key,parent)
      return recover(id,'undo',key)
    }),
    async close(){need(!busy,'session busy');closed=true;await provider.close()}
  })
}
