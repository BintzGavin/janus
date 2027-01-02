// Read-only selected-alternative preview of already checked archived evidence.
// No policy execution, live state verification, publication or approval.
import {createHash} from 'node:crypto'
import {canonical,need,plain} from './compose_engine.mjs'
const absent=Symbol('absent')
const hash=text=>createHash('sha256').update(text).digest('hex')
const pointer=key=>key.replaceAll('~','~0').replaceAll('/','~1')
const PATH_BYTES=512
export function previewOptions(options={}){
  need(plain(options)&&Object.keys(options).every(k=>k==='maxChanges'||k==='maxValueBytes'),'invalid change preview options')
  const {maxChanges=24,maxValueBytes=256}=options
  need(Number.isInteger(maxChanges)&&maxChanges>=1&&maxChanges<=128,'maxChanges must be 1–128')
  need(Number.isInteger(maxValueBytes)&&maxValueBytes>=0&&maxValueBytes<=1024,'maxValueBytes must be 0–1024')
  return {maxChanges,maxValueBytes}
}
export function selectedChanges(inspection,index,{maxChanges,maxValueBytes}){
  const {bundle}=inspection
  need(Number.isInteger(index)&&index>=0&&index<bundle.variants.length,'invalid preview alternative index')
  const {spec}=bundle,v=bundle.variants[index],before=spec.base[spec.write],after=v.draft
  const changes=[]
  let changesTruncated=false,summarizedValues=0,summarizedPaths=0
  function value(x){
    if(x===absent)return {kind:'absent'}
    const encoded=canonical(x),bytes=Buffer.byteLength(encoded),sha256=hash(encoded)
    if(bytes>maxValueBytes){summarizedValues++;return {kind:'summary',bytes,sha256}}
    return {kind:'value',bytes,sha256,value:JSON.parse(encoded)}
  }
  function emit(path,kind,a,b){
    if(changes.length===maxChanges){changesTruncated=true;return}
    const pathBytes=Buffer.byteLength(path)
    let location
    if(pathBytes>PATH_BYTES){summarizedPaths++;location={path:null,pathBytes,pathSha256:hash(path)}}
    else location={path}
    changes.push({...location,kind,before:value(a),after:value(b)})
  }
  function walk(a,b,path){
    if(changesTruncated||a===b)return
    if(a===absent){emit(path,'add',a,b);return}
    if(b===absent){emit(path,'remove',a,b);return}
    if(Array.isArray(a)&&Array.isArray(b)&&a.length===b.length){
      for(let i=0;i<a.length&&!changesTruncated;i++)walk(a[i],b[i],path+'/'+i)
      return
    }
    if(plain(a)&&plain(b)){
      const keys=[...new Set([...Object.keys(a),...Object.keys(b)])].sort()
      for(const key of keys){
        if(changesTruncated)break
        walk(Object.hasOwn(a,key)?a[key]:absent,Object.hasOwn(b,key)?b[key]:absent,path+'/'+pointer(key))
      }
      return
    }
    emit(path,'replace',a,b)
  }
  walk(before,after,'')
  return {scope:'archived',id:inspection.id,pin:inspection.pin,index,strategy:v.label,
    eligible:v.eligible,status:inspection.status,revision:spec.base.revision,write:spec.write,
    beforeDigest:hash(canonical(before)),afterDigest:hash(canonical(after)),
    changes,changesTruncated,summarizedValues,summarizedPaths,
    complete:!changesTruncated&&!summarizedValues&&!summarizedPaths}
}
