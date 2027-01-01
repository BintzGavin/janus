import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {pathToFileURL,fileURLToPath} from 'node:url'
const rootPath=fileURLToPath(new URL('..',import.meta.url))
const {openGitStore,REF}=await import(pathToFileURL(join(rootPath,'examples/git-rollout/store.mjs')))
const {asyncDocumentSession}=await import(pathToFileURL(join(rootPath,'sdk/janus_compose.mjs')))
const tmp=mkdtempSync(join(tmpdir(),'janus-git-independent-review-'))
const repo=join(tmp,'config.git')
const env={...Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_'))),GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_TERMINAL_PROMPT:'0',GIT_AUTHOR_NAME:'Independent review',GIT_AUTHOR_EMAIL:'review@example.invalid',GIT_COMMITTER_NAME:'Independent review',GIT_COMMITTER_EMAIL:'review@example.invalid'}
const git=(args,input)=>execFileSync('git',['-C',repo,...args],{encoding:'utf8',input,env,timeout:10000}).trim()
const tip=()=>git(['rev-parse','--verify',REF])
const state=()=>JSON.parse(git(['show',REF+':config.json']))
const journal=()=>JSON.parse(git(['show',REF+':janus.json']))
let s
try{
 execFileSync('git',['init','--bare','--quiet','--template=','--object-format=sha256',repo],{timeout:10000,env})
 assert.equal(git(['rev-parse','--show-object-format']),'sha256')
 const store=await openGitStore(repo),other=await openGitStore(repo)
 const initial={revision:0,quota:4,region:'north'}
 await store.initialize(initial)
 assert.match(tip(),/^[0-9a-f]{64}$/)
 s=await asyncDocumentSession(store,{create:true})
 const owner=s.owner,enrolled=tip()
 await assert.rejects(asyncDocumentSession(store,{owner:'wrong-owner'}),/different owner/)
 assert.equal(tip(),enrolled);assert.equal(journal().owner,owner)
 const plan={schema:'compose.json/1',write:'quota',metric:'throughput',order:'max',score:'export default s=>({throughput:s.quota})',policies:{small:'export default s=>s.quota+1',large:'export default s=>s.quota+2'}}
 const review=await s.compare(plan)
 assert.deepEqual(state(),initial)
 // Exact stale old commit from prior snapshot, independently committed other value.
 const old=await store.read()
 assert.equal(await other.commit(old,{state:{...old.state,region:'south'},meta:old.meta}),true)
 const writerTip=tip(),written=await other.read()
 assert.equal(await store.commit(old,{state:{...old.state,quota:999},meta:old.meta}),false)
 assert.equal(tip(),writerTip);assert.deepEqual(await store.read(),written)
 await assert.rejects(s.approve(review.id,1,'stale'),/state changed|review changed|recompare|document changed/)
 await assert.rejects(s.recover(review.id,'adopt','stale'),/no matching confirmed receipt/)
 assert.equal(tip(),writerTip)
 const fresh=await s.compare(plan)
 const ad=await s.approve(fresh.id,1,'choice')
 assert.deepEqual(ad.state,{...initial,region:'south',revision:1,quota:5})
 assert.deepEqual(ad,journal().reviews.find(r=>r.id===fresh.id).adopt)
 const un=await s.undo(fresh.id,'revert','choice')
 assert.equal(un.parent,ad.id)
 assert.deepEqual(un.state,{...initial,region:'south',revision:2})
 const final=tip();s.close();s=undefined
 s=await asyncDocumentSession(await openGitStore(repo),{owner})
 assert.deepEqual(await s.recover(fresh.id,'adopt','choice'),ad)
 assert.deepEqual(await s.recover(fresh.id,'undo','revert'),un)
 assert.equal(tip(),final);s.close();s=undefined
 console.log(JSON.stringify({sha256Lifecycle:'PASS',owner,review:fresh.id,adoption:ad.id,reversal:un.id,commit:final,staleCAS:'false no ref/tree mutation',wrongOwner:'ref unchanged'}))
 // Existing symbolic ref must not resolve through other branch or publish.
 git(['update-ref','refs/heads/other',final])
 git(['symbolic-ref',REF,'refs/heads/other'])
 await assert.rejects(store.read(),/direct application ref/)
 await assert.rejects(store.commit(written,{state:written.state,meta:written.meta}),/direct application ref/)
 await assert.rejects(store.initialize(initial),/direct application ref/)
 assert.equal(git(['symbolic-ref',REF]),'refs/heads/other')
 assert.equal(git(['rev-parse','refs/heads/other']),final)
 git(['update-ref','--no-deref','-d',REF])
 git(['update-ref',REF,final])
 console.log(JSON.stringify({symbolicRef:'PASS existing alias refused, unrelated branch unchanged'}))
 // Actual maliciously/wrongly structured commit tree, no auto repair.
 const config=git(['rev-parse',final+':config.json']),meta=git(['rev-parse',final+':janus.json'])
 const extra=git(['hash-object','-w','--stdin'],'not part of application\n')
 const tree=git(['mktree'],['100644 blob '+config+'\tconfig.json','100644 blob '+meta+'\tjanus.json','100644 blob '+extra+'\tunexpected.txt',''].join('\n'))
 const bad=git(['commit-tree',tree,'-p',final,'-m','extra entry'])
 git(['update-ref',REF,bad,final])
 await assert.rejects(store.read(),/unexpected application tree/)
 await assert.rejects(asyncDocumentSession(store,{owner}),/unexpected application tree/)
 assert.equal(tip(),bad)
 const noncanonical=git(['hash-object','-w','--stdin'],'{"revision":2,"quota":4,"region":"south"}\n')
 const tree2=git(['mktree'],['100644 blob '+noncanonical+'\tconfig.json','100644 blob '+meta+'\tjanus.json',''].join('\n'))
 const bad2=git(['commit-tree',tree2,'-p',bad,'-m','noncanonical'])
 git(['update-ref',REF,bad2,bad])
 await assert.rejects(store.read(),/expected canonical JSON document/)
 assert.equal(tip(),bad2);assert.equal(git(['rev-parse','refs/heads/other']),final)
 console.log(JSON.stringify({invalidTree:'PASS extra entry rejected',noncanonical:'PASS rejected, no ref repair or side effects'}))
}finally{s?.close();rmSync(tmp,{recursive:true,force:true})}
