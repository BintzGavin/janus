import {Worker} from 'node:worker_threads'
import {need} from './compose_engine.mjs'

const MAX_WORKERS=4, MAX_CASES=16
let activeCount=0
export function workerDeadline(timeoutMs){
  need(Number.isInteger(timeoutMs)&&timeoutMs>=1&&timeoutMs<=120000,'comparison worker deadline must be 1–120000 ms')
  return timeoutMs
}
function start(spec,old,timeoutMs){
  workerDeadline(timeoutMs)
  need(activeCount<MAX_WORKERS,'comparison worker capacity exceeded')
  const thread=new Worker(new URL('./compose_worker_entry.mjs',import.meta.url),{workerData:{spec,old},execArgv:[]})
  activeCount++
  let done=false,timer,finish
  const promise=new Promise((resolve,reject)=>{
    finish=async(error,result)=>{
      if(done)return
      done=true;clearTimeout(timer)
      try{await thread.terminate()}catch(cause){error??=cause}
      finally{activeCount--}
      if(error)reject(error);else resolve(result)
    }
    thread.once('message',m=>{
      if(m?.ok===true&&m.result)void finish(null,m.result)
      else void finish(Error(typeof m?.error==='string'?m.error:'comparison worker failed'))
    })
    thread.once('error',error=>{void finish(error)})
    thread.once('exit',()=>{void finish(Error('comparison worker exited before result'))})
    timer=setTimeout(()=>{void finish(Error('comparison worker deadline exceeded'))},timeoutMs)
  })
  return {promise,cancel(){void finish(Error('comparison worker cancelled'))}}
}
export function evaluateOffThread(spec,old,timeoutMs=30000){
  return start(spec,old,timeoutMs).promise
}
export async function evaluateConcurrent(specs,workers,timeoutMs=30000){
  need(Array.isArray(specs)&&specs.length>=1&&specs.length<=MAX_CASES,'expected 1–16 comparison cases')
  need(Number.isInteger(workers)&&workers>=1&&workers<=MAX_WORKERS,'expected 1–4 scenario workers')
  workerDeadline(timeoutMs)
  const results=new Array(specs.length),active=new Set()
  let cursor=0,firstError
  async function run(){
    while(!firstError&&cursor<specs.length){
      const index=cursor++
      let task
      try{
        task=start(specs[index],undefined,timeoutMs);active.add(task)
        results[index]=await task.promise
      }catch(error){
        if(!firstError){firstError=error;for(const other of active)other.cancel()}
      }finally{if(task)active.delete(task)}
    }
  }
  await Promise.all(Array.from({length:Math.min(workers,specs.length)},run))
  if(firstError)throw firstError
  return results
}
