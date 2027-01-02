// Application-owned browser IndexedDB connection. One existing flat JSON
// record and its Janus journal in the same native readwrite transaction.
import {jsonValue,snapshot,STORAGE_LIMIT,handlePortableStorageFrame} from './janus_storage_frame.mjs'
export {STORAGE_LIMIT,handlePortableStorageFrame as handleStorageFrame}
const own=(x,k)=>Object.hasOwn(x,k)
const plain=x=>x!==null&&typeof x==='object'&&Object.getPrototypeOf(x)===Object.prototype
const check=(v,m)=>{if(!v)throw Error(m)}
const name=x=>typeof x==='string'&&x.length>0&&x.length<=1024&&x.isWellFormed()
const validKey=x=>name(x)||Number.isSafeInteger(x)&&!Object.is(x,-0)
const canonical=x=>{
 if(x===null||typeof x!=='object')return JSON.stringify(x)
 if(Array.isArray(x))return '['+x.map(canonical).join(',')+']'
 return '{'+Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+canonical(x[k])).join(',')+'}'
}
function encoding(value){
 jsonValue(value)
 const text=canonical(value)
 check(new TextEncoder().encode(text).byteLength<=STORAGE_LIMIT,'IndexedDB document exceeds 8 MiB')
 return text
}
/** Borrow an already open ordinary IDBDatabase. No upgrades or object creation. */
export function indexedDBDocumentStore(db,{store,key}={}){
 check(db&&typeof db.transaction==='function'&&name(db.name)&&name(store)&&validKey(key),'expected existing IndexedDB document store and key')
 const resource=Object.freeze({database:db.name,store,key})
 function keyPath(s){
  const k=s.keyPath
  check(k===null||typeof k==='string'&&/^[A-Za-z_][A-Za-z0-9_]*$/.test(k)&&k!=='_janus'&&k!=='revision','unsupported IndexedDB key path')
  return k
 }
 function readRecord(row,k){
  check(plain(row),'expected one existing JSON document record')
  encoding(row)
  if(k!==null)check(own(row,k)&&row[k]===key,'IndexedDB record identity differs')
  const {_janus:meta,...state}=row
  const result={state,...(own(row,'_janus')?{meta}:{}),resource:{...resource}}
  snapshot(result)
  return result
 }
 function txn(mode,visit){
  return new Promise((resolve,reject)=>{
   let tx,reason,result
   try{tx=db.transaction(store,mode,mode==='readwrite'?{durability:'strict'}:undefined)}catch(e){reject(e);return}
   function failed(e){reason=e;try{tx.abort()}catch{reject(e)}}
   function watch(request){
    request.onerror=()=>failed(request.error??Error('IndexedDB request failed'))
   }
   tx.oncomplete=()=>reason||result===undefined?reject(reason??Error('IndexedDB request not confirmed')):resolve(result)
   tx.onabort=()=>reject(reason??tx.error??Error('IndexedDB transaction aborted'))
   // An application error listener may cancel IndexedDB's default abort.
   // Explicitly abort any failed request. Require put success AND completion.
   try{
    const os=tx.objectStore(store),k=keyPath(os),request=os.get(key)
    watch(request)
    request.onsuccess=()=>{
     try{
      const value=visit(readRecord(request.result,k),os,k)
      if(mode==='readwrite'&&value!==false){
       watch(value);value.onsuccess=()=>{result=true}
      }else result=value
     }catch(e){failed(e)}
    }
   }catch(e){failed(e)}
  })
 }
 return Object.freeze({
  read(){return txn('readonly',current=>current)},
  commit(prior,next){
   jsonValue(prior);jsonValue(next);snapshot(prior);snapshot(next,true)
   check(plain(prior)&&plain(next)&&plain(prior.resource)&&
     encoding(prior.resource)===encoding(resource)&&Object.keys(next).length===2&&own(next,'state')&&own(next,'meta')&&
     !own(next.state,'_janus'),'invalid IndexedDB document replacement')
   // Snapshot the caller data before yielding to the asynchronous transaction.
   const expected=encoding(prior),replacement=JSON.parse(encoding({...next.state,_janus:next.meta}))
   return txn('readwrite',(current,os,k)=>{
    if(encoding(current)!==expected)return false
    if(k===null)return os.put(replacement,key)
    check(own(replacement,k)&&replacement[k]===key,'cannot change IndexedDB record identity');return os.put(replacement)
   })
  }
 })
}
