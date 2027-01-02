// Explicit resident storage protocol janus.storage-resident/1, not one-shot executable storage.
import {spawn} from 'node:child_process'
import {isAbsolute} from 'node:path'
import {check} from './jh1.mjs'
import {STORAGE_LIMIT,storageRequest,storageReply,storageTransport} from './janus_storage_wire.mjs'
import {handlePortableStorageFrame,uniqueJSON,jsonValue,snapshot} from './janus_storage_frame.mjs'

const MAX_SEQ=Number.MAX_SAFE_INTEGER, PREFIX_LIMIT=17, STDERR_LIMIT=64*1024
const prefix=n=>Buffer.from(String(n)+'\t','ascii')
function append(p,chunk,limit){
  const next=p.size+chunk.length;check(next<=limit,'resident storage frame exceeds bound')
  if(next>p.data.length){
    const buf=Buffer.allocUnsafe(Math.min(limit,Math.max(next,4096,p.data.length*2)))
    p.data.copy(buf,0,0,p.size);p.data=buf
  }
  chunk.copy(p.data,p.size);p.size=next
}
function frameFor(data,seq){
  const pre=prefix(seq)
  check(data.length<=STORAGE_LIMIT+pre.length&&data.subarray(0,pre.length).equals(pre),'invalid resident storage sequence')
  return data.subarray(pre.length)
}
function writeFrame(stdout,output){
  return new Promise((resolve,reject)=>{
    let done=false
    function cleanup(){stdout.off?.('error',fail);stdout.off?.('close',closed)}
    function fail(){finish(Error('resident storage reply failed'))}
    function closed(){finish(Error('resident storage reply closed'))}
    function finish(error){
      if(done)return;done=true
      if(error){reject(error);setImmediate(cleanup)}
      else{cleanup();resolve()}
    }
    try{
      stdout.once?.('error',fail);stdout.once?.('close',closed)
      stdout.write(output,error=>finish(error))
    }catch(error){finish(error)}
  })
}
/** Trusted caller owns storage. Each bounded sequence-prefixed frame is
 * handled by the same ordinary producer codec. EOF between frames is clean.
 * Stop on any invalid frame or callback/write failure, never retry. */
export async function serveResidentStorage(storage,{stdin=process.stdin,stdout=process.stdout}={}){
  check(storage&&typeof storage.read==='function'&&typeof storage.commit==='function','expected storage callbacks')
  let seq=0,p={data:Buffer.alloc(0),size:0}
  for await(const raw of stdin){
    check(raw instanceof Uint8Array,'expected resident storage bytes')
    const chunk=Buffer.from(raw.buffer,raw.byteOffset,raw.byteLength)
    for(let i=0;i<chunk.length;){
      const lf=chunk.indexOf(10,i),end=lf<0?chunk.length:lf+1
      append(p,chunk.subarray(i,end),STORAGE_LIMIT+PREFIX_LIMIT);i=end
      if(lf<0)break
      check(seq<=MAX_SEQ,'resident storage sequence exhausted')
      const frame=frameFor(p.data.subarray(0,p.size),seq)
      const output=await handlePortableStorageFrame(frame,storage)
      await writeFrame(stdout,Buffer.concat([prefix(seq),output]))
      seq++;p.size=0
    }
  }
  check(p.size===0,'incomplete resident storage frame')
}

/** Spawn one explicitly configured trusted process. Exactly one pending
 * exchange; sequence-specific ACK, bounded deadline, no implicit reconnect.
 * Closing or losing a request cannot prove nonpublication. */
export function residentDocumentStore(executable,args=[],{timeoutMs=5000}={}){
  check(typeof executable==='string'&&isAbsolute(executable)&&!executable.includes('\0'),'absolute storage executable required')
  check(Array.isArray(args)&&args.every(x=>typeof x==='string'&&!x.includes('\0')),'expected storage argv strings')
  check(Number.isInteger(timeoutMs)&&timeoutMs>=1&&timeoutMs<=60000,'invalid storage deadline')
  const child=spawn(executable,[...args],{shell:false,detached:true,stdio:['pipe','pipe','pipe'],env:{PATH:'/usr/bin:/bin',LANG:'C.UTF-8'}})
  let closed=false,pending=null,seq=0,errSize=0
  function fail(message,terminate=true){
    if(closed)return
    closed=true
    const p=pending;pending=null
    if(p){clearTimeout(p.timer);p.reject(Error(message))}
    // This consumes/terminates only the child group we created, no retry.
    if(terminate&&child.pid)try{process.kill(-child.pid,'SIGKILL')}catch{}
    child.stdin.destroy();child.stdout.destroy();child.stderr.destroy()
  }
  function complete(p){
    if(closed||pending!==p||!p.sent||!p.hasReply)return
    clearTimeout(p.timer);pending=null;seq++;p.resolve(p.reply)
  }
  child.on('error',()=>fail('resident storage executable failed to start'))
  child.stdin.on('error',()=>fail('resident storage request delivery failed'))
  child.stdout.on('error',()=>fail('resident storage response failed'))
  child.stderr.on('error',()=>fail('resident storage diagnostics failed'))
  child.on('close',()=>fail('resident storage executable closed',false))
  child.stdout.on('end',()=>fail('resident storage response ended'))
  child.stderr.on('data',chunk=>{
    if(closed)return
    errSize+=chunk.length
    if(errSize>STDERR_LIMIT)fail('resident storage diagnostics exceed 64 KiB')
  })
  child.stdout.on('data',chunk=>{
    if(closed)return
    const p=pending
    if(!p||p.hasReply)return fail('unsolicited resident storage response')
    try{
      append(p,chunk,STORAGE_LIMIT+PREFIX_LIMIT)
      const lf=chunk.indexOf(10)
      if(lf<0)return
      check(lf===chunk.length-1,'multiple resident storage replies')
      const frame=frameFor(p.data.subarray(0,p.size),p.seq)
      const value=storageReply(frame)
      // Reuse the strict producer-side portable JSON checks. A malformed
      // reply must close the exchange before its value can be acknowledged.
      const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(frame.subarray(0,-1))
      uniqueJSON(text);jsonValue(value)
      if(p.op==='read')snapshot(value)
      else check(value===true||value===false,'storage did not confirm CAS result')
      p.reply=value;p.hasReply=true;complete(p)
    }catch{fail('invalid resident storage reply')}
  })
  function exchange(request){
    check(!closed,'resident storage is closed')
    check(!pending,'resident storage is busy')
    check(seq<=MAX_SEQ,'resident storage sequence exhausted')
    const input=storageRequest(request)
    return new Promise((resolve,reject)=>{
      const p={seq,op:request.op,resolve,reject,data:Buffer.alloc(0),size:0,sent:false,hasReply:false}
      pending=p
      p.timer=setTimeout(()=>fail('resident storage deadline exceeded'),timeoutMs)
      try{child.stdin.write(Buffer.concat([prefix(seq),input]),error=>{
        if(error){fail('resident storage request delivery failed');return}
        p.sent=true;complete(p)
      })}catch{fail('resident storage request delivery failed')}
    })
  }
  const transport=storageTransport(exchange)
  return Object.freeze({...transport,close(){fail('resident storage closed')}})
}
