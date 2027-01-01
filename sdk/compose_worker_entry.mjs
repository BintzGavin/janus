import {parentPort,workerData} from 'node:worker_threads'
import {evaluate,digest,need} from './compose_engine.mjs'
import {raw} from './jh1.mjs'

// Trusted deterministic policy code only. This worker receives detached
// evidence inputs, never a live provider, owner handle or approval key.
try{
  const result=await evaluate(workerData.spec,workerData.old)
  const pin=digest(result.bundle),inputs=result.bundle.variants.map((_,index)=>({pin,index}))
  inputs[0].bundle=result.bundle
  need(raw(inputs).length<=240000,'comparison evidence exceeds review limit')
  parentPort.postMessage({ok:true,result})
}catch(error){
  parentPort.postMessage({ok:false,error:error instanceof Error?error.message:String(error)})
}
