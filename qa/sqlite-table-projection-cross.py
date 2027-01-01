"""Cross-runtime declarative normalized SQLite and explicit saved-decision lifecycle."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_TABLE_PROJECTION')=='1':
    from swirlcreative_janus_source.janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
    from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
    from compose_async_document_client import async_compose_document_client

def config():
    return dict(resource='medialab-1',revision=dict(table='labs',keyColumn='id',key=1,column='rev'),collections={
        'requests':dict(table='requests',scopeColumn='lab',scopeValue=1,keyColumn='id',fields=['id','minutes','priority','assigned','label'],writable=['assigned']),
        'staff':dict(table='staff',scopeColumn='lab',scopeValue=1,keyColumn='id',fields=['id','capacity'],writable=[])})
def db_open(path):
    d=sqlite3.connect(path,timeout=5,isolation_level=None);d.execute('PRAGMA synchronous=FULL');return d
def setup(path):
    with db_open(path) as d:
        d.executescript("""PRAGMA journal_mode=WAL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE labs(id INTEGER PRIMARY KEY,rev INTEGER);
CREATE TABLE requests(lab INTEGER,id INTEGER,minutes INTEGER,priority INTEGER,assigned TEXT,label TEXT,PRIMARY KEY(lab,id));
CREATE TABLE staff(lab INTEGER,id TEXT,capacity INTEGER,PRIMARY KEY(lab,id));
CREATE TABLE audit(message TEXT);
INSERT INTO labs VALUES(1,0),(2,0);
INSERT INTO requests VALUES(1,5,15,2,NULL,'é 😀'),(1,3,8,9,NULL,'source'),(2,3,8,9,'other','untouched');
INSERT INTO staff VALUES(1,'Ada',20),(2,'Other',9);""")
def node(file,op,owner,*args,exit=0):
    f=pathlib.Path(os.environ.get('JANUS_TABLE_PROJECTION_NODE_FIXTURE',ROOT/'qa/sqlite-table-projection-cross.mjs'))
    r=subprocess.run(['node',str(f),str(file),op,owner,*[json.dumps(x) for x in args]],capture_output=True,text=True,timeout=20)
    assert r.returncode==exit,(r.returncode,r.stdout,r.stderr)
    if exit:assert not r.stdout;return
    return json.loads(r.stdout)
def reject(fn,match):
    try:fn()
    except (ValueError,sqlite3.DatabaseError)as e:assert match in str(e),(match,e)
    else:raise AssertionError('expected '+match)
async def child(file,owner,id):
    d=db_open(file);base=AsyncSQLiteTableProjectionStore(d,**config())
    class Lost:
        read=base.read
        async def commit(self,p,n):
            v=await base.commit(p,n)
            if v:os._exit(91)
            return v
    s=await async_compose_document_client(Lost(),owner=owner)
    await s.approve(id,2,'py-lost')
    assert False
async def main():
    with tempfile.TemporaryDirectory()as td:
        file=pathlib.Path(td)/'media.db';setup(file);d=db_open(file);st=SQLiteTableProjectionStore(d,**config())
        p=st.read();assert p==node(file,'snapshot','')
        # Scope/key affinity and readonly mapping cannot be silently rebound.
        c=config();c['revision']['key']=2;c['collections']['requests']['scopeValue']=2;c['collections']['staff']['scopeValue']=2
        wrong=SQLiteTableProjectionStore(d,**c);reject(lambda:wrong.commit(p,{'state':p['state'],'meta':{}}),'mapping identity')
        c=config();c['collections']['requests']['writable'].append('label');wide=SQLiteTableProjectionStore(d,**c)
        reject(lambda:wide.commit(p,{'state':p['state'],'meta':{}}),'mapping identity')
        owner=node(file,'init','')['owner'];assert st.read()==node(file,'snapshot',owner);reject(wrong.read,'mapping identity');reject(wide.read,'mapping identity')
        async def open_():return await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**config()),owner=owner)
        s=await open_();review=node(file,'compare',owner);assert review['winner']==1
        a=await s.approve(review['id'],2,'nonwinner');assert a['state']['requests'][1]['assigned']=='Ada' and a['state']['requests'][0]['assigned'] is None
        assert a==node(file,'recover',owner,review['id'],'adopt','nonwinner')
        u=node(file,'undo',owner,review['id'],'node-undo','nonwinner');assert u==await s.recover(review['id'],'undo','node-undo')
        # Native process death after committed Python action, Node recovery/reversal.
        r=node(file,'compare',owner)
        child_p=subprocess.run([sys.executable,'-IB' if os.environ.get('JANUS_INSTALLED_TABLE_PROJECTION')=='1' else '-BS',__file__,'--child',str(file),owner,r['id']],capture_output=True,timeout=20,env=os.environ)
        assert child_p.returncode==91,(child_p.returncode,child_p.stderr)
        a=node(file,'recover',owner,r['id'],'adopt','py-lost');assert a==await s.recover(r['id'],'adopt','py-lost')
        await s.undo(r['id'],'py-reverse','py-lost')
        r=node(file,'compare',owner);node(file,'lose',owner,r['id'],1,'node-lost',exit=92)
        a=await s.recover(r['id'],'adopt','node-lost');assert a['state']['requests'][0]['assigned']=='Ada'
        await s.undo(r['id'],'reverse-node','node-lost')
        # Same-revision edit leaves actual review prepared.
        r=node(file,'compare',owner);d.execute("UPDATE requests SET minutes=9 WHERE lab=1 AND id=3")
        try:await s.approve(r['id'],1,'stale')
        except ValueError as e:assert 'changed' in str(e)
        else:raise AssertionError('accepted stale approval')
        # Real trigger side-write rollback, no definitive ACK, rows/journal unchanged.
        r=node(file,'compare',owner);before=st.read();d.execute("CREATE TRIGGER side AFTER UPDATE OF assigned ON requests BEGIN INSERT INTO audit VALUES('side'); END")
        try:await s.approve(r['id'],1,'trigger')
        except RuntimeError as e:assert 'uncertain' in str(e)
        else:raise AssertionError('accepted side-effect row')
        assert st.read()==before and d.execute('SELECT count(*) FROM audit').fetchone()[0]==0
        s.close();d.execute('DROP TRIGGER side')
        assert d.execute("SELECT assigned,label FROM requests WHERE lab=2").fetchone()==('other','untouched')
        assert d.execute("SELECT rev FROM labs WHERE id=2").fetchone()==(0,)
        # Configuration snapshot and ordering identity; fields order immaterial.
        c=config();same=SQLiteTableProjectionStore(d,**c);c['collections']['requests']['fields'].reverse();c['collections']['requests']['writable'].append('label')
        assert same.read()==st.read()
        c=config();c['collections']['requests']['fields'].reverse();assert SQLiteTableProjectionStore(d,**c).read()==st.read()
        c=config();c['collections']=dict(reversed(list(c['collections'].items())));reject(SQLiteTableProjectionStore(d,**c).read,'mapping identity')
        c=config();c['collections']['requests']['fields'].append('missing');reject(lambda:SQLiteTableProjectionStore(d,**c),'invalid projection columns')
        c=config();c['collections']['requests']['scopeValue']='1';reject(SQLiteTableProjectionStore(d,**c).read,'invalid projected row')
        # Native direct snapshot CAS: independent write without a revision bump.
        prior=st.read();peer=db_open(file);peer.execute("UPDATE requests SET minutes=10 WHERE lab=1 AND id=3")
        assert st.commit(prior,{'state':prior['state'],'meta':prior['meta']}) is False
        peer.close()
        # Nonportable values and malformed stored binding must refuse reads, not normalize.
        before=st.read();body=before['journal'];damaged=json.loads(body);damaged['tableProjection']['fingerprint']='0'*64
        d.execute("UPDATE janus_projection_journal SET body=? WHERE resource='medialab-1'",(json.dumps(damaged),))
        reject(st.read,'mapping identity');d.execute("UPDATE janus_projection_journal SET body=? WHERE resource='medialab-1'",(body,))
        for unsupported in (2**53,1.5,b'bytes'):
            d.execute("UPDATE requests SET minutes=? WHERE lab=1 AND id=3",(unsupported,))
            reject(st.read,'invalid projected row')
        d.execute("UPDATE requests SET minutes=10 WHERE lab=1 AND id=3")
        assert st.read()==node(file,'snapshot',owner)
        print('Native Node/Python matching binding/state/journal, deliberate nonwinner, both process exits after COMMIT, original-key recovery and undo, stale/trigger rollback, wrong mapping/affinity and unrelated tenant PASS')
        print('Direct same-revision CAS false, tampered binding refusal, unsafe integer/REAL/BLOB refusal PASS')
        # REAL affinity retains integral values as SQLite REAL. Node's
        # DatabaseSync exposes 12.0 as Number(12); Python rejects REAL even
        # when mathematically integral, so use INTEGER for portable mapping.
        real=pathlib.Path(td)/'real.db';setup(real)
        rd=db_open(real)
        rd.executescript("""ALTER TABLE requests RENAME TO requests_old;
CREATE TABLE requests(lab INTEGER,id INTEGER,minutes REAL,priority INTEGER,assigned TEXT,label TEXT,PRIMARY KEY(lab,id));
INSERT INTO requests SELECT * FROM requests_old;DROP TABLE requests_old;
UPDATE requests SET minutes=12.0 WHERE lab=1 AND id=3;""")
        c=config();c['collections']['requests']['writable'].append('minutes')
        rs=SQLiteTableProjectionStore(rd,**c)
        assert rd.execute('SELECT typeof(minutes),minutes FROM requests WHERE lab=1 AND id=3').fetchone()==('real',12.0)
        reject(rs.read,'invalid projected row')
        assert node(real,'real-roundtrip','')=={'before':12,'after':13,'sql':'real'}
        assert rd.execute('SELECT typeof(minutes),minutes FROM requests WHERE lab=1 AND id=3').fetchone()==('real',13.0)
        reject(rs.read,'invalid projected row')
        rd.close()
        print('Integral SQLite REAL: existing Node reads 12.0 as 12 and commits 13.0; Python refuses both, portable INTEGER storage required PASS')
if __name__=='__main__':
    if '--child' in sys.argv:asyncio.run(child(*sys.argv[2:]))
    else:asyncio.run(main())
