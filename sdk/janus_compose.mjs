import {source,evaluate,need,digest,extendSpec} from './compose_engine.mjs'
import {frontier} from './compose_frontier.mjs'
export async function session(file,{owner,create=false,backend='janus'}={}){
  need(create?!owner:!!owner,'supply the original owner')
  need(backend==='janus','unknown controller')
  const provider=await import('./compose_document.mjs')
  const c=await provider.bind(file,create)
  if(!create&&owner!==c.owner){c.close();throw Error('different owner')}
  function recover(id,action,key){
    const h=c.inspect(id)
    need(['adopt','undo'].includes(action)&&h.owner===c.owner&&h.id===id&&key&&h.requests?.[action]===key&&h[action],'no matching confirmed receipt')
    if(action==='undo')need(h.undo.parent===h.adopt.id,'wrong parent receipt')
    return h[action]
  }
  return Object.freeze({
    owner:c.owner,state:c.state,history:c.history,close:c.close,recover,
    async compare(plan,{reuse=true}={}){
      const spec=source(plan,c.state())
      const last=reuse&&c.history().at(-1)
      const {bundle,reused,execution}=await evaluate(spec,last?c.inspect(last.id).bundle:null)
      return {...c.review(bundle),maximum:spec.maximum,reused,...(spec.prefixReuse!==undefined?{execution}:{})}
    },
    async extend(id,index,suffixes){
      const parent=c.inspect(id).bundle
      const spec=extendSpec(parent,id,index,suffixes,c.state())
      const {bundle,reused,execution}=await evaluate(spec)
      need(digest(bundle.variants[1])===digest(parent.variants[index]),'saved candidate replay changed')
      return {...c.review(bundle),maximum:spec.maximum,reused,extension:spec.extension,...(spec.prefixReuse!==undefined?{execution}:{})}
    },
    evidence(id){return c.inspect(id).bundle},
    frontier(id,objectives){return frontier(c.inspect(id).bundle,id,objectives)},
    async replay(id){
      const h=c.inspect(id)
      need(digest((await evaluate(h.bundle.spec)).bundle)===h.pin,'different outcome')
      return {id,pin:h.pin,matches:true}
    },
    approve(id,index,key){c.approve(id,index,key);return recover(id,'adopt',key)},
    undo(id,key,parent){c.reverse(id,key,parent);return recover(id,'undo',key)}
  })
}
