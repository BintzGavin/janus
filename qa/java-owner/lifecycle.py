"""Cross-runtime installed consumers against one real Java-owned snapshot."""
import asyncio,json,pathlib,subprocess,sys,shutil,os
from swirlcreative_janus_source.janus_executable_store import ExecutableDocumentStore
from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
from swirlcreative_janus_source.janus_async_document import CommitUncertain
classes,file=sys.argv[1:];file=pathlib.Path(file);JAVA=shutil.which('java');assert JAVA;os.environ['JANUS_JAVA']=JAVA
script=pathlib.Path(__file__).with_name('client.mjs')
def app(mode):subprocess.run([JAVA,'-cp',classes,'WorkOrders',str(file),mode],check=True,timeout=10)
def node(op,owner='',*args,fail=False):
 r=subprocess.run(['node',str(script),classes,str(file),op,owner,*map(json.dumps,args)],capture_output=True,text=True,timeout=30)
 if fail:
  assert r.returncode and 'uncertain' in r.stderr and not r.stdout,(r.returncode,r.stdout,r.stderr);return
 assert r.returncode==0,(r.returncode,r.stdout,r.stderr)
 return json.loads(r.stdout)
def disk():return json.loads(file.read_text())
def provider(mode='normal'):return ExecutableDocumentStore(JAVA,['-cp',classes,'WorkOrders',str(file),mode],timeout_ms=10000)
async def reject(aw,match,cls=Exception):
 try:await aw
 except cls as e:assert match in str(e),(match,e)
 else:raise AssertionError('accepted '+match)
async def main():
 app('init');initial=disk()['state'];owner=node('init')['owner'];store=provider()
 async def session(mode='normal'):return await async_compose_document_client(provider(mode),owner=owner)
 await reject(async_compose_document_client(store,owner='wrong'),'different document owner')
 review=node('compare',owner);assert review['winner']==1 and disk()['state']==initial
 s=await session();app('edit');changed=disk()['state'];assert changed['revision']==0 and changed['orders'][0]['hours']==5
 await reject(s.approve(review['id'],2,'stale'),'changed');s.close()
 review=node('compare',owner);before=disk()
 s=await session('after')
 await reject(s.approve(review['id'],2,'py-original'),'uncertain',CommitUncertain)
 committed=disk();assert committed['state']['revision']==1 and committed['state']['orders'][1]['assigned']
 assert not committed['state']['orders'][0]['assigned']
 await reject(s.undo(review['id'],'blocked','py-original'),'uncertain')
 receipt=await s.recover(review['id'],'adopt','py-original')
 assert receipt['input']['index']==2 and receipt==node('recover',owner,review['id'],'adopt','py-original')
 await reject(s.recover(review['id'],'adopt','wrong'),'no matching')
 s.close();s=await session()
 undo=node('undo',owner,review['id'],'node-undo','py-original')
 assert undo['parent']==receipt['id'] and await s.recover(review['id'],'undo','node-undo')==undo
 assert disk()['state']=={**changed,'revision':2};s.close()
 review=node('compare',owner);node('lose',owner,review['id'],1,'node-original',fail=True)
 s=await session();receipt2=await s.recover(review['id'],'adopt','node-original')
 assert receipt2['input']['index']==1 and disk()['state']['orders'][0]['assigned']
 undo2=await s.undo(review['id'],'py-undo','node-original')
 assert undo2['parent']==receipt2['id'] and node('recover',owner,review['id'],'undo','py-undo')==undo2
 assert disk()['state']=={**changed,'revision':4};s.close()
 p=await store.read();app('edit');assert not await store.commit(p,{'state':p['state'],'meta':p['meta']})
 assert disk()['state']['revision']==4 and disk()['state']['orders'][0]['hours']==6
 saved=file.read_bytes()
 bad=subprocess.run([JAVA,'-cp',classes,'WorkOrders',str(file),'normal'],input=b'{"op":"read","op":"commit","args":[]}\n',capture_output=True,timeout=10)
 assert bad.returncode and not bad.stdout and file.read_bytes()==saved
 # Two actual Java child writers contend for the very same prior generation.
 race=file.with_name('race.json');subprocess.run([JAVA,'-cp',classes,'WorkOrders',str(race),'init'],check=True)
 both=ExecutableDocumentStore(JAVA,['-cp',classes,'WorkOrders',str(race),'normal'],timeout_ms=10000)
 prior=await both.read();choices=[]
 for i in (0,1):
  state=json.loads(json.dumps(prior['state']));state['revision']=1;state['orders'][i]['assigned']=True
  choices.append({'state':state,'meta':{'winner':i}})
 results=await asyncio.gather(*(both.commit(prior,x) for x in choices))
 assert sorted(results)==[False,True] and json.loads(race.read_text())==choices[results.index(True)]
 print('Java owner real installed Node/Python: compare explicit nonwinner, two cross-runtime lost ACK/original-key recovery and undo, wrong owner/key, same-revision stale/CAS false, malformed no mutation, revision 4 and exact ordinary business state; two competing child CAS one winner PASS')
asyncio.run(main())
