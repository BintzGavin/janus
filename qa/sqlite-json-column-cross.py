"""Cross-runtime JSON column parity: exact existing Node application fixture."""
import asyncio,copy,hashlib,json,os,pathlib,sqlite3,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_JSON_COLUMN')=='1':
    from swirlcreative_janus_source.janus_sqlite_json_column import SQLiteJSONColumnStore,AsyncSQLiteJSONColumnStore
    from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
    from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from janus_sqlite_json_column import SQLiteJSONColumnStore,AsyncSQLiteJSONColumnStore
    from compose_async_document_client import async_compose_document_client
    from compose_document_client import ComposeDocumentClient
F=pathlib.Path(os.environ.get('JANUS_JSON_COLUMN_NODE_FIXTURE',ROOT/'qa/sqlite-json-column-cross.mjs'))
def node(name,path,op,owner='',*args,exit=0):
    r=subprocess.run(['node',str(F),name,str(path),op,owner,*[json.dumps(a,ensure_ascii=False) for a in args]],capture_output=True,text=True,timeout=30)
    assert r.returncode==exit,(r.returncode,r.stderr,r.stdout)
    if exit:assert not r.stdout;return
    return json.loads(r.stdout)
def open_db(path):
    d=sqlite3.connect(path,isolation_level=None,timeout=5);d.execute('PRAGMA synchronous=FULL');return d
def config(x):return dict(resource=x['name']+'-west',table=x['table'],column=x['column'],keys=x['keys'])
def quoted(s):return '"'+s+'"'
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def reject(fn,fragment):
    try:fn()
    except (ValueError,sqlite3.DatabaseError) as e:assert fragment in str(e),(fragment,e)
    else:raise AssertionError('expected '+fragment)
async def main():
  cases=node('','-','fixture');frozen={'project':'eed31087735c230e0d1194f1bc1e6d185f39f2aea132c04e4598a1bc1fe311f1','facility':'734514e08a481cb2b762981733fc9779ce21530c948094b5c60c8312ec8e9efa'}
  with tempfile.TemporaryDirectory() as td:
    for x in cases:
        name=x['name'];file=pathlib.Path(td)/(name+'.db');d=open_db(file)
        initial=x['initial'];chosen={**initial,'revision':1,'work':x['chosen']}
        assert hashlib.sha256(compact(dict(initial=initial,chosen=chosen)).encode()).hexdigest()==frozen[name]
        d.executescript(x['schema']+'CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;')
        cols=list(x['keys']);vals=tuple(x['keys'].values());others=tuple(x['other'][c] for c in cols)
        table=quoted(x['table']);column=quoted(x['column']);where=' AND '.join(quoted(k)+'=?' for k in cols)
        pretty=json.dumps(initial,ensure_ascii=False,indent=2)+'\n'
        insert='INSERT INTO '+table+'('+','.join(quoted(c) for c in [*cols,x['column'],'title'])+') VALUES('+','.join('?' for _ in range(len(cols)+2))+')'
        d.execute(insert,(*vals,pretty,x['context']));d.execute(insert,(*others,pretty,'other tenant'))
        opts=config(x);st=SQLiteJSONColumnStore(d,**opts);p=st.read();assert p==node(name,file,'snapshot')
        wrong=SQLiteJSONColumnStore(d,**{**opts,'keys':x['other']})
        reject(lambda:wrong.commit(p,dict(state=initial,meta={})),'mapping identity')
        owner=node(name,file,'init')['owner'];assert st.read()==node(name,file,'snapshot',owner)
        reject(wrong.read,'mapping identity')
        s=await async_compose_document_client(AsyncSQLiteJSONColumnStore(d,**opts),owner=owner)
        r=node(name,file,'compare',owner);assert st.read()['projectionIdentity']==pretty
        sync=ComposeDocumentClient(st,owner=owner)
        try:assert sync.evidence(r['id'])==await s.evidence(r['id'])
        finally:sync.close()
        a=await s.approve(r['id'],1,'py-choice');assert a['state']==chosen and a==node(name,file,'recover',owner,r['id'],'adopt','py-choice')
        u=node(name,file,'undo',owner,r['id'],'node-reverse','py-choice');assert u['parent']==a['id'] and u['state']=={**initial,'revision':2}
        assert u==await s.recover(r['id'],'undo','node-reverse')
        r=node(name,file,'compare',owner)
        node(name,file,'lose',owner,r['id'],1,'node-lost',exit=92)
        a=await s.recover(r['id'],'adopt','node-lost');assert a['state']=={**chosen,'revision':3}
        u=await s.undo(r['id'],'py-reverse','node-lost');assert u==node(name,file,'recover',owner,r['id'],'undo','py-reverse')
        assert u['parent']==a['id'] and u['state']=={**initial,'revision':4}
        # Reverse direction: Python process exits after successful SQL commit, before reply.
        r=node(name,file,'compare',owner)
        lost=subprocess.run([sys.executable,'-B',__file__,'--lose',name,str(file),owner,r['id']],capture_output=True,timeout=30)
        assert lost.returncode==93 and not lost.stdout,(lost.returncode,lost.stdout,lost.stderr)
        a=node(name,file,'recover',owner,r['id'],'adopt','py-lost');assert a['state']=={**chosen,'revision':5}
        u=node(name,file,'undo',owner,r['id'],'node-reverse-again','py-lost');assert u['parent']==a['id'] and u['state']=={**initial,'revision':6}
        assert u==await s.recover(r['id'],'undo','node-reverse-again')
        prior=st.read();d.execute('UPDATE '+table+' SET '+column+'=? WHERE '+where,(compact(prior['state'])+' ',*vals))
        assert st.commit(prior,dict(state=prior['state'],meta=prior['meta'])) is False
        assert d.execute('SELECT '+column+',title FROM '+table+' WHERE '+where,others).fetchone()==(pretty,'other tenant')
        assert d.execute('SELECT title FROM '+table+' WHERE '+where,vals).fetchone()==(x['context'],)
        assert st.read()==node(name,file,'snapshot',owner)
        raw=st.read()['projectionIdentity']
        for bad,fragment in [('{"revision":0,"revision":1}','duplicate'),('{"revision":-0}','invalid'),('{"revision":1.5}','invalid'),('{"revision":9007199254740992}','invalid')]:
            d.execute('UPDATE '+table+' SET '+column+'=? WHERE '+where,(bad,*vals))
            reject(st.read,fragment)
        d.execute('UPDATE '+table+' SET '+column+'=? WHERE '+where,(raw,*vals))
        s.close();d.close();print(name,'Node prepare / Python adopt / Node undo, Node lost ACK / Python recover + undo; mapping/bytes PASS')
async def lost_child():
    name,file,owner,review=sys.argv[2:]
    x=next(x for x in node('','-','fixture') if x['name']==name);db=open_db(file)
    s=await async_compose_document_client(AsyncSQLiteJSONColumnStore(db,**config(x)),owner=owner)
    await s.approve(review,1,'py-lost')
    os._exit(93)
def key_controls():
    d=sqlite3.connect(':memory:',isolation_level=None)
    d.executescript('CREATE TABLE typed(k ANY PRIMARY KEY,body TEXT) STRICT; INSERT INTO typed VALUES(7,\'{"revision":0}\'); CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;')
    st=SQLiteJSONColumnStore(d,resource='typed',table='typed',keys={'k':7},column='body');prior=st.read();d.execute('UPDATE typed SET k=7.0')
    reject(lambda:st.commit(prior,dict(state={'revision':1},meta={'owner':'x'})),'typed JSON column row')
    assert d.execute('SELECT typeof(k),body FROM typed').fetchone()==('real','{"revision":0}') and d.execute('SELECT count(*) FROM janus_projection_journal').fetchone()==(0,)
    d.executescript('CREATE TABLE real_key(k REAL PRIMARY KEY,body TEXT);INSERT INTO real_key VALUES(7,\'{"revision":0}\');')
    reject(SQLiteJSONColumnStore(d,resource='r',table='real_key',keys={'k':7},column='body').read,'typed JSON column row')
    d.close();print('INTEGER→REAL mapped key drift and REAL affinity refused')
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--lose':asyncio.run(lost_child())
    else:asyncio.run(main());key_controls()
