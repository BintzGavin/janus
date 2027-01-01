import {check} from './jh1.mjs'
import {STORAGE_LIMIT,storageRequest,storageReply,storageTransport} from './janus_storage_wire.mjs'
// Explicit trusted application HTTP endpoint, not a general URL-fetching service.
export function fetchDocumentStore(endpoint,{headers={},timeoutMs=5000}={}){
  let url
  try{if(typeof endpoint!=='string')throw Error();url=new URL(endpoint)}catch{throw Error('invalid storage endpoint')}
  check(!url.username&&!url.password&&!url.hash&&(url.protocol==='https:'||(url.protocol==='http:'&&['127.0.0.1','[::1]'].includes(url.hostname))),'expected trusted HTTPS endpoint or literal loopback HTTP')
  check(Number.isInteger(timeoutMs)&&timeoutMs>=1&&timeoutMs<=60000,'invalid storage deadline')
  const target=url.href
  let requestHeaders
  try{requestHeaders=new Headers(headers)}catch{throw Error('invalid storage headers')}
  for(const name of ['host','content-length','transfer-encoding','connection','upgrade','proxy-authorization'])check(!requestHeaders.has(name),'unsupported transport header')
  requestHeaders.set('content-type','application/x-ndjson');requestHeaders.set('accept','application/x-ndjson')
  async function exchange(request){
    const body=storageRequest(request),controller=new AbortController()
    const timer=setTimeout(()=>controller.abort(),timeoutMs)
    let reader
    try{
      let response
      try{response=await fetch(target,{method:'POST',headers:requestHeaders,body,signal:controller.signal,redirect:'error',credentials:'omit',cache:'no-store'})}
      catch{throw Error(controller.signal.aborted?'storage HTTP deadline exceeded':'storage HTTP request failed')}
      check(response.status===200,'storage HTTP response was not 200')
      check(response.headers.get('content-type')?.split(';')[0].trim().toLowerCase()==='application/x-ndjson'&&response.body,'invalid storage HTTP content type')
      reader=response.body.getReader()
      let size=0;const chunks=[]
      while(true){
        let row
        try{row=await reader.read()}catch{throw Error(controller.signal.aborted?'storage HTTP deadline exceeded':'storage HTTP response failed')}
        if(row.done)break
        size+=row.value.byteLength;check(size<=STORAGE_LIMIT,'storage reply exceeds 8 MiB');chunks.push(row.value)
      }
      try{return storageReply(Buffer.concat(chunks,size))}catch{throw Error('invalid storage HTTP reply')}
    }finally{
      clearTimeout(timer);controller.abort()
      if(reader)reader.releaseLock()
    }
  }
  return storageTransport(exchange)
}
