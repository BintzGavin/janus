// WHATWG Fetch application route adapter. No implicit authority, storage,
// listener, outbound network calls, transaction, or retry.
import {STORAGE_LIMIT,handlePortableStorageFrame} from './janus_storage_frame.mjs'
export {STORAGE_LIMIT}

class IngressError extends Error { constructor(status){super('storage ingress refused');this.status=status} }
const failure=(status,headers={})=>new Response(null,{status,headers:{'cache-control':'no-store',...headers}})
function cancel(body){
  if(body&&!body.locked)try{void Promise.resolve(body.cancel()).catch(()=>{})}catch{}
}
function declaredLength(headers){
  const v=headers.get('content-length')
  if(v===null)return null
  if(!/^(0|[1-9][0-9]*)$/.test(v))throw new IngressError(400)
  if(v.length>7||Number(v)>STORAGE_LIMIT)throw new IngressError(413)
  return Number(v)
}

/** The trusted authorizer receives only request metadata, never the body.
 * It selects the exact application-owned storage or returns null (denied).
 * inputTimeoutMs bounds authorization and reading; not a transaction deadline. */
export async function fetchStorageHandler(request,{authorize,inputTimeoutMs=5000}={}){
  if(typeof authorize!=='function'||!Number.isInteger(inputTimeoutMs)||inputTimeoutMs<1||inputTimeoutMs>60000)
    throw TypeError('expected storage authorizer and input deadline')
  if(!(request instanceof Request))throw TypeError('expected a Fetch Request')
  const body=request.body
  if(request.method!=='POST'){cancel(body);return failure(405,{allow:'POST'})}
  const type=request.headers.get('content-type')??''
  const encoding=request.headers.get('content-encoding')
  if(!/^application\/x-ndjson(?:\s*;\s*charset\s*=\s*(?:utf-8|"utf-8"))?$/i.test(type.trim())||
     (encoding!==null&&encoding.trim().toLowerCase()!=='identity')){
    cancel(body);return failure(415)
  }
  if(!body||body.locked||request.bodyUsed){cancel(body);return failure(400)}
  let length
  try{
    length=declaredLength(request.headers)
    if(length!==null&&request.headers.has('transfer-encoding'))throw new IngressError(400)
  }catch(e){cancel(body);return failure(e.status)}
  const ingress=new AbortController(),deadline=performance.now()+inputTimeoutMs
  let rejectStop,reader,complete=false
  const stop=new Promise((_,reject)=>{rejectStop=reject})
  // The stop notification can precede an awaited race (already aborted request).
  void stop.catch(()=>{})
  function abort(){
    if(ingress.signal.aborted)return
    ingress.abort();rejectStop(new IngressError(408))
  }
  function live(){
    if(request.signal.aborted||ingress.signal.aborted||performance.now()>=deadline){
      abort();throw new IngressError(408)
    }
  }
  const timer=setTimeout(abort,inputTimeoutMs)
  request.signal.addEventListener('abort',abort,{once:true})
  let storage,frame,reading=false
  try{
    live()
    const context=Object.freeze({url:request.url,method:'POST',headers:new Headers(request.headers),signal:ingress.signal})
    storage=await Promise.race([Promise.resolve().then(()=>{live();return authorize(context)}),stop])
    live()
    if(storage===null)return failure(403)
    if(!storage||typeof storage.read!=='function'||typeof storage.commit!=='function')return failure(503)
    reader=body.getReader();reading=true
    let buffer=new Uint8Array(0),size=0
    for(;;){
      const row=await Promise.race([reader.read(),stop]);live()
      if(row.done)break
      if(!(row.value instanceof Uint8Array))throw new IngressError(400)
      const next=size+row.value.byteLength
      if(next>STORAGE_LIMIT)throw new IngressError(413)
      if(length!==null&&next>length)throw new IngressError(400)
      // Retain one bounded buffer, not a list of attacker-sized chunk objects.
      if(next>buffer.length){
        const grown=new Uint8Array(Math.min(STORAGE_LIMIT,Math.max(next,4096,buffer.length*2)))
        grown.set(buffer.subarray(0,size));buffer=grown
      }
      buffer.set(row.value,size);size=next
    }
    if(length!==null&&size!==length)throw new IngressError(400)
    frame=buffer.subarray(0,size)
    live();complete=true
  }catch(e){return failure(e instanceof IngressError?e.status:reading?400:503)}
  finally{
    clearTimeout(timer);request.signal.removeEventListener('abort',abort)
    if(!complete&&!ingress.signal.aborted)ingress.abort()
    if(reader){
      if(!complete)try{void Promise.resolve(reader.cancel()).catch(()=>{})}catch{}
      reader.releaseLock()
    }else if(!complete)cancel(body)
  }
  // Do not impose an SDK timeout on the application's transaction or retry it.
  // An abort observed before dispatch prevents the callback; after dispatch,
  // let the app finish and suppress the success ACK if the request is gone.
  let dispatched=false
  function beforeDispatch(){
    if(request.signal.aborted)throw new IngressError(408)
    dispatched=true
  }
  try{
    const reply=await handlePortableStorageFrame(frame,{
      read(){beforeDispatch();return storage.read()},
      commit(prior,next){beforeDispatch();return storage.commit(prior,next)}
    })
    if(request.signal.aborted)return failure(503)
    return new Response(reply,{status:200,headers:{'content-type':'application/x-ndjson','cache-control':'no-store'}})
  }catch(e){
    return failure(dispatched?503:e instanceof IngressError?e.status:400)
  }
}
