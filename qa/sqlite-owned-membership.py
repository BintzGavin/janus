"""Actual Node/Python scoped owned row replacement with saved decisions."""
import asyncio,copy,json,os,pathlib,sqlite3,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_OWNED_MEMBERSHIP')=='1':
 from swirlcreative_janus_source.janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
else:
 sys.path.insert(0,str(R/'sdk'))
 from janus_sqlite_table_projection import SQLiteTableProjectionStore,AsyncSQLiteTableProjectionStore
 from compose_async_document_client import async_compose_document_client
def config():
    return dict(resource='dispatch-west',revision=dict(table='depots',keyColumn='id',key='west',column='rev'),collections={
        'jobs':dict(table='jobs',scopeColumn='depot',scopeValue='west',keyColumn='id',fields=['id','minutes','label','assigned'],writable=['assigned'],membership='owned'),
        'staff':dict(table='staff',scopeColumn='depot',scopeValue='west',keyColumn='id',fields=['id','capacity'],writable=[])})
def connection(file):
    d=sqlite3.connect(file,timeout=5,isolation_level=None)
    d.execute('PRAGMA foreign_keys=ON');d.execute('PRAGMA synchronous=FULL');return d
def setup(file):
    d=connection(file)
    d.executescript("""PRAGMA journal_mode=WAL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE depots(id TEXT PRIMARY KEY,rev INTEGER);
CREATE TABLE jobs(depot TEXT,id INTEGER,minutes INTEGER NOT NULL CHECK(minutes>0),label TEXT NOT NULL,assigned TEXT,PRIMARY KEY(depot,id)) STRICT, WITHOUT ROWID;
CREATE TABLE staff(depot TEXT,id TEXT,capacity INTEGER,PRIMARY KEY(depot,id));
CREATE TABLE audit(message TEXT);
CREATE TABLE links(depot TEXT,job INTEGER,note TEXT,FOREIGN KEY(depot,job) REFERENCES jobs(depot,id) ON DELETE CASCADE);
INSERT INTO depots VALUES('west',0),('east',0);
INSERT INTO jobs VALUES('west',1,4,'cancelled',NULL),('west',2,9,'retained',NULL),('east',1,99,'outside','other');
INSERT INTO staff VALUES('west','A',30),('east','E',100);""")
    d.close()
def node(file,op,owner,*args,exit=0):
    p=subprocess.run(['node',os.environ.get('JANUS_OWNED_MEMBERSHIP_NODE_FIXTURE',str(R/'qa/sqlite-owned-membership.mjs')),str(file),op,owner,*map(json.dumps,args)],capture_output=True,text=True,timeout=30)
    assert p.returncode==exit,(p.returncode,p.stdout,p.stderr)
    if exit: assert not p.stdout;return
    return json.loads(p.stdout)
def reject(f,phrase):
    try:f()
    except (ValueError,sqlite3.DatabaseError) as e:assert phrase in str(e),(phrase,e)
    else:raise AssertionError('accepted invalid '+phrase)
async def lose(file,owner,rid):
    d=connection(file);base=AsyncSQLiteTableProjectionStore(d,**config())
    class Lost:
        read=base.read
        async def commit(self,p,n):
            committed=await base.commit(p,n)
            if committed:os._exit(91)
            return committed
    s=await async_compose_document_client(Lost(),owner=owner)
    await s.approve(rid,1,'py-lost')
    assert False
async def main():
 with tempfile.TemporaryDirectory() as td:
    file=pathlib.Path(td)/'dispatch.db';setup(file);d=connection(file);st=SQLiteTableProjectionStore(d,**config())
    original=st.read()['state'];assert st.read()==node(file,'snapshot','')
    owner=node(file,'init','')['owner'];assert st.read()==node(file,'snapshot',owner)
    c=config();del c['collections']['jobs']['membership']
    reject(SQLiteTableProjectionStore(d,**c).read,'mapping identity')
    async def open_():return await async_compose_document_client(AsyncSQLiteTableProjectionStore(d,**config()),owner=owner)
    def exact_business(rev,approved):
        want=[('west',2,9,'retained','A'),('west',3,5,'new – café',None)] if approved else [('west',1,4,'cancelled',None),('west',2,9,'retained',None)]
        assert d.execute("SELECT * FROM jobs WHERE depot='west' ORDER BY id").fetchall()==want
        assert d.execute("SELECT * FROM jobs WHERE depot='east'").fetchall()==[('east',1,99,'outside','other')]
        assert d.execute('SELECT * FROM depots ORDER BY id').fetchall()==[('east',0),('west',rev)]
    s=await open_();r=node(file,'compare',owner);assert r['winner']==2
    a=await s.approve(r['id'],1,'deliberate');exact_business(1,True)
    assert a==node(file,'recover',owner,r['id'],'adopt','deliberate')
    u=node(file,'undo',owner,r['id'],'reverse','deliberate');assert u==await s.recover(r['id'],'undo','reverse')
    exact_business(2,False)
    r=node(file,'compare',owner)
    proc=subprocess.run([sys.executable,'-IB' if os.environ.get('JANUS_INSTALLED_OWNED_MEMBERSHIP')=='1' else '-BS',__file__,'--child',str(file),owner,r['id']],capture_output=True,timeout=30)
    assert proc.returncode==91,(proc.returncode,proc.stderr)
    exact_business(3,True)
    a=node(file,'recover',owner,r['id'],'adopt','py-lost');assert a==await s.recover(r['id'],'adopt','py-lost')
    node(file,'undo',owner,r['id'],'reverse-py','py-lost');exact_business(4,False)
    r=node(file,'compare',owner);node(file,'lose',owner,r['id'],1,'node-lost',exit=92);exact_business(5,True)
    a=await s.recover(r['id'],'adopt','node-lost');assert a==node(file,'recover',owner,r['id'],'adopt','node-lost')
    await s.undo(r['id'],'reverse-node','node-lost');exact_business(6,False)
    print('Cross-runtime owned membership: actual delete cancelled + update assigned + insert reservation; exact state and receipt both runtimes, both postcommit process losses and reversal, unrelated tenant unchanged PASS')
    # Independent simultaneous-state drift, same revision.
    r=node(file,'compare',owner);peer=connection(file);peer.execute("UPDATE jobs SET minutes=10 WHERE depot='west' AND id=2")
    try:await s.approve(r['id'],1,'stale')
    except ValueError as e:assert 'changed' in str(e),e
    else:raise AssertionError('stale approval accepted')
    peer.execute("UPDATE jobs SET minutes=9 WHERE depot='west' AND id=2");peer.close()
    # Direct complete-state CAS refuses all invalid writes without touching journal.
    base=st.read()
    def direct(change,phrase):
        n=copy.deepcopy(base['state']);n['revision']+=1;change(n)
        reject(lambda:st.commit(base,dict(state=n,meta=base['meta'])),phrase)
        assert st.read()==base
    direct(lambda n:n['jobs'].append(copy.deepcopy(n['jobs'][0])),'duplicate collection key')
    direct(lambda n:n['jobs'][0].update(label='not writable'),'read-only')
    direct(lambda n:n['jobs'][0].update(depot='east'),'invalid owned membership row')
    direct(lambda n:n['jobs'].append(dict(id=3,minutes=-1,label='bad',assigned=None)),'CHECK constraint')
    direct(lambda n:n['jobs'].reverse(),'mapper did not produce exactly')
    for kind, phrase in [('duplicate','duplicate collection key'),('readonly','read-only'),('scope','invalid owned membership row'),('constraint','CHECK constraint'),('order','mapper did not produce exactly')]:
        assert phrase in node(file,'invalid',owner,kind)['refusal']
        assert st.read()==base
    # Real FK cascade into non-owned rows must rollback delete and journal.
    d.execute("INSERT INTO links VALUES('west',1,'protected')")
    direct(lambda n:n['jobs'].pop(0),'side-effect')
    assert 'side-effect' in node(file,'invalid',owner,'cascade')['refusal'];assert st.read()==base
    assert d.execute('SELECT * FROM links').fetchall()==[('west',1,'protected')]
    d.execute('DELETE FROM links')
    d.execute("CREATE TRIGGER side AFTER DELETE ON jobs BEGIN INSERT INTO audit VALUES('side'); END")
    reject(st.read,'no triggers');node(file,'snapshot',owner,exit=1)
    d.execute('DROP TRIGGER side')
    assert st.read()==base and d.execute('SELECT * FROM audit').fetchall()==[]
    d.execute('PRAGMA foreign_keys=OFF');reject(st.read,'foreign_keys ON');d.execute('PRAGMA foreign_keys=ON')
    assert st.read()==base;exact_business(6,False)
    # Separate actual review: net empty and net growing memberships, with reversal.
    sz=pathlib.Path(td)/'sizes.db';setup(sz);sd=connection(sz);so=node(sz,'init','')['owner']
    ss=await async_compose_document_client(AsyncSQLiteTableProjectionStore(sd,**config()),owner=so)
    sr=node(sz,'compare-size',so)
    await ss.approve(sr['id'],1,'empty')
    assert sd.execute("SELECT count(*) FROM jobs WHERE depot='west'").fetchone()[0]==0
    node(sz,'undo',so,sr['id'],'empty-back','empty')
    assert sd.execute("SELECT count(*) FROM jobs WHERE depot='west'").fetchone()[0]==2
    sr=node(sz,'compare-size',so)
    node(sz,'approve',so,sr['id'],2,'grow')
    assert sd.execute("SELECT count(*) FROM jobs WHERE depot='west'").fetchone()[0]==3
    await ss.undo(sr['id'],'grow-back','grow')
    assert sd.execute("SELECT count(*) FROM jobs WHERE depot='west'").fetchone()[0]==2
    ss.close();sd.close();print('Separate actual empty and growing collections: 2→0→2 and 2→3→2 across runtimes PASS')
    # Same table shape but hidden material omitted / rowid / changed DDL fail closed.
    # A fully projected but ordinary rowid table is still deliberately unsupported.
    d.execute('CREATE TABLE ordinary(depot TEXT,id INTEGER,minutes INTEGER,label TEXT,assigned TEXT,PRIMARY KEY(depot,id)) STRICT')
    bad=config();bad['collections']['jobs']['table']='ordinary'
    reject(lambda:SQLiteTableProjectionStore(d,**bad),'complete STRICT')
    bad=config();bad['collections']['jobs']['fields'].remove('label')
    reject(lambda:SQLiteTableProjectionStore(d,**bad),'complete STRICT')
    # A same-shape DDL replacement (no projected values changed) changes the pinned definition.
    d.execute('PRAGMA foreign_keys=OFF')
    d.executescript("ALTER TABLE jobs RENAME TO jobs_old; CREATE TABLE jobs(depot TEXT,id INTEGER,minutes INTEGER NOT NULL CHECK(minutes>=1),label TEXT NOT NULL,assigned TEXT,PRIMARY KEY(depot,id)) STRICT, WITHOUT ROWID; INSERT INTO jobs SELECT * FROM jobs_old; DROP TABLE jobs_old;")
    d.execute('PRAGMA foreign_keys=ON')
    exact_business(6,False)
    reject(st.read,'definition changed')
    reject(SQLiteTableProjectionStore(d,**config()).read,'mapping identity')
    node(file,'snapshot',owner,exit=1)
    d.execute('ALTER TABLE jobs ADD COLUMN extra TEXT')
    reject(st.read,'complete STRICT');node(file,'snapshot',owner,exit=1)
    print('Same-revision stale refusal, duplicate/readonly/scope/constraint/order/cascade rollback, trigger and schema drift/foreign key guard, complete field enforcement PASS')
if __name__=='__main__':
 if '--child' in sys.argv:asyncio.run(lose(*sys.argv[2:]))
 else:asyncio.run(main())
