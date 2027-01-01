import {execFile} from 'node:child_process'
import {realpath} from 'node:fs/promises'
import {canonical} from '../../sdk/compose_engine.mjs'

export const REF='refs/heads/rollout-config'
const LIMIT=8*1024*1024
const require=(ok,msg)=>{if(!ok)throw Error(msg)}
const plain=x=>x!==null&&typeof x==='object'&&Object.getPrototypeOf(x)===Object.prototype
const encode=x=>{require(plain(x),'expected JSON document object');const b=Buffer.from(canonical(x)+'\n');require(b.length<=LIMIT,'document too large');return b}
const decode=b=>{const text=new TextDecoder('utf-8',{fatal:true}).decode(b),x=JSON.parse(text);require(encode(x).equals(b),'expected canonical JSON document');return x}
// Dedicated trusted local repository only. No inherited Git routing, hooks,
// lazy remote object fetch, network, user worktree or index operations.
const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_')))
Object.assign(env,{LC_ALL:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_NO_REPLACE_OBJECTS:'1',GIT_NO_LAZY_FETCH:'1',GIT_TERMINAL_PROMPT:'0',GIT_AUTHOR_NAME:'Local rollout',GIT_AUTHOR_EMAIL:'rollout@example.invalid',GIT_COMMITTER_NAME:'Local rollout',GIT_COMMITTER_EMAIL:'rollout@example.invalid'})
function git(repo,args,input){
 return new Promise((resolve,reject)=>{
  let inputError
  const p=execFile('git',['-C',repo,'-c','core.hooksPath=/dev/null','-c','commit.gpgSign=false',...args],{env,encoding:'buffer',maxBuffer:LIMIT,timeout:15000},(error,stdout,stderr)=>{
   if(error){error.gitStderr=stderr.toString('utf8').trim();reject(error)}
   else if(inputError)reject(inputError)
   else resolve(stdout)
  })
  p.stdin.on('error',error=>{inputError=error})
  p.stdin.end(input)
 })
}
export async function openGitStore(path){
 const repo=await realpath(path)
 const run=(args,input)=>git(repo,args,input)
 const text=async(args,input)=>(await run(args,input)).toString('utf8').trim()
 require(await text(['rev-parse','--is-bare-repository'])==='true'&&await realpath(await text(['rev-parse','--absolute-git-dir']))===repo,'use a dedicated local bare repository')
 const format=await text(['rev-parse','--show-object-format'])
 require(['sha1','sha256'].includes(format),'unsupported Git object format')
 const width=format==='sha1'?40:64,oidPattern=new RegExp('^[a-f0-9]{'+width+'}$'),zero='0'.repeat(width)
 const oid=x=>{require(typeof x==='string'&&oidPattern.test(x),'invalid Git object identity');return x}
 async function direct(){
  try{await run(['symbolic-ref','--quiet',REF])}catch(error){if(error.code===1)return;throw error}
  throw Error('expected direct application ref, not symbolic ref')
 }
 async function read(){
  await direct()
  const commit=oid(await text(['rev-parse','--verify',REF]))
  require(await text(['cat-file','-t',commit])==='commit','expected commit at application ref')
  const tree=(await run(['ls-tree','-z',commit])).toString('utf8').split('\0')
  require(tree.pop()===''&&tree.length>=1&&tree.length<=2,'unexpected application tree')
  const blobs={}
  for(const entry of tree){
   const m=/^100644 blob ([a-f0-9]+)\t(config\.json|janus\.json)$/.exec(entry)
   require(m&&!Object.hasOwn(blobs,m[2]),'unexpected application tree entry')
   blobs[m[2]]=oid(m[1])
  }
  require(Object.hasOwn(blobs,'config.json'),'missing configuration')
  const state=decode(await run(['cat-file','blob',blobs['config.json']]))
  const meta=Object.hasOwn(blobs,'janus.json')?decode(await run(['cat-file','blob',blobs['janus.json']])):undefined
  return {state,...(meta===undefined?{}:{meta}),commit}
 }
 async function objects(prior,next){
  const entries=[`100644 blob ${oid(await text(['hash-object','-w','--stdin'],encode(next.state)))}\tconfig.json\n`]
  if(Object.hasOwn(next,'meta'))entries.push(`100644 blob ${oid(await text(['hash-object','-w','--stdin'],encode(next.meta)))}\tjanus.json\n`)
  const tree=oid(await text(['mktree'],entries.join('')))
  return oid(await text(['commit-tree',tree,...(prior===zero?[]:['-p',oid(prior)]),'-m','Application rollout configuration and decision journal']))
 }
 async function publish(prior,next){
  await direct()
  const fresh=await objects(prior,next)
  try{await run(['update-ref','--no-deref',REF,fresh,prior]);return true}
  catch(error){
   const m=/^fatal: update_ref failed for ref 'refs\/heads\/rollout-config': cannot lock ref 'refs\/heads\/rollout-config': is at ([a-f0-9]+) but expected ([a-f0-9]+)$/.exec(error.gitStderr??'')
   if(error.code===128&&m&&oidPattern.test(m[1])&&m[1]!==prior&&m[2]===prior)return false
   throw error
  }
 }
 return Object.freeze({repo,ref:REF,read,
  async initialize(state){require(await publish(zero,{state}),'application ref already exists')},
  async commit(prior,next){require(plain(prior)&&plain(next)&&plain(prior.state)&&plain(next.state),'invalid storage snapshot');if(Object.hasOwn(prior,'meta'))require(plain(next.meta)&&next.meta.owner===prior.meta.owner,'cannot remove or change enrolled owner');return publish(oid(prior.commit),next)}
 })
}
