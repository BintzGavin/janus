// Strict producer framing for a trusted application's existing storage contract.
// No transaction, authentication, deadline, HTTP server or retry ownership.
import {check} from './jh1.mjs'
import {STORAGE_LIMIT} from './janus_storage_wire.mjs'

import {handlePortableStorageFrame} from './janus_storage_frame.mjs'

/** Preserve the Node producer's Buffer return contract. */
export async function handleStorageFrame(frame,storage){
  return Buffer.from(await handlePortableStorageFrame(frame,storage))
}

// Writable.write's boolean is backpressure, not a short-write indicator.
// Wait for the write completion callback; an error/close is not a CAS false.
function writeFrame(stdout,output){
  return new Promise((resolve,reject)=>{
    let done=false
    const cleanup=()=>{stdout.off?.('error',failed);stdout.off?.('close',closed)}
    function finish(error){
      if(done)return;done=true
      if(error){reject(error);setImmediate(cleanup)} // the stream may emit error after its callback
      else{cleanup();resolve()}
    }
    const failed=error=>finish(error),closed=()=>finish(Error('storage reply closed'))
    try{
      stdout.once?.('error',failed);stdout.once?.('close',closed)
      stdout.write(output,error=>finish(error))
    }catch(error){finish(error)}
  })
}

/** Read one complete bounded frame and EOF before any application callback. */
export async function serveExecutableStorage(storage){
  const {stdin=process.stdin,stdout=process.stdout}=storage
  let size=0
  const chunks=[]
  for await(const chunk of stdin){
    check(chunk instanceof Uint8Array,'expected storage request bytes')
    size+=chunk.byteLength
    check(size<=STORAGE_LIMIT,'storage request exceeds 8 MiB')
    chunks.push(Buffer.from(chunk))
  }
  const output=await handleStorageFrame(Buffer.concat(chunks,size),storage)
  await writeFrame(stdout,output)
}
