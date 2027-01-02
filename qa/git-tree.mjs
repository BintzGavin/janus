import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {readFileSync as read,writeFileSync as write,mkdtempSync,mkdirSync,rmSync,chmodSync,symlinkSync,existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {asyncDocumentSession,gitTreeProjectionStore,asyncGroupedDocumentStore} from '../sdk/janus_compose.mjs'
const gitEnv=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_')))
Object.assign(gitEnv,{LC_ALL:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_TERMINAL_PROMPT:'0',GIT_AUTHOR_NAME:'Fixture',GIT_AUTHOR_EMAIL:'fixture@example.invalid',GIT_COMMITTER_NAME:'Fixture',GIT_COMMITTER_EMAIL:'fixture@example.invalid'})
const ref='refs/heads/app-config',mapping={ref,revision:'config/revision.json',files:{routes:'config/routes.json',limits:'config/limits.json',capacity:'config/capacity.json'},journal:'.janus/reviews.json'}
const group={group:'allocation',fields:['routes','limits']}
const alternatives=JSON.parse(read(new URL('git-tree-fixture/alternatives.json',import.meta.url)))
const plan={schema:'compose.json/1',write:'allocation',metric:'served',order:'max',maximum:{mismatch:0,overflow:0},drafts:alternatives,
 score:'export default s=>({served:s.allocation.routes.files.reduce((n,r)=>n+(r.pool===null?0:r.requests),0),mismatch:Object.entries(s.allocation.limits).reduce((n,[k,v])=>n+Math.abs(v-s.allocation.routes.files.filter(r=>r.pool===k).reduce((m,r)=>m+r.requests,0)),0),overflow:Object.entries(s.allocation.limits).reduce((n,[k,v])=>n+Math.max(0,v-s.capacity[k]),0)})'}
if(process.argv[2]==='--lost'){
 const [repo,owner,id,index]=process.argv.slice(3),raw=await gitTreeProjectionStore(repo,mapping)
 const c=await asyncDocumentSession(asyncGroupedDocumentStore({read:raw.read,async commit(prior,next){const ok=await raw.commit(prior,next);if(ok===true)process.exit(91);return ok}},group),{owner})
 await c.approve(id,Number(index),'lost');throw Error('expected exit after direct-ref commit')
}
const root=mkdtempSync(join(tmpdir(),'janus-git-tree-')),work=join(root,'ordinary'),repo=join(root,'local.git')
const git=(r,args,{input,env=gitEnv,binary=false}={})=>execFileSync('git',['-C',r,'-c','core.hooksPath=/dev/null','-c','commit.gpgSign=false',...args],{env,input,encoding:binary?null:'utf8',timeout:15000}).toString(binary?'hex':'utf8').trim()
const run=(...a)=>git(repo,a),tip=()=>run('rev-parse',ref),show=p=>run('show',ref+':'+p)
const changed=()=>run('diff-tree','--no-commit-id','--name-only','-r',tip()).split('\n').sort()
function nativeChange(file,content){
 const before=tip(),idx=join(root,'native-index-'+Math.random().toString(16).slice(2)),env={...gitEnv,GIT_INDEX_FILE:idx}
 const g=(a,input)=>git(repo,a,{input,env})
 g(['read-tree',before]);const blob=g(['hash-object','-w','--stdin'],content)
 g(['update-index','--add','--cacheinfo','100644,'+blob+','+file])
 const tree=g(['write-tree']),commit=g(['commit-tree',tree,'-p',before,'-m','Independent app writer'])
 g(['update-ref','--no-deref',ref,commit,before]);rmSync(idx,{force:true});return commit
}
function oracle(a,capacity){
 const used=Object.fromEntries(Object.keys(capacity).map(k=>[k,0]));for(const r of a.routes.files)if(r.pool!==null)used[r.pool]+=r.requests
 return [Object.values(used).reduce((n,v)=>n+v,0),Object.keys(used).reduce((n,k)=>n+Math.abs(a.limits[k]-used[k]),0),Object.keys(used).reduce((n,k)=>n+Math.max(0,a.limits[k]-capacity[k]),0)]
}
let s
try{
 mkdirSync(work);mkdirSync(join(work,'config'));mkdirSync(join(work,'docs'))
 for(const f of ['routes','limits'])write(join(work,'config',f+'.json'),read(new URL('git-tree-fixture/'+f+'.json',import.meta.url)))
 write(join(work,'config/revision.json'),'7\n');write(join(work,'config/capacity.json'),'{\n "A":150, "B":90\n}\n')
 write(join(work,'docs/notes.txt'),'ordinary service notes\n');write(join(work,'run.sh'),'#!/bin/sh\nexit 0\n');chmodSync(join(work,'run.sh'),0o755);symlinkSync('docs/notes.txt',join(work,'notes-link'))
 git(work,['init','--quiet','--template=','--initial-branch=app-config',...(process.argv[2]==='--sha256'?['--object-format=sha256']:[])]);git(work,['add','.']);git(work,['commit','-qm','Existing ordinary config'])
 const workHead=git(work,['rev-parse','HEAD']),workIndex=read(join(work,'.git/index')),workStatus=git(work,['status','--porcelain'])
 // Local-only copy of an existing tree; remove the clone's unused origin.
 git(work,['clone','--quiet','--bare','--no-hardlinks',work,repo]);run('remote','remove','origin')
 const start=tip();run('update-ref','refs/heads/unrelated',start)
 const raw=await gitTreeProjectionStore(repo,mapping),initial=(await raw.read()).state
 assert.equal(initial.revision,7);assert.deepEqual(initial.capacity,{A:150,B:90})
 const executable=run('ls-tree',ref,'run.sh'),link=run('ls-tree',ref,'notes-link'),routeBlob=run('rev-parse',ref+':config/routes.json'),limitBlob=run('rev-parse',ref+':config/limits.json')
 let race=false,knownFalse=0,writerTip
 const wrapped={read:raw.read,async commit(prior,next){if(race){race=false;writerTip=nativeChange('docs/notes.txt','independent documentation update\n')}const ok=await raw.commit(prior,next);if(ok===false)knownFalse++;return ok}}
 s=await asyncDocumentSession(asyncGroupedDocumentStore(wrapped,group),{create:true});const owner=s.owner
 assert.equal(run('rev-parse',ref+':config/routes.json'),routeBlob);assert.equal(run('rev-parse',ref+':config/limits.json'),limitBlob);assert.deepEqual(changed(),['.janus/reviews.json'])
 const r=await s.compare(plan);assert.equal(r.winner,2)
 assert.deepEqual(r.quotes.map(q=>[q.served,q.mismatch,q.overflow]),[oracle({routes:initial.routes,limits:initial.limits},initial.capacity),...Object.values(alternatives).map(v=>oracle(v,initial.capacity))])
 assert.deepEqual(changed(),['.janus/reviews.json'])
 const unrelatedWriter=nativeChange('config/capacity.json','{\n "A":150, "B":95\n}\n')
 await assert.rejects(s.approve(r.id,1,'stale-state'),/changed|recompare/);assert.equal(tip(),unrelatedWriter)
 const fresh=await s.compare(plan);assert.notEqual(fresh.pin,r.pin)
 race=true;await assert.rejects(s.approve(fresh.id,1,'stale-ref'),/document changed/);assert.equal(knownFalse,1);assert.equal(tip(),writerTip)
 await assert.rejects(s.recover(fresh.id,'adopt','stale-ref'),/no matching/);s.close()
 s=await asyncDocumentSession(asyncGroupedDocumentStore(raw,group),{owner})
 const final=await s.compare(plan),before=tip();s.close();s=null
 const child=spawnSync(process.execPath,[fileURLToPath(import.meta.url),'--lost',repo,owner,final.id,'1'],{encoding:'utf8',timeout:30000})
 assert.equal(child.status,91,child.stderr);assert.equal(child.stdout,'')
 assert.equal(run('rev-parse',tip()+'^'),before)
 const expected=['.janus/reviews.json','config/limits.json','config/revision.json','config/routes.json'];assert.deepEqual(changed(),expected)
 const adopted=await raw.read();assert.equal(adopted.state.revision,8);assert.deepEqual(adopted.state.routes,alternatives.cautious.routes);assert.deepEqual(adopted.state.limits,alternatives.cautious.limits);assert.deepEqual(adopted.state.capacity,{A:150,B:95})
 s=await asyncDocumentSession(asyncGroupedDocumentStore(await gitTreeProjectionStore(repo,mapping),group),{owner})
 const receipt=await s.recover(final.id,'adopt','lost');assert.equal(receipt.id,adopted.meta.reviews.find(x=>x.id===final.id).adopt.id)
 const reversed=await s.undo(final.id,'reverse','lost');assert.equal(reversed.parent,receipt.id);assert.deepEqual(changed(),expected)
 const end=await raw.read();assert.deepEqual(end.state,{...initial,capacity:{A:150,B:95},revision:9})
 assert.equal(show('docs/notes.txt'),'independent documentation update');assert.equal(run('ls-tree',ref,'run.sh'),executable);assert.equal(run('ls-tree',ref,'notes-link'),link);assert.equal(run('rev-parse','refs/heads/unrelated'),start)
 assert.equal(run('remote'),'');assert(!existsSync(join(repo,'index')));assert.equal(git(work,['rev-parse','HEAD']),workHead);assert.equal(git(work,['status','--porcelain']),workStatus);assert(read(join(work,'.git/index')).equals(workIndex))
 await assert.rejects((await gitTreeProjectionStore(repo,{...mapping,files:{routes:mapping.files.routes,limits:mapping.files.limits}})).read(),/mapping/)
 await assert.rejects((await gitTreeProjectionStore(repo,{...mapping,files:{routes:'notes-link'}})).read(),/ordinary/)
 await assert.rejects(gitTreeProjectionStore(repo,{...mapping,journal:'config'}),/overlap/)
 const bad=nativeChange('config/routes.json','{\n"files"\n: [], "files": []\n}\n')
 await assert.rejects(raw.read(),/duplicate/);assert.equal(tip(),bad)
 console.log(JSON.stringify({actualGit:true,objectFormat:run('rev-parse','--show-object-format'),ordinaryExistingTree:true,prettyJSONAccepted:true,nativeOracle:true,independentSameRevisionDrift:true,directRefCASFalse:knownFalse,lostAckExit:child.status,originalReceiptRecovered:true,undoParentMatched:true,unrelatedModesRefsWorktreeIndexUnchanged:true,duplicatePrettyJSONRefused:true,commits:Number(run('rev-list','--count',ref))}))
}finally{s?.close();rmSync(root,{recursive:true,force:true})}
