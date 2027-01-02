// Trusted dedicated local bare Git repository. Existing ordinary tree, selected
// JSON blobs and journal only. Never touches worktree, index or remotes.
import {execFile} from 'node:child_process'
import {realpath} from 'node:fs/promises'
import {canonical,digest} from './compose_engine.mjs'
import {uniqueJSON,jsonValue} from './janus_storage_frame.mjs'
const LIMIT=8*1024*1024,check=(ok,m)=>{if(!ok)throw Error(m)}
const plain=x=>x!==null&&typeof x==='object'&&Object.getPrototypeOf(x)===Object.prototype
const own=(x,k)=>Object.hasOwn(x,k)
const safePath=s=>typeof s==='string'&&s.length<=512&&s.split('/').every(p=>/^[A-Za-z0-9_.-]+$/.test(p)&&!['.','..','.git'].includes(p.toLowerCase()))
const name=s=>/^[A-Za-z][A-Za-z0-9_]*$/.test(s)&&s!=='revision'
const num=x=>Number.isSafeInteger(x)&&x>=0&&!Object.is(x,-0)
const bytes=x=>{jsonValue(x);const b=Buffer.from(canonical(x)+'\n');check(b.length<=LIMIT,'Git projection JSON exceeds 8 MiB');return b}
function decode(b){
 check(b.length<=LIMIT,'Git projection JSON exceeds 8 MiB')
 const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(b),x=JSON.parse(text)
 uniqueJSON(text);bytes(x);return x
}
const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_')))
Object.assign(env,{LC_ALL:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_NO_REPLACE_OBJECTS:'1',GIT_NO_LAZY_FETCH:'1',GIT_TERMINAL_PROMPT:'0',GIT_AUTHOR_NAME:'Local Janus projection',GIT_AUTHOR_EMAIL:'janus@example.invalid',GIT_COMMITTER_NAME:'Local Janus projection',GIT_COMMITTER_EMAIL:'janus@example.invalid'})
function git(repo,args,input){
 return new Promise((resolve,reject)=>{
  let inputError
  const p=execFile('git',['-C',repo,'-c','core.hooksPath=/dev/null','-c','commit.gpgSign=false',...args],{env,encoding:'buffer',maxBuffer:LIMIT,timeout:15000},(error,stdout,stderr)=>{
   if(error){error.gitStderr=stderr.toString('utf8').trim();reject(error)}
   else if(inputError)reject(inputError)
   else resolve(stdout)
  })
  p.stdin.on('error',error=>{inputError=error});p.stdin.end(input)
 })
}
function splitRows(b){
 const rows=[];let offset=0
 while(offset<b.length){const n=b.indexOf(0,offset);check(n>=0,'malformed Git tree listing');rows.push(b.subarray(offset,n));offset=n+1}
 return rows
}
export async function gitTreeProjectionStore(path,{ref,revision,files,journal}={}){
 check(typeof ref==='string'&&ref.startsWith('refs/heads/')&&ref.length<=256&&plain(files),'expected direct application branch and file mapping')
 const names=Object.keys(files).sort()
 check(names.length>=1&&names.length<=32&&names.every(name),'expected 1–32 mapped JSON fields')
 const fieldPaths=Object.fromEntries(names.map(n=>[n,files[n]])),paths=[revision,journal,...Object.values(fieldPaths)]
 check(paths.every(safePath)&&new Set(paths).size===paths.length&&!paths.some(a=>paths.some(b=>a!==b&&b.startsWith(a+'/'))),'invalid or overlapping Git projection paths')
 const mapping=digest({schema:'janus.git-tree/1',ref,revision,files:fieldPaths,journal})
 const repo=await realpath(path),run=(a,i)=>git(repo,a,i),text=async(a,i)=>(await run(a,i)).toString('utf8').trim()
 check(await text(['rev-parse','--is-bare-repository'])==='true'&&await realpath(await text(['rev-parse','--absolute-git-dir']))===repo,'use a dedicated local bare repository')
 await run(['check-ref-format',ref])
 const format=await text(['rev-parse','--show-object-format']);check(['sha1','sha256'].includes(format),'unsupported Git object format')
 const oidPattern=new RegExp('^[a-f0-9]{'+(format==='sha1'?40:64)+'}$'),oid=x=>{check(typeof x==='string'&&oidPattern.test(x),'invalid Git object identity');return x}
 async function direct(){
  try{await run(['symbolic-ref','--quiet',ref])}catch(e){if(e.code===1)return;throw e}
  throw Error('expected direct application ref, not symbolic ref')
 }
 const exactState=s=>plain(s)&&Object.keys(s).length===names.length+1&&num(s.revision)&&names.every(k=>own(s,k))
 async function treeRows(tree){
  if(tree===null)return []
  return splitRows(await run(['ls-tree','-z',oid(tree)])).map(row=>{
   const i=row.indexOf(9),prefix=row.subarray(0,i).toString('ascii'),m=/^(\d{6}) (blob|tree|commit) ([a-f0-9]+)$/.exec(prefix)
   check(i>0&&m&&row.length>i+1,'malformed Git tree entry')
   return {mode:m[1],type:m[2],oid:oid(m[3]),name:row.subarray(i+1)}
  })
 }
 async function lookup(tree,path){
  const parts=path.split('/')
  for(let i=0;i<parts.length;i++){
   const row=(await treeRows(tree)).find(r=>r.name.equals(Buffer.from(parts[i])))
   if(!row)return null
   if(i===parts.length-1){check(row.mode==='100644'&&row.type==='blob','mapped Git path must be ordinary nonexecutable file: '+path);return row.oid}
   check(row.mode==='040000'&&row.type==='tree','mapped Git path has non-directory parent: '+path);tree=row.oid
  }
 }
 async function blob(tree,path,required){
  const id=await lookup(tree,path)
  check(id!==null||!required,'missing Git projection file: '+path)
  return id===null?null:{id,value:decode(await run(['cat-file','blob',id]))}
 }
 async function snapshot(commit){
  check(await text(['cat-file','-t',oid(commit)])==='commit','expected Git commit')
  const tree=oid(await text(['rev-parse',commit+'^{tree}'])),rev=await blob(tree,revision,true)
  check(num(rev.value),'revision file must contain a safe nonnegative JSON integer')
  const state={revision:rev.value},blobs=new Map([[revision,rev]])
  for(const k of names){const b=await blob(tree,fieldPaths[k],true);Object.defineProperty(state,k,{value:b.value,enumerable:true,writable:true,configurable:true});blobs.set(fieldPaths[k],b)}
  const saved=await blob(tree,journal,false)
  if(saved)check(plain(saved.value)&&Object.keys(saved.value).length===2&&saved.value.mapping===mapping&&plain(saved.value.meta),'different Git projection mapping or journal')
  bytes(state)
  return {pair:{state,...(saved?{meta:saved.value.meta}:{}),commit,mapping},tree,blobs}
 }
 async function read(){
  await direct();const commit=oid(await text(['rev-parse','--verify',ref]))
  return (await snapshot(commit)).pair
 }
 async function replace(tree,parts,at,newBlob){
  const rows=await treeRows(tree),key=Buffer.from(parts[at]),i=rows.findIndex(r=>r.name.equals(key)),old=rows[i]
  let fresh
  if(at===parts.length-1){
   check(!old||old.mode==='100644'&&old.type==='blob','mapped Git path must be ordinary nonexecutable file')
   fresh={mode:'100644',type:'blob',oid:newBlob,name:key}
  }else{
   check(!old||old.mode==='040000'&&old.type==='tree','mapped Git path has non-directory parent')
   fresh={mode:'040000',type:'tree',oid:await replace(old?.oid??null,parts,at+1,newBlob),name:key}
  }
  if(i<0)rows.push(fresh);else rows[i]=fresh
  // Raw names preserve unrelated non-UTF8 names, modes, symlinks and gitlinks.
  const input=Buffer.concat(rows.flatMap(r=>[Buffer.from(r.mode+' '+r.type+' '+r.oid+'\t'),r.name,Buffer.from([0])]))
  check(input.length<=LIMIT,'Git tree update exceeds 8 MiB')
  return oid(await text(['mktree','-z'],input))
 }
 async function commit(prior,next){
  check(plain(prior)&&prior.mapping===mapping&&plain(next)&&exactState(next.state)&&plain(next.meta),'invalid Git projection replacement')
  bytes(next.state);bytes(next.meta);await direct()
  const old=await snapshot(oid(prior.commit))
  check(canonical(old.pair.state)===canonical(prior.state)&&
    own(old.pair,'meta')===own(prior,'meta')&&(!own(prior,'meta')||canonical(old.pair.meta)===canonical(prior.meta)&&next.meta.owner===prior.meta.owner),'invalid Git projection prior or owner')
  const changed=canonical(next.state)!==canonical(old.pair.state)
  check(!changed||next.state.revision===old.pair.state.revision+1,'expected exactly one application revision')
  let tree=old.tree
  for(const [p,value]of [[revision,next.state.revision],...names.map(k=>[fieldPaths[k],next.state[k]]),[journal,{mapping,meta:next.meta}]]){
   // Preserve existing unchanged formatting and blob IDs exactly.
   if(old.blobs.has(p)&&canonical(old.blobs.get(p).value)===canonical(value))continue
   const id=oid(await text(['hash-object','-w','--stdin'],bytes(value)))
   tree=await replace(tree,p.split('/'),0,id)
  }
  const fresh=oid(await text(['commit-tree',tree,'-p',old.pair.commit,'-m','Application JSON projection and decision journal']))
  await direct()
  try{await run(['update-ref','--no-deref',ref,fresh,old.pair.commit]);return true}
  catch(e){
   const pattern=/^fatal: update_ref failed for ref '([^']+)': cannot lock ref '[^']+': is at ([a-f0-9]+) but expected ([a-f0-9]+)$/
   const m=pattern.exec(e.gitStderr??'')
   if(e.code===128&&m&&m[1]===ref&&oidPattern.test(m[2])&&m[2]!==old.pair.commit&&m[3]===old.pair.commit)return false
   throw e
  }
 }
 return Object.freeze({repo,ref,read,commit})
}
