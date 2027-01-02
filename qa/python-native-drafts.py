"""Native Python application-scored drafts, same owner and real SQLite receipts."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_NATIVE_DRAFTS')=='1':
    from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient
    from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
    from swirlcreative_janus_source.janus_sqlite_json_column import SQLiteJSONColumnStore
    from swirlcreative_janus_source.janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from compose_document_client import ComposeDocumentClient
    from compose_async_document_client import async_compose_document_client
    from janus_sqlite_json_column import SQLiteJSONColumnStore
    from janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
PEER=pathlib.Path(os.environ.get('JANUS_NATIVE_DRAFTS_NODE_FIXTURE',ROOT/'qa/python-native-drafts-peer.mjs'))
def conn(file):
    d=sqlite3.connect(file,isolation_level=None,timeout=5)
    d.executescript('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL;')
    return d
CFG=dict(resource='west',table='jobs',keys={'id':'west'},column='body')
def node(file,mode,owner,id,exit=0):
    r=subprocess.run(['node',str(PEER),str(file),mode,owner,id],capture_output=True,text=True,timeout=40)
    assert r.returncode==exit,(r.returncode,r.stdout,r.stderr)
    if exit:assert not r.stdout;return
    return json.loads(r.stdout)
def propose(state):
    rows=state['schedule']
    def draft(ids):return [{**r,'assigned':r['id']in ids} for r in rows]
    return {'partial':draft(['B']),'best':draft(['A','B']),'invalid':draft(['A','C'])}
def score(state):
    selected=[r for r in state['schedule'] if r['assigned']]
    return dict(coverage=sum(r['minutes'] for r in selected if r['skilled']),invalid=sum(not r['skilled'] for r in selected),count=len(selected))
OPTS=dict(metric='coverage',maximum={'invalid':0},policy_id='dispatch/v1')
def child(file,owner,id):
    d=conn(file);c=ComposeDocumentClient(SQLiteJSONColumnStore(d,**CFG),owner=owner)
    c.approve(id,1,'py-lost');os._exit(92)
def service():
  with tempfile.TemporaryDirectory(prefix='janus-native-drafts-') as td:
    file=pathlib.Path(td)/'service.db';d=conn(file)
    d.executescript("""CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;
CREATE TABLE jobs(id TEXT PRIMARY KEY,body TEXT NOT NULL,title TEXT) STRICT;
INSERT INTO jobs VALUES('west','{"revision":0,"schedule":[{"id":"A","minutes":60,"skilled":true,"assigned":false},{"id":"B","minutes":40,"skilled":true,"assigned":false},{"id":"C","minutes":80,"skilled":false,"assigned":false}]}','keep'),('east','{"revision":8,"schedule":[]}','other');""")
    st=SQLiteJSONColumnStore(d,**CFG);c=ComposeDocumentClient(st,create=True);owner=c.owner;calls=[0,0]
    def p(s):calls[0]+=1;return propose(s)
    def q(s):calls[1]+=1;return score(s)
    h=c.compare_drafts('schedule',p,q,**OPTS)
    assert h['winner']==2 and calls==[1,4] and h['evidenceKind']=='compose.native-python-drafts/1'
    b=c.evidence(h['id']);assert [v['metrics']['coverage'] for v in b['variants']]==[0,40,100,60] and [v['eligible']for v in b['variants']]==[False,True,True,False]
    assert st.read()['state']['revision']==0
    a=c.approve(h['id'],1,'nonwinner');assert a['state']['schedule'][1]['assigned'] and not a['state']['schedule'][0]['assigned']
    assert a==c.recover(h['id'],'adopt','nonwinner');u=c.undo(h['id'],'reverse','nonwinner');assert u['parent']==a['id'] and c.recover(h['id'],'undo','reverse')==u and calls==[1,4]
    def changing(s):
        d.execute("UPDATE jobs SET body=? WHERE id='west'",(json.dumps(s,indent=2),))
        return p(s)
    pre=st.read()
    try:c.compare_drafts('schedule',changing,q,**OPTS)
    except ValueError as e:assert 'document changed' in str(e)
    else:raise AssertionError('stale opaque prior accepted')
    assert st.read()['journal']==pre['journal'] and st.read()['state']==pre['state']
    # Invalid native metrics or callbacks must not publish a partial review.
    before=st.read()
    for invalid in [lambda s:{'coverage':1.25,'invalid':0},lambda s:{'coverage':True,'invalid':0},lambda s:{'coverage':1,'invalid':0,'eligible':1}]:
        try:c.compare_drafts('schedule',p,invalid,**OPTS)
        except ValueError:pass
        else:raise AssertionError('invalid metrics accepted')
        assert st.read()==before
    h=c.compare_drafts('schedule',p,q,**OPTS);assert node(file,'inspect',owner,h['id'])['pin']==h['pin']
    node(file,'lose',owner,h['id'],exit=91)
    a=c.recover(h['id'],'adopt','node-lost');assert a['state']['revision']==3 and sum(r['assigned']for r in a['state']['schedule'])==2
    u=c.undo(h['id'],'py-reverse','node-lost');assert u['parent']==a['id'] and u['state']['revision']==4
    h=c.compare_drafts('schedule',p,q,**OPTS)
    lost=subprocess.run([sys.executable,'-B',__file__,'--lose',str(file),owner,h['id']],capture_output=True,timeout=40)
    assert lost.returncode==92 and not lost.stdout,(lost.returncode,lost.stdout,lost.stderr)
    peer=node(file,'reverse',owner,h['id']);assert peer['a']['state']['revision']==5 and peer['u']['state']['revision']==6
    assert c.recover(h['id'],'undo','node-reverse')==peer['u']
    assert node(file,'js',owner,h['id'])['pass']
    assert d.execute("SELECT title FROM jobs WHERE id='west'").fetchone()==('keep',) and d.execute("SELECT body,title FROM jobs WHERE id='east'").fetchone()==('{"revision":8,"schedule":[]}','other')
    c.close();d.close();print('native Python dispatch: exact score calls and exclusion, raw stale, Node inspect/frontier/preview, reciprocal lost ACK/recovery/reverse, later JS replay PASS')
async def inventory():
 d=conn(':memory:')
 d.executescript("""CREATE TABLE revisions(id TEXT PRIMARY KEY,rev INTEGER NOT NULL) STRICT;INSERT INTO revisions VALUES('r',0);
CREATE TABLE inventory(site TEXT,sku TEXT,qty INTEGER,needed INTEGER,PRIMARY KEY(site,sku)) STRICT,WITHOUT ROWID;
INSERT INTO inventory VALUES('west','A',10,5),('west','B',2,5),('east','A',30,0);
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;""")
 cfg=dict(resource='inventory',revision=dict(table='revisions',keyColumn='id',key='r',column='rev'),collections=dict(stock=dict(table='inventory',scopeColumn='site',scopeValue='west',keyColumn='sku',fields=['sku','qty','needed'],writable=['qty'])))
 st=AsyncSQLiteTableProjectionStore(d,**cfg);c=await async_compose_document_client(st,create=True);calls=[0,0]
 def p(s):
    calls[0]+=1;rows=s['stock']
    return {'small':[{**x,'qty':x['qty']+(-1 if x['sku']=='A' else 1)}for x in rows],'optimal':[{**x,'qty':x['qty']+(-3 if x['sku']=='A' else 3)}for x in rows],'unsafe':[{**x,'qty':-1 if x['sku']=='A' else 13}for x in rows]}
 def score(s):
    calls[1]+=1;rows=s['stock'];return dict(short=sum(max(0,r['needed']-r['qty'])for r in rows),invalid=sum(r['qty']<0 for r in rows)+abs(sum(r['qty']for r in rows)-12))
 r=await c.compare_drafts('stock',p,score,metric='short',order='min',maximum={'invalid':0},policy_id='stock/v2')
 assert r['winner']==2 and calls==[1,4] and (await st.read())['state']['revision']==0
 a=await c.approve(r['id'],2,'choose');assert a['state']['stock'][1]['qty']==5 and await c.recover(r['id'],'adopt','choose')==a
 u=await c.undo(r['id'],'reverse','choose');assert u['parent']==a['id'] and await c.recover(r['id'],'undo','reverse')==u
 assert calls==[1,4] and d.execute("SELECT qty FROM inventory WHERE site='east'").fetchone()==(30,)
 c.close();d.close();print('native async Python normalized stock compare/adopt/recover/undo PASS')
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='--lose':child(*sys.argv[2:])
 else:service();asyncio.run(inventory())
