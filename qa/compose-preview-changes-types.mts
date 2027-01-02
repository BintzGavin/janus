import { memorySession, asyncDocumentSession, type ChangePreview, type AsyncDocumentStorage } from '../sdk/janus_compose.mjs'
interface State {revision:number; work:{qty:number}}
const initial:State={revision:0,work:{qty:1}}
const m=memorySession<State,'score','work'>(initial)
const p:ChangePreview<'work'>=m.previewChanges('review',1,{maxChanges:10,maxValueBytes:32})
const field:'work'=p.write
for(const c of p.changes){
 if(c.after.kind==='value'){const v=c.after.value;void v}
 if(c.path===null){const n:number=c.pathBytes;void n}
}
declare const store:AsyncDocumentStorage<State>
async function use(){const a=await asyncDocumentSession<State,'score','work'>(store,{owner:'saved'});const q:ChangePreview<'work'>=await a.previewChanges('review',1);return q.complete}
if(false){
 // @ts-expect-error index is a number
 m.previewChanges('review','1')
 // @ts-expect-error options are bounded numeric values
 m.previewChanges('review',1,{maxChanges:'1'})
 // @ts-expect-error no unsupported option
 m.previewChanges('review',1,{allowExtra:true})
 // @ts-expect-error archived preview is not a receipt
 const receipt:string=p.receipt
 void receipt
}
void field;void use
