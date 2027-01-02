"""Cross-runtime existing SQLite JSON document group, external revision and original receipts."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_JSON_DOCUMENTS')=='1':
    from swirlcreative_janus_source.janus_sqlite_json_documents import SQLiteJSONDocumentProjectionStore,AsyncSQLiteJSONDocumentProjectionStore
    from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
    from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from janus_sqlite_json_documents import SQLiteJSONDocumentProjectionStore,AsyncSQLiteJSONDocumentProjectionStore
    from compose_async_document_client import async_compose_document_client
    from compose_document_client import ComposeDocumentClient
F=pathlib.Path(os.environ.get('JANUS_JSON_DOCUMENTS_NODE_FIXTURE',ROOT/'qa/sqlite-json-documents-cross.mjs'))
def node(file,op,owner='',*args,exit=0):
    r=subprocess.run(['node',str(F),str(file),op,owner,*[json.dumps(a,ensure_ascii=False) for a in args]],capture_output=True,text=True,timeout=40)
    assert r.returncode==exit,(r.returncode,r.stderr,r.stdout)
    if exit:assert not r.stdout;return
    return json.loads(r.stdout)
def conn(file):
    d=sqlite3.connect(file,isolation_level=None,timeout=5);d.executescript('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL;');return d
def config():
    def m(table,column):return dict(table=table,keys={'site':'west'},column=column)
    return dict(resource='dispatch',group='change',revision=m('revisions','rev'),documents={'routes':m('policies','routes'),'limits':m('policies','limits')})
BASE={'routes':{'used':8},'limits':{'max':8}}
SAFE={'routes':{'used':4},'limits':{'max':4}}
async def child(file,owner,review):
    d=conn(file);c=await async_compose_document_client(AsyncSQLiteJSONDocumentProjectionStore(d,**config()),owner=owner)
    await c.approve(review,1,'py-lost');os._exit(93)
async def main():
  with tempfile.TemporaryDirectory(prefix='janus-json-documents-cross-') as td:
    file=pathlib.Path(td)/'dispatch.db';d=conn(file)
    d.executescript("""CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;
CREATE TABLE revisions(site TEXT PRIMARY KEY,rev INTEGER NOT NULL) STRICT;
INSERT INTO revisions VALUES('west',0),('east',11);
CREATE TABLE policies(site TEXT PRIMARY KEY,routes TEXT,limits TEXT,note TEXT,CHECK(json_extract(routes,'$.used')=json_extract(limits,'$.max'))) STRICT;
INSERT INTO policies VALUES('west','{ "used": 8.0 }','{ "max":8e0 }','preserve'),('east','{"used":3}','{"max":3}','untouched');""")
    st=SQLiteJSONDocumentProjectionStore(d,**config());original=st.read();other=d.execute("SELECT * FROM policies WHERE site='east'").fetchone()
    assert original==node(file,'snapshot') and original['state']=={'revision':0,'change':BASE}
    owner=node(file,'init')['owner'];assert st.read()==node(file,'snapshot',owner);assert st.read()['projectionIdentity']==original['projectionIdentity']
    s=await async_compose_document_client(AsyncSQLiteJSONDocumentProjectionStore(d,**config()),owner=owner)
    h=node(file,'compare',owner);assert h['winner']==1 and st.read()['projectionIdentity']==original['projectionIdentity']
    sync=ComposeDocumentClient(st,owner=owner)
    try:assert sync.evidence(h['id'])==await s.evidence(h['id'])
    finally:sync.close()
    a=await s.approve(h['id'],1,'py-choice');assert a['state']=={'revision':1,'change':SAFE} and a==node(file,'recover',owner,h['id'],'adopt','py-choice')
    u=node(file,'undo',owner,h['id'],'node-reverse','py-choice');assert u['parent']==a['id'] and u['state']=={'revision':2,'change':BASE}
    assert u==await s.recover(h['id'],'undo','node-reverse')
    h=node(file,'compare',owner);node(file,'lose',owner,h['id'],1,'node-lost',exit=92)
    a=await s.recover(h['id'],'adopt','node-lost');assert a['state']=={'revision':3,'change':SAFE}
    u=await s.undo(h['id'],'py-reverse','node-lost');assert u==node(file,'recover',owner,h['id'],'undo','py-reverse') and u['parent']==a['id'] and u['state']=={'revision':4,'change':BASE}
    h=node(file,'compare',owner)
    lost=subprocess.run([sys.executable,'-B',__file__,'--lose',str(file),owner,h['id']],capture_output=True,timeout=40)
    assert lost.returncode==93 and not lost.stdout,(lost.returncode,lost.stdout,lost.stderr)
    a=node(file,'recover',owner,h['id'],'adopt','py-lost');assert a['state']=={'revision':5,'change':SAFE}
    u=node(file,'undo',owner,h['id'],'node-reverse-again','py-lost');assert u['parent']==a['id'] and u['state']=={'revision':6,'change':BASE}
    assert u==await s.recover(h['id'],'undo','node-reverse-again')
    prior=st.read();d.execute("UPDATE policies SET routes=? WHERE site='west'",('{ "used" : 8 }',))
    assert st.read()['state']==prior['state'] and not st.commit(prior,dict(state=prior['state'],meta=prior['meta']))
    assert st.read()==node(file,'snapshot',owner)
    old=st.read();wrong=copy.deepcopy(config());wrong['group']='different'
    try:SQLiteJSONDocumentProjectionStore(d,**wrong).read()
    except ValueError:pass
    else:raise AssertionError('mapping reopened incorrectly')
    assert st.read()==old
    assert d.execute("SELECT * FROM policies WHERE site='east'").fetchone()==other and d.execute("SELECT note FROM policies WHERE site='west'").fetchone()==('preserve',)
    assert d.execute("SELECT rev FROM revisions WHERE site='east'").fetchone()==(11,)
    s.close();d.close();print('Node/Python existing JSON documents: explicit adopt/recover/reverse both process-loss directions, raw CAS, exact mapping and unrelated state PASS')
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--lose':asyncio.run(child(*sys.argv[2:]))
    else:asyncio.run(main())
