"""Actual separate-process Node compare/approve, Python owner and reversal."""
import asyncio,json,os,subprocess,sys,tempfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'sdk'))
from janus_document import JSONFileStore
from janus_grouped_document import GroupedDocumentStore, AsyncGroupedDocumentStore
from janus_executable_store import ExecutableDocumentStore
from compose_async_document_client import async_compose_document_client
from compose_document_client import ComposeDocumentClient
fixture=ROOT/'qa/grouped-document-fixture'
initial=json.loads((fixture/'initial.json').read_text());alts=json.loads((fixture/'alternatives.json').read_text())
def node(path,mode,owner='',id=''):
    p=subprocess.run(['node',str(fixture/'client.mjs'),str(path),mode,owner,id,sys.executable],check=True,capture_output=True,text=True)
    return json.loads(p.stdout)
def oracle(v):
    totals={k:sum(r['load'] for r in v['routes']if r['truck']==k)for k in initial['fleet']}
    return [sum(totals.values()),sum(abs(totals[k]-v['reservations'][k])for k in totals),sum(max(0,v['reservations'][k]-initial['fleet'][k])for k in totals)]
def state(path):return JSONFileStore(path).read()
async def reversal(path,owner,id,adopt):
    store=AsyncGroupedDocumentStore(ExecutableDocumentStore(sys.executable,[str(fixture/'producer.py'),str(path),'normal']),group='dispatch',fields=['reservations','routes'])
    c=await async_compose_document_client(store,owner=owner)
    try:
        assert await c.recover(id,'adopt','lost')==adopt
        u=await c.undo(id,'reverse','lost');assert u['parent']==adopt['id'] and u['state']['dispatch']=={k:initial[k]for k in ('routes','reservations')}
        assert await c.recover(id,'undo','reverse')==u
        return u
    finally:c.close()
with tempfile.TemporaryDirectory()as d:
    path=Path(d)/'actual-dispatch.json';path.write_text(json.dumps(initial))
    review=node(path,'init');owner=review['owner']
    assert [[q[k]for k in ('served','mismatch','overload')]for q in review['quotes']]==[oracle(initial),*(oracle(x)for x in alts.values())]
    before=state(path);assert before['state']==initial and 'dispatch'not in before['state']
    # Independent cooperating store writer, same revision changed unrelated input.
    raw=JSONFileStore(path);changed={**before['state'],'audit':{'sequence':10,'notes':['do not rewrite']}}
    assert raw.commit(before,dict(state=changed,meta=before['meta'])) is True
    assert node(path,'stale',owner,review['id'])=={'stale':True};assert state(path)['state']==changed
    fresh=node(path,'review',owner);assert fresh['pin']!=review['pin']
    assert node(path,'controls',owner)=={'controls':True}
    assert node(path,'lost',owner,fresh['id'])=={'lost':True}
    committed=state(path);assert committed['state']=={**changed,**alts['steady'],'revision':12}
    receipt=node(path,'recover',owner,fresh['id']);assert receipt['state']['dispatch']==alts['steady']
    reversed=asyncio.run(reversal(path,owner,fresh['id'],receipt))
    final=state(path);assert final['state']=={**changed,'revision':13};assert 'dispatch'not in final['state']
    sync=ComposeDocumentClient(GroupedDocumentStore(JSONFileStore(path),group='dispatch',fields=['routes','reservations']),owner=owner)
    try:assert sync.recover(fresh['id'],'undo','reverse')==reversed
    finally:sync.close()
    assert node(path,'sync',owner)=={'sync':True}
    independent=Path(d)/'independent.json';shutil.copyfile(path,independent)
    assert node(independent,'cas',owner)=={'casConflict':True}
    python_store=GroupedDocumentStore(JSONFileStore(independent),group='dispatch',fields=['routes','reservations'])
    old=python_store.read();raw=JSONFileStore(independent);current=raw.read()
    advanced={**current['state'],'audit':{'sequence':100,'notes':['other independent writer']}}
    assert raw.commit(current,dict(state=advanced,meta=current['meta'])) is True
    assert python_store.commit(old,dict(state={**old['state'],'revision':14},meta=old['meta'])) is False
    assert raw.read()['state']==advanced
    print('actual file CAS; independent score oracle, atomic nonwinner grouped adopt, same-revision unrelated drift refused, lost ACK original receipt, Python reversal, flat state preserved, sync reopen, both runtimes actual stale prior CAS false PASS')
