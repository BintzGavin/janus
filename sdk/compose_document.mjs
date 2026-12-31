// One native document and one ordinary RC14 review. Input zero keeps the replay material.
import {bindJson,version,protocol} from './janus.mjs'
import {apply,digest,need,offers} from './compose_engine.mjs'
export async function bind(file,create){
  need(version==='0.2.0-rc.14'&&protocol==='janus.local/1','expected RC14')
  let active
  function prepare(bundle,index){
    const pin=digest(bundle)
    active={bundle,index,pin,quotes:offers(bundle),base:digest(bundle.spec.base)}
    return pin
  }
  const app={
    view:s=>s,
    quote(s,x){
      need(active?.pin===x.pin && active.base===digest(s),'state changed, recompare')
      return active.quotes[x.index]
    },
    apply(s,x){need(active.pin===x.pin,'review mismatch');apply(s,active.bundle,x.index)},
    undo(s){apply(s,active.bundle,active.index,true)}
  }
  const api=await bindJson(file,app,{create,contract:'compose.json/1',gate:'eligible'})
  function inspect(id){
    const r=api.inspect(id)
    const bundle=r.inputs[0].bundle
    const pin=prepare(bundle,r.index)
    need(r.inputs.every((x,i)=>x.pin===pin&&x.index===i)&&digest(r.quotes)===digest(active.quotes),'invalid evidence')
    return {...r,pin,bundle}
  }
  return {owner:api.owner,state:api.state,history:api.history,close:api.close,inspect,
    review(bundle){
      const pin=prepare(bundle)
      const inputs=bundle.variants.map((_,index)=>({pin,index}))
      inputs[0].bundle=bundle
      return {...api.review(inputs,bundle.spec.metric,bundle.spec.order),pin}
    },
    approve(id,i,key){inspect(id);api.approveKeyed(id,i,key)},
    reverse(id,key,parent){inspect(id);api.undoKeyed(id,key,parent)}
  }
}
