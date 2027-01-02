// One native document and one ordinary review. Input zero keeps the replay material.
import {bindJson,memoryProvider,documentProvider,version,protocol} from './janus.mjs'
import {apply,digest,need,offers,plain} from './compose_engine.mjs'
import {validateNativeDraftBundle} from './compose_native_drafts.mjs'
import {composeSnapshot,registerComposeQuoteBatch,registerComposeReadBorrow} from './compose_snapshot.mjs'
function bindProvider(open){
  need(version==='0.2.0-rc.16'&&protocol==='janus.local/1','expected RC16')
  let active
  function prepare(bundle,index){
    validateNativeDraftBundle(bundle)
    const pin=digest(bundle)
    active={bundle,index,pin,quotes:offers(bundle),base:digest(bundle.spec.base)}
    return pin
  }
  const app={
    view:s=>{need(plain(s)&&!Object.hasOwn(s,'_janus'),'expected document state without reserved metadata');return s},
    quote(s,x){
      need(active?.pin===x.pin && active.base===digest(s),'state changed, recompare')
      return active.quotes[x.index]
    },
    apply(s,x){need(active.pin===x.pin,'review mismatch');apply(s,active.bundle,x.index)},
    undo(s){apply(s,active.bundle,active.index,true)}
  }
  registerComposeReadBorrow(app)
  registerComposeQuoteBatch(app,(s,xs)=>{
    let checked=false
    return xs.map(x=>{
      need(active?.pin===x.pin,'state changed, recompare')
      if(!checked){need(active.base===digest(s),'state changed, recompare');checked=true}
      return active.quotes[x.index]
    })
  })
  function wrap(api){
    function checkedInspect(r){
      const bundle=r.inputs[0].bundle
      const pin=prepare(bundle,r.index)
      need(r.inputs.every((x,i)=>x.pin===pin&&x.index===i)&&digest(r.quotes)===digest(active.quotes),'invalid evidence')
      return {...r,pin,bundle}
    }
    function inspect(id){return checkedInspect(api.inspect(id))}
    return {owner:api.owner,state:api.state,history:api.history,close:api.close,update:api.update,inspect,
      comparisonInput(reuseReview){
        const {state,latest}=api[composeSnapshot](reuseReview)
        return {state,bundle:latest?checkedInspect(latest).bundle:null}
      },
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
  const result=open(app)
  return typeof result?.then==='function'?result.then(wrap):wrap(result)
}
const options=create=>({create,contract:'compose.json/1',gate:'eligible'})
export function bind(file,create){
  return bindProvider(app=>bindJson(file,app,options(create)))
}
export function bindMemory(initial){
  need(!Object.hasOwn(initial,'_janus'),'reserved _janus field')
  return bindProvider(app=>memoryProvider(initial,app,{gate:'eligible'}))
}
export function bindDocument(storage,create){
  return bindProvider(app=>documentProvider(storage,app,options(create)))
}
