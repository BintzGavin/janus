import {fetchStorageHandler,STORAGE_LIMIT,type FetchStorageOptions} from '../sdk/janus_fetch_handler.mjs'
import type {AsyncDocumentStorage,DocumentPair} from '../sdk/janus_compose.mjs'
interface State {revision:number;rows:{id:string;allocated:number}[]}
interface Pair extends DocumentPair<State>{opaque:string}
declare const request:Request
declare const storage:AsyncDocumentStorage<State,Pair>
const options:FetchStorageOptions<State,Pair>={authorize:async context=>{
  const signal:AbortSignal=context.signal
  const method:'POST'=context.method
  if(context.headers.get('authorization')===null||signal.aborted)return null
  // @ts-expect-error authorization has no request body
  void context.body
  // @ts-expect-error route metadata is read-only
  context.url='other'
  void method;return storage
},inputTimeoutMs:1000}
const response:Response=await fetchStorageHandler(request,options)
const cap:8388608=STORAGE_LIMIT
await fetchStorageHandler(request,{authorize:()=>storage})
await fetchStorageHandler(request,{authorize:()=>null})
// @ts-expect-error must explicitly authorize and select storage
await fetchStorageHandler(request,{})
// @ts-expect-error boolean authorization does not select a storage
await fetchStorageHandler(request,{authorize:()=>true})
// @ts-expect-error incorrect datetime/deadline type
await fetchStorageHandler(request,{authorize:()=>storage,inputTimeoutMs:'500'})
// @ts-expect-error incomplete storage callback
await fetchStorageHandler(request,{authorize:()=>({read:storage.read})})
void [response,cap]
