import {asyncDocumentProvider} from './janus.mjs'
import {evaluate,need,digest,canonical,apply,offers,plain} from './compose_engine.mjs'
import {validateNativeDraftBundle,requireSourceReplay} from './compose_native_drafts.mjs'
import {planSource,extendInput,snapshotPlan,snapshotExtension} from './compose_sources.mjs'
import {frontier} from './compose_frontier.mjs'
import {previewOptions,selectedChanges} from './compose_preview.mjs'
import {composeSnapshot,validateReuse,registerComposeQuoteBatch,registerComposeReadBorrow} from './compose_snapshot.mjs'
import {evaluateOffThread,workerDeadline} from './compose_worker.mjs'

// Distinct async API; existing synchronous controllers and file session
// remain unchanged. One outstanding operation per owner handle.
export async function asyncDocumentSession(storage,{owner,create=false,backend='janus'}={}){
  need(typeof create==='boolean'&&(create?!owner:typeof owner==='string'&&owner),'supply the original owner')
  need(backend==='janus','unknown controller')
  let active,busy=false,closed=false
  function prepare(bundle,index){
    validateNativeDraftBundle(bundle)
    const pin=digest(bundle)
    active={bundle,index,pin,quotes:offers(bundle),base:digest(bundle.spec.base)}
    return pin
  }
  const app={
    view:s=>{need(plain(s)&&!Object.hasOwn(s,'_janus'),'expected document state without reserved metadata');return s},
    quote(s,x){need(active?.pin===x.pin&&active.base===digest(s),'state changed, recompare');return active.quotes[x.index]},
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
  const c=await asyncDocumentProvider(storage,app,{create,contract:'compose.json/1',gate:'eligible'})
  if(!create&&owner!==c.owner){c.close();throw Error('different owner')}
  async function exclusive(fn){
    need(!busy&&!closed,'session closed or busy')
    busy=true
    try{return await fn()}finally{busy=false}
  }
  function checkedInspect(r){
    const bundle=r.inputs[0].bundle,pin=prepare(bundle,r.index)
    need(r.inputs.every((x,i)=>x.pin===pin&&x.index===i)&&digest(r.quotes)===digest(active.quotes),'invalid evidence')
    return {...r,pin,bundle}
  }
  async function inspect(id){return checkedInspect(await c.inspect(id))}
  async function review(bundle){
    const pin=prepare(bundle),inputs=bundle.variants.map((_,index)=>({pin,index}))
    inputs[0].bundle=bundle
    return {...await c.review(inputs,bundle.spec.metric,bundle.spec.order),pin}
  }
  async function recover(id,action,key){
    const h=await inspect(id)
    need(['adopt','undo'].includes(action)&&h.owner===c.owner&&h.id===id&&key&&h.requests?.[action]===key&&h[action],'no matching confirmed receipt')
    if(action==='undo')need(h.undo.parent===h.adopt.id,'wrong parent receipt')
    return h[action]
  }
  return Object.freeze({
    owner:c.owner,
    state:()=>exclusive(()=>c.state()),
    history:()=>exclusive(()=>c.history()),
    inspect:id=>exclusive(()=>inspect(id)),
    update:edit=>exclusive(()=>c.update(edit)),
    close(){need(!busy,'session busy');if(!closed){closed=true;c.close()}},
    recover:(id,action,key)=>exclusive(()=>recover(id,action,key)),
    compare:(plan,{reuse=true,reuseReview,worker=false,timeoutMs=30000}={})=>exclusive(async()=>{
      validateReuse(reuse,reuseReview)
      need(typeof worker==='boolean','worker must be boolean');if(worker)workerDeadline(timeoutMs)
      const input=snapshotPlan(plan)
      const snapshot=reuse?await c[composeSnapshot](reuseReview):{state:await c.state(),latest:null}
      const spec=planSource(input,snapshot.state)
      const previous=snapshot.latest?checkedInspect(snapshot.latest).bundle:null
      const {bundle,reused,execution}=await (worker?evaluateOffThread(spec,previous,timeoutMs):evaluate(spec,previous))
      return {...await review(bundle),maximum:spec.maximum,reused,...(spec.prefixReuse!==undefined?{execution}:{})}
    }),
    compareArchived:(evidence,{expectedPin,compatible}={})=>exclusive(async()=>{
      need(typeof expectedPin==='string'&&/^[0-9a-f]{64}$/.test(expectedPin),'supply the trusted archived evidence pin')
      need(typeof compatible==='function','supply an application compatibility check')
      const archive=JSON.parse(canonical(evidence))
      need(digest(archive)===expectedPin,'archived evidence pin mismatch')
      const saved=archive.spec
      requireSourceReplay(saved)
      const base=JSON.parse(canonical(await c.state()))
      need(saved?.schema==='compose.json/1'&&typeof saved.write==='string'&&saved.write!=='revision'&&
           Object.hasOwn(saved.base,saved.write)&&Object.hasOwn(base,saved.write),'incompatible archived write field')
      need(compatible(structuredClone(saved.base),structuredClone(base))===true,'incompatible recipient state')
      need(digest((await evaluate(saved)).bundle)===expectedPin,'archived evidence replay changed')
      const {engine,node,schema,write,metric,order,maximum,names,score,programs,routes,prefixReuse}=saved
      const spec={engine,node,schema,write,metric,order,maximum,names,base,score,programs,
        ...(routes===undefined?{}:{routes}),...(prefixReuse===undefined?{}:{prefixReuse}),portable:{sourcePin:expectedPin}}
      const {bundle,execution}=await evaluate(spec)
      return {...await review(bundle),maximum,sourcePin:expectedPin,reused:[],...(prefixReuse!==undefined?{execution}:{})}
    }),
    extend:(id,index,suffixes)=>exclusive(async()=>{
      const input=snapshotExtension(suffixes)
      const parent=(await inspect(id)).bundle
      requireSourceReplay(parent.spec)
      const spec=extendInput(parent,id,index,input,await c.state())
      const {bundle,reused,execution}=await evaluate(spec)
      need(digest(bundle.variants[1])===digest(parent.variants[index]),'saved candidate replay changed')
      return {...await review(bundle),maximum:spec.maximum,reused,extension:spec.extension,...(spec.prefixReuse!==undefined?{execution}:{})}
    }),
    evidence:id=>exclusive(async()=>(await inspect(id)).bundle),
    previewChanges:(id,index,options)=>exclusive(async()=>{const limits=previewOptions(options);return selectedChanges(await inspect(id),index,limits)}),
    frontier:(id,objectives)=>exclusive(async()=>frontier((await inspect(id)).bundle,id,objectives)),
    replay:id=>exclusive(async()=>{
      const h=await inspect(id)
      requireSourceReplay(h.bundle.spec)
      need(digest((await evaluate(h.bundle.spec)).bundle)===h.pin,'different outcome')
      return {id,pin:h.pin,matches:true}
    }),
    approve:(id,index,key)=>exclusive(async()=>{await inspect(id);return c.approveReceiptKeyed(id,index,key)}),
    undo:(id,key,parent)=>exclusive(async()=>{await inspect(id);return c.undoReceiptKeyed(id,key,parent)})
  })
}
