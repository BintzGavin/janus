// Explicit application-owned immutable archive for retired Compose reviews.
// The active journal keeps original prior IDs, including across protected gaps.
import {check,record,raw,hash,num} from './jh1.mjs'
import {digest,offers,plain} from './compose_engine.mjs'
import {validateNativeDraftBundle} from './compose_native_drafts.mjs'
const SCHEMA='janus.compose-review-archive/1'
const SPEC={store:'json',clock:'revision',gate:'eligible',contract:'compose.json/1'}
const pin=x=>typeof x==='string'&&x.length===64&&/^[0-9a-f]+$/.test(x)
const exact=(x,keys)=>record(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k))
const same=(a,b)=>digest(a)===digest(b)
const requestKey=x=>typeof x==='string'&&x.length>=1&&x.length<=128&&!/[^\x00-\x7f]/.test(x)
function headValue(x){
  check(x===null||exact(x,['schema','pin','count','last'])&&x.schema===SCHEMA&&pin(x.pin)&&num(x.count)&&x.count>0&&pin(x.last),'invalid review archive head')
  return x
}
function metadata(pair,owner){
  check(typeof owner==='string'&&owner&&record(pair)&&record(pair.state),'expected original Compose owner')
  const meta=pair.meta
  check(record(meta)&&meta.schema==='janus.document/1'&&meta.owner===owner&&raw(meta.spec)===raw(SPEC)&&num(meta.serial)&&Array.isArray(meta.reviews)&&num(pair.state.revision),'wrong document owner or application contract')
  const head=headValue(meta.reviewArchive??null)
  return {meta,head}
}
const binding=owner=>hash({owner,spec:SPEC})
function details(r,owner){
  check(record(r)&&pin(r.id)&&record(r.plan)&&r.plan.owner===owner&&hash(r.plan)===r.id,'unknown or damaged archived decision')
  const inputs=r.plan.inputs,bundle=inputs?.[0]?.bundle
  check(Array.isArray(inputs)&&inputs.length>0&&record(bundle),'missing Compose evidence')
  validateNativeDraftBundle(bundle)
  const spec=bundle.spec,base=spec?.base,write=spec?.write
  check(spec?.schema==='compose.json/1'&&typeof write==='string'&&/^[a-zA-Z][a-zA-Z0-9_]*$/.test(write)&&write!=='revision'&&plain(base)&&Object.hasOwn(base,write)&&num(base.revision)&&Array.isArray(bundle.variants)&&bundle.variants.length===inputs.length&&r.plan.base===base.revision&&r.metric===spec.metric&&r.order===spec.order&&same(r.before,base),'invalid Compose evidence contract')
  check(bundle.variants.every(v=>record(v)&&record(v.metrics)&&Object.values(v.metrics).every(Number.isSafeInteger)&&typeof v.label==='string'&&typeof v.eligible==='boolean'&&typeof v.changed==='boolean'),'invalid archived metrics')
  const evidencePin=digest(bundle),quotes=offers(bundle)
  check(inputs.every((x,i)=>record(x)&&x.pin===evidencePin&&x.index===i)&&same(r.plan.quotes,quotes),'invalid evidence quotes')
  const {metric,order}=spec
  check(typeof metric==='string'&&metric&&['min','max'].includes(order),'invalid evidence ranking')
  let winner=null
  for(const [i,q]of quotes.entries())if(q.eligible){
    check(Number.isSafeInteger(q[metric]),'invalid evidence ranking metric')
    if(winner===null||(order==='min'?q[metric]<quotes[winner][metric]:q[metric]>quotes[winner][metric]))winner=i
  }
  check(r.winner===winner,'invalid evidence winner')
  const adopt=r.adopt??null,undo=r.undo??null,requests=r.native??{},index=r.index??null
  check(record(requests),'invalid receipt request keys')
  const identity=(x,prefix)=>record(x)&&typeof x.id==='string'&&x.id.length===32&&/^[0-9a-f]+$/.test(x.id)&&x.key===prefix+r.id.slice(0,30)
  if(adopt===null){
    check(undo===null&&index===null&&Object.keys(requests).length===0,'invalid prepared receipt')
  }else{
    check(num(index)&&index<quotes.length&&quotes[index].eligible===true&&exact(requests,undo===null?['adopt']:['adopt','undo'])&&requestKey(requests.adopt),'invalid approval receipt')
    const selected={...base,[write]:bundle.variants[index].draft,revision:base.revision+1}
    check(identity(adopt,'ha')&&adopt.base===base.revision&&adopt.parent===null&&same(adopt.state,selected)&&same(adopt.input,inputs[index])&&same(adopt.quote,quotes[index]),'invalid approval receipt')
    if(undo!==null)check(requestKey(requests.undo)&&requests.undo!==requests.adopt&&identity(undo,'hu')&&undo.id!==adopt.id&&undo.base===base.revision+1&&undo.parent===adopt.id&&undo.input===null&&undo.quote===null&&same(undo.state,{...base,revision:base.revision+2}),'invalid reversal receipt')
  }
  return {id:r.id,prior:r.prior,revision:r.plan.base,status:undo?'reversed':adopt?'adopted':'prepared',index,receipt:undo?.id??adopt?.id??null,changed:false,delta:r.delta??null,metric:r.metric,order:r.order,winner,quotes,owner,...(r.native?{requests}:{}),inputs,before:r.before,adopt,undo,pin:evidencePin,bundle}
}
function addLinks(rows,links,owner,review){
  let found=null
  for(const r of rows){
    const h=details(r,owner)
    check(!links.has(h.id)&&Object.hasOwn(r,'prior')&&(r.prior===null||pin(r.prior)),'duplicate or invalid review lineage')
    links.set(h.id,r.prior)
    if(h.id===review)found=h
  }
  return found
}
const makeChunk=(owner,previous,reviews)=>({schema:SCHEMA,owner,binding:binding(owner),previous,reviews})
function newHead(chunk){
  const count=(chunk.previous?.count??0)+chunk.reviews.length
  check(num(count),'review archive count exceeded')
  return {schema:SCHEMA,pin:hash(chunk),count,last:chunk.reviews.at(-1).id}
}
function verifyChunk(chunk,head,owner){
  check(exact(chunk,['schema','owner','binding','previous','reviews'])&&chunk.schema===SCHEMA&&chunk.owner===owner&&chunk.binding===binding(owner),'invalid review archive chunk')
  const prev=headValue(chunk.previous),rows=chunk.reviews
  check(Array.isArray(rows)&&rows.length>=1&&rows.length<=64&&(!prev||prev.count<head.count),'invalid review archive length')
  check(rows.every(r=>record(r)&&pin(r.id))&&new Set(rows.map(r=>r.id)).size===rows.length,'invalid archived review IDs')
  check(raw(newHead(chunk))===raw(head),'review archive chunk identity mismatch')
  return chunk
}
const load=async(archive,head,owner)=>verifyChunk(await archive.read(head.pin),head,owner)
async function lineage(meta,head,archive,owner,maxChunks,review){
  const links=new Map(),active=meta.reviews.map(r=>r?.id),activeSet=new Set(active)
  addLinks(meta.reviews,links,owner)
  let found=null,foundPin=null,count=0
  while(head){
    check(count<maxChunks,'review archive traversal bound reached')
    const chunk=await load(archive,head,owner),h=addLinks(chunk.reviews,links,owner,review)
    if(h){found=h;foundPin=head.pin}
    head=chunk.previous;count++
  }
  if(links.size){
    check(active.length>0,'archived owner lost its active suffix')
    let current=active.at(-1);const seen=new Set(),activeBack=[]
    while(current!==null){
      check(links.has(current)&&!seen.has(current),'review archive prior chain changed')
      seen.add(current);if(activeSet.has(current))activeBack.push(current)
      current=links.get(current)
    }
    check(seen.size===links.size&&raw(activeBack)===raw([...active].reverse()),'review archive lineage disconnected')
  }
  return {found,foundPin,chunks:count}
}
function callbacks(storage,archive,write=false){
  check(typeof storage?.read==='function'&&typeof archive?.read==='function'&&(!write||typeof storage.commit==='function'&&typeof archive.put==='function'),'expected trusted storage and archive callbacks')
}
export class ArchiveCommitUncertain extends Error{
  constructor(owner,head,cause){
    super('review archive publication uncertain; reopen original owner and inspect archive head',{cause})
    this.owner=owner;this.head=structuredClone(head)
  }
}
/** Archive callbacks own durable immutable content. This transaction only
 * CASes the active application state/journal. No automatic archive or retry. */
export async function compactComposeReviews(storage,archive,{owner,retainLatest=2,maxArchive=64,maxChunks=256}={}){
  callbacks(storage,archive,true)
  check(Number.isInteger(retainLatest)&&retainLatest>=1&&retainLatest<=32&&Number.isInteger(maxArchive)&&maxArchive>=1&&maxArchive<=64&&Number.isInteger(maxChunks)&&maxChunks>=1&&maxChunks<=4096,'invalid review archive bounds')
  const prior=await storage.read(),{meta,head}=metadata(prior,owner),rows=meta.reviews
  const {chunks:oldChunks}=await lineage(meta,head,archive,owner,maxChunks)
  const retired=[]
  for(const r of rows.slice(0,Math.max(0,rows.length-retainLatest))){
    if(retired.length>=maxArchive)break
    if(r.adopt&&!r.undo&&r.adopt.state.revision>=prior.state.revision)continue
    retired.push(r)
  }
  const cut=retired.length
  if(!cut)return {committed:true,archived:0,head}
  check(num(meta.serial+1),'cannot write review archive')
  const removed=new Set(retired.map(r=>r.id)),chunks=[]
  let at=0,nextHead=head
  while(at<cut){
    let accepted=null
    for(let end=at+1;end<=cut;end++){
      const candidate=makeChunk(owner,nextHead,retired.slice(at,end))
      let h
      try{h=newHead(candidate)}catch(e){if(e.message!=='handoff too large')throw e;break}
      accepted={chunk:candidate,head:h,end}
    }
    check(accepted,'single review exceeds archive chunk bound')
    chunks.push(accepted);at=accepted.end;nextHead=accepted.head
  }
  check(oldChunks+chunks.length<=maxChunks,'review archive traversal bound reached')
  for(const {chunk,head:h} of chunks){
    check(await archive.put(h.pin,structuredClone(chunk))===true,'archive storage did not confirm immutable chunk')
    check(raw(await load(archive,h,owner))===raw(chunk),'archive readback changed')
  }
  const replacement={state:prior.state,meta:{...meta,serial:meta.serial+1,reviews:rows.filter(r=>!removed.has(r.id)),reviewArchive:nextHead}}
  let committed
  try{committed=await storage.commit(prior,replacement)}catch(cause){throw new ArchiveCommitUncertain(owner,nextHead,cause)}
  if(typeof committed!=='boolean')throw new ArchiveCommitUncertain(owner,nextHead)
  return {committed,archived:committed?cut:0,head:committed?nextHead:head}
}
export async function inspectArchivedReview(storage,archive,{owner,review,maxChunks=256}={}){
  callbacks(storage,archive)
  check(pin(review)&&Number.isInteger(maxChunks)&&maxChunks>=1&&maxChunks<=4096,'invalid archived review lookup')
  const {meta,head}=metadata(await storage.read(),owner)
  check(!meta.reviews.some(r=>r.id===review),'review is still active; use the original session')
  const {found,foundPin}=await lineage(meta,head,archive,owner,maxChunks,review)
  check(found,'unknown archived decision')
  return {...found,archived:true,archivePin:foundPin}
}
export async function recoverArchivedReceipt(storage,archive,{owner,review,action,key,maxChunks=256}={}){
  const h=await inspectArchivedReview(storage,archive,{owner,review,maxChunks})
  check(['adopt','undo'].includes(action)&&typeof key==='string'&&key&&h.requests?.[action]===key&&h[action],'no matching confirmed archived receipt')
  if(action==='undo')check(h.undo.parent===h.adopt.id,'wrong parent receipt')
  return h[action]
}
