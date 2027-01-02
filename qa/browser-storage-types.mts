import {indexedDBDocumentStore,handleStorageFrame,STORAGE_LIMIT} from '@swirlcreative/janus/browser-storage'
interface State {revision:number;id:string;orders:{id:string;minutes:number}[]}
declare const db:IDBDatabase
async function checked(){
 const s=indexedDBDocumentStore<State>(db,{store:'jobs',key:'workshop'})
 const q=await s.read();const n:number=q.state.orders[0].minutes
 const k:string|number=q.resource.key
 const cap:8388608=STORAGE_LIMIT
 const ok:boolean=await s.commit(q,{state:{...q.state,revision:q.state.revision+1},meta:{}})
 const frame:Uint8Array=await handleStorageFrame(new Uint8Array(),s)
 // @ts-expect-error structured key not supported
 indexedDBDocumentStore(db,{store:'jobs',key:['one','two']})
 // @ts-expect-error revision must be numeric
 await s.commit(q,{state:{...q.state,revision:'2'},meta:{}})
 // @ts-expect-error byte frame only
 await handleStorageFrame('read',s)
 // @ts-expect-error declared state fields
 q.state.absent
 void [n,k,cap,ok,frame]
}
