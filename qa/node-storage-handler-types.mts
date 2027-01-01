import {handleStorageFrame,serveExecutableStorage,STORAGE_LIMIT} from '@swirlcreative/janus/compose'
import type {AsyncDocumentStorage,DocumentPair,StorageByteOutput,RevisionState} from '@swirlcreative/janus/compose'
interface State extends RevisionState{inventory:{sku:string;available:number}[]}
type Snapshot=DocumentPair<State>&{opaque:string}
const seed:Snapshot={state:{revision:0,inventory:[{sku:'A',available:3}]},opaque:'original'}
const app:AsyncDocumentStorage<State,Snapshot>={
  async read(){return seed},
  async commit(prior,next){return prior.opaque==='original'&&next.state.revision===1}
}
const frame=new TextEncoder().encode('{"op":"read","args":[]}\n')
const reply:Uint8Array=await handleStorageFrame(frame,app)
if(JSON.parse(new TextDecoder().decode(reply)).result.state.inventory[0].sku!=='A')throw Error('installed producer reply differs')
let out:Uint8Array|undefined
const stdout:StorageByteOutput={write(bytes,callback){out=bytes;queueMicrotask(()=>callback());return false}}
async function* stdin(){yield frame}
await serveExecutableStorage({...app,stdin:stdin(),stdout})
if(!out||new TextDecoder().decode(out)!==new TextDecoder().decode(reply)||STORAGE_LIMIT!==8388608)throw Error('installed executable framing differs')
if(false){
  // @ts-expect-error a string is not a bounded byte frame
  await handleStorageFrame('bad',app)
  // @ts-expect-error an unconfirmed numeric callback result is not a CAS boolean
  await handleStorageFrame(frame,{read:()=>seed,commit:()=>1})
  // @ts-expect-error a promise of undefined is not a confirmed CAS result
  await serveExecutableStorage({read:()=>seed,commit:async()=>undefined})
  // @ts-expect-error a string iterator is not a byte stream
  await serveExecutableStorage({...app,stdin:(async function*(){yield 'bad'})()})
}
console.log('Installed strict typed Node storage producer runtime PASS')
