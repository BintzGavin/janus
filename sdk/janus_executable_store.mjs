import {spawn} from 'node:child_process'
import {isAbsolute} from 'node:path'
import {check} from './jh1.mjs'
import {STORAGE_LIMIT as LIMIT,storageRequest,storageReply,storageTransport} from './janus_storage_wire.mjs'
const STDERR=64*1024
// Trusted local Linux executable; one request/process, no shell, no retries.
export function executableDocumentStore(executable,args=[],{timeoutMs=5000}={}){
  check(typeof executable==='string'&&isAbsolute(executable)&&!executable.includes('\0'),'absolute storage executable required')
  check(Array.isArray(args)&&args.every(x=>typeof x==='string'&&!x.includes('\0')),'expected storage argv strings')
  check(Number.isInteger(timeoutMs)&&timeoutMs>=1&&timeoutMs<=60000,'invalid storage deadline')
  const argv=[...args]
  function exchange(request){
    const input=storageRequest(request)
    return new Promise((resolve,reject)=>{
      const child=spawn(executable,argv,{shell:false,detached:true,stdio:['pipe','pipe','pipe'],env:{PATH:'/usr/bin:/bin',LANG:'C.UTF-8'}})
      let done=false,size=0,errSize=0;const chunks=[]
      const timer=setTimeout(()=>fail('storage deadline exceeded'),timeoutMs)
      function fail(message,terminate=true){
        if(done)return;done=true;clearTimeout(timer)
        // Stop the direct child/process group and close our pipes. Trusted children must not detach descendants.
        if(terminate&&child.pid)try{process.kill(-child.pid,'SIGKILL')}catch{}
        child.stdin.destroy();child.stdout.destroy();child.stderr.destroy()
        reject(Error(message))
      }
      child.on('error',()=>fail('storage executable failed to start'))
      child.stdin.on('error',()=>fail('storage request delivery failed'))
      child.stdout.on('error',()=>fail('storage response failed'))
      child.stderr.on('error',()=>fail('storage diagnostics failed'))
      child.stdout.on('data',chunk=>{if(done)return;size+=chunk.length;if(size>LIMIT)return fail('storage reply exceeds 8 MiB');chunks.push(chunk)})
      child.stderr.on('data',chunk=>{if(done)return;errSize+=chunk.length;if(errSize>STDERR)fail('storage diagnostics exceed 64 KiB')})
      child.on('close',(code,signal)=>{
        if(done)return
        if(code!==0||signal!==null)return fail('storage executable did not confirm completion',false)
        try{
          const result=storageReply(Buffer.concat(chunks,size))
          done=true;clearTimeout(timer);resolve(result)
        }catch{fail('invalid storage reply',false)}
      })
      child.stdin.end(input)
    })
  }
  return storageTransport(exchange)
}
