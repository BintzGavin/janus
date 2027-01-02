import {evaluate,need,digest,canonical} from './compose_engine.mjs'
import {requireSourceReplay} from './compose_native_drafts.mjs'
import {evaluateOffThread,workerDeadline} from './compose_worker.mjs'
import {planSource,extendInput} from './compose_sources.mjs'
import {frontier} from './compose_frontier.mjs'
import {previewOptions,selectedChanges} from './compose_preview.mjs'
import {validateReuse} from './compose_snapshot.mjs'
import {bind,bindMemory,bindDocument} from './compose_document.mjs'
import {sqliteDocumentStore} from './janus_sqlite_document.mjs'
function validate({owner,create,backend}){
  need(typeof create==='boolean'&&(create?!owner:typeof owner==='string'&&owner),'supply the original owner')
  need(backend==='janus','unknown controller')
}
function verified(c,{owner,create}){
  if(!create&&owner!==c.owner){c.close();throw Error('different owner')}
  return controller(c)
}
export async function session(file,{owner,create=false,backend='janus'}={}){
  const options={owner,create,backend};validate(options)
  return verified(await bind(file,create),options)
}
// Process-lifetime session; caller's initial object is copied by memoryProvider.
export function memorySession(initial){
  return controller(bindMemory(initial))
}
// The application supplies a trusted isolated read and synchronous atomic CAS.
export function documentSession(storage,{owner,create=false,backend='janus'}={}){
  const options={owner,create,backend};validate(options)
  return verified(bindDocument(storage,create),options)
}
// A single application-owned JSON row, retaining the caller's idle connection.
export function sqliteDocumentSession(db,{table,id,...options}={}){
  return documentSession(sqliteDocumentStore(db,{table,id}),options)
}
function controller(c){
  function recover(id,action,key){
    const h=c.inspect(id)
    need(['adopt','undo'].includes(action)&&h.owner===c.owner&&h.id===id&&key&&h.requests?.[action]===key&&h[action],'no matching confirmed receipt')
    if(action==='undo')need(h.undo.parent===h.adopt.id,'wrong parent receipt')
    return h[action]
  }
  return Object.freeze({
    owner:c.owner,state:c.state,history:c.history,close:c.close,recover,update:c.update,
    async compare(plan,{reuse=true,reuseReview,worker=false,timeoutMs=30000}={}){
      validateReuse(reuse,reuseReview)
      need(typeof worker==='boolean','worker must be boolean');if(worker)workerDeadline(timeoutMs)
      const input=reuse?c.comparisonInput(reuseReview):{state:c.state(),bundle:null}
      const spec=planSource(plan,input.state)
      const {bundle,reused,execution}=await (worker?evaluateOffThread(spec,input.bundle,timeoutMs):evaluate(spec,input.bundle))
      return {...c.review(bundle),maximum:spec.maximum,reused,...(spec.prefixReuse!==undefined?{execution}:{})}
    },
    // Only trusted code may be replayed; the expected pin must be supplied
    // independently and the receiving application decides schema compatibility.
    async compareArchived(evidence,{expectedPin,compatible}={}){
      need(typeof expectedPin==='string'&&/^[0-9a-f]{64}$/.test(expectedPin),'supply the trusted archived evidence pin')
      need(typeof compatible==='function','supply an application compatibility check')
      const archive=JSON.parse(canonical(evidence))
      need(digest(archive)===expectedPin,'archived evidence pin mismatch')
      const saved=archive.spec
      requireSourceReplay(saved)
      const base=JSON.parse(canonical(c.state()))
      need(saved?.schema==='compose.json/1'&&typeof saved.write==='string'&&saved.write!=='revision'&&
           Object.hasOwn(saved.base,saved.write)&&Object.hasOwn(base,saved.write),
           'incompatible archived write field')
      // The application, not a superficial shape match, knows which fields,
      // units, invariants and meanings its policy expects. Copies prevent
      // the predicate from mutating the archived/recipient review inputs.
      need(compatible(structuredClone(saved.base),structuredClone(base))===true,'incompatible recipient state')
      need(digest((await evaluate(saved)).bundle)===expectedPin,'archived evidence replay changed')
      // Carry only the policy contract. Never transfer the old owner,
      // review ID, extension ancestry, selected result or approval receipts.
      const {engine,node,schema,write,metric,order,maximum,names,score,programs,routes,prefixReuse}=saved
      const spec={engine,node,schema,write,metric,order,maximum,names,base,score,programs,
        ...(routes===undefined?{}:{routes}),...(prefixReuse===undefined?{}:{prefixReuse}),
        portable:{sourcePin:expectedPin}}
      const {bundle,execution}=await evaluate(spec)
      return {...c.review(bundle),maximum,sourcePin:expectedPin,reused:[],
        ...(prefixReuse!==undefined?{execution}:{})}
    },
    async extend(id,index,suffixes){
      const parent=c.inspect(id).bundle
      requireSourceReplay(parent.spec)
      const spec=extendInput(parent,id,index,suffixes,c.state())
      const {bundle,reused,execution}=await evaluate(spec)
      need(digest(bundle.variants[1])===digest(parent.variants[index]),'saved candidate replay changed')
      return {...c.review(bundle),maximum:spec.maximum,reused,extension:spec.extension,...(spec.prefixReuse!==undefined?{execution}:{})}
    },
    evidence(id){return c.inspect(id).bundle},
    previewChanges(id,index,options){const limits=previewOptions(options);return selectedChanges(c.inspect(id),index,limits)},
    frontier(id,objectives){return frontier(c.inspect(id).bundle,id,objectives)},
    async replay(id){
      const h=c.inspect(id)
      requireSourceReplay(h.bundle.spec)
      need(digest((await evaluate(h.bundle.spec)).bundle)===h.pin,'different outcome')
      return {id,pin:h.pin,matches:true}
    },
    approve(id,index,key){c.approve(id,index,key);return recover(id,'adopt',key)},
    undo(id,key,parent){c.reverse(id,key,parent);return recover(id,'undo',key)}
  })
}
export {asyncDocumentSession} from './compose_async.mjs'
export {compareScenarios} from './compose_scenarios.mjs'

export {sqliteProjectionStore} from "./janus_sqlite_projection.mjs"
export {sqliteJSONColumnStore} from './janus_sqlite_json_column.mjs'
export {sqliteJSONDocumentProjectionStore} from './janus_sqlite_json_documents.mjs'

export {executableDocumentStore} from './janus_executable_store.mjs'
export {residentDocumentStore,serveResidentStorage} from './janus_resident_storage.mjs'

export {fetchDocumentStore} from './janus_fetch_store.mjs'
// Application-side producer for the existing strict NDJSON storage wire.
export {handleStorageFrame,serveExecutableStorage} from './janus_storage_handler.mjs'
export {STORAGE_LIMIT} from './janus_storage_wire.mjs'

export {sqliteTableProjectionStore} from './janus_sqlite_table_projection.mjs'

export {groupedDocumentStore,asyncGroupedDocumentStore} from './janus_grouped_document.mjs'

export {gitTreeProjectionStore} from './janus_git_tree.mjs'
export {compactComposeReviews,inspectArchivedReview,recoverArchivedReceipt,ArchiveCommitUncertain} from './compose_review_archive.mjs'
