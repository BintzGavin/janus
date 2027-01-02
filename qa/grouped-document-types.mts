import {asyncGroupedDocumentStore,groupedDocumentStore,asyncDocumentSession,documentSession,type AsyncDocumentStorage,type DocumentStorage} from '../sdk/janus_compose.mjs'
type State={revision:number; routes:{id:string;truck:string|null}[];reservations:Record<string,number>;audit:string}
declare const plain:DocumentStorage<State>
declare const asyncPlain:AsyncDocumentStorage<State>
async function test(){
 const grouped=groupedDocumentStore(plain,{group:'dispatch',fields:['routes','reservations']})
 const s=documentSession(grouped,{create:true})
 const state=s.state()
 state.dispatch.routes[0].truck
 state.dispatch.reservations.A
 state.audit
 // @ts-expect-error removed root field
 state.routes
 // @ts-expect-error nonexistent source field
 groupedDocumentStore(plain,{group:'dispatch',fields:['missing','routes']})
 // @ts-expect-error reserved revision
 groupedDocumentStore(plain,{group:'dispatch',fields:['revision','routes']})
 const mapped=asyncGroupedDocumentStore(asyncPlain,{group:'dispatch',fields:['routes','reservations']})
 const m=(await mapped.read()).state; m.dispatch.routes
 // @ts-expect-error removed root field on the mapped storage
 m.reservations
 const a=await asyncDocumentSession(mapped,{create:true})
 const v=await a.state();v.dispatch.reservations.A
 // @ts-expect-error removed root field
 v.reservations
}
