import {gitTreeProjectionStore,asyncGroupedDocumentStore,asyncDocumentSession} from '@swirlcreative/janus/compose'
type State={revision:number;routes:{files:{id:string;requests:number;pool:string|null}[]};limits:Record<string,number>;capacity:Record<string,number>}
async function checked(){
 const options={ref:'refs/heads/app-config',revision:'config/revision.json',files:{routes:'config/routes.json',limits:'config/limits.json',capacity:'config/capacity.json'},journal:'.janus/reviews.json'}
 const raw=await gitTreeProjectionStore<State>('/trusted/repository.git',options)
 const prior=await raw.read();const oid:string=prior.commit
 const mapped=asyncGroupedDocumentStore(raw,{group:'allocation',fields:['routes','limits']})
 const s=await asyncDocumentSession(mapped,{create:true})
 const state=await s.state();const id:string=state.allocation.routes.files[0].id
 // @ts-expect-error removed top-level field
 state.routes
 // @ts-expect-error missing mapped file
 await gitTreeProjectionStore<State>('/trusted/repository.git',{...options,files:{routes:'routes.json'}})
 // @ts-expect-error numeric revision path not supported
 await gitTreeProjectionStore<State>('/trusted/repository.git',{...options,revision:12})
 void [oid,id]
}
