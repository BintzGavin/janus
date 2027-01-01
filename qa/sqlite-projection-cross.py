"""Native Python normalized relational projection, cross-runtime receipt control."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_PROJECTION')=='1':
    from swirlcreative_janus_source.janus_sqlite_projection import SQLiteProjectionStore, AsyncSQLiteProjectionStore
    from swirlcreative_janus_source.janus_async_document import async_document_provider,CommitUncertain
    from swirlcreative_janus_source.janus_document import document_provider
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from janus_sqlite_projection import SQLiteProjectionStore,AsyncSQLiteProjectionStore
    from janus_async_document import async_document_provider,CommitUncertain
    from janus_document import document_provider

RESOURCE='atelier'
CONTRACT='repair.dispatch/1'
CHOICES=[dict(job='screen'),dict(job='motor'),dict(job='rebuild')]

def connect(path):
    db=sqlite3.connect(path,timeout=5)
    db.execute('PRAGMA synchronous=FULL')
    return db

def read_state(db):
    rev,cap,note=db.execute('SELECT revision,capacity,note FROM teams WHERE id=?',(RESOURCE,)).fetchone()
    jobs=[dict(id=id,hours=hours,urgency=urgency,scheduled=bool(scheduled)) for id,hours,urgency,scheduled in
          db.execute('SELECT id,hours,urgency,scheduled FROM repairs WHERE team=? ORDER BY id COLLATE BINARY',(RESOURCE,))]
    return dict(revision=rev,capacity=cap,note=note,jobs=jobs)

def mapper(db,next,prior,fail=False):
    assert [{k:v for k,v in j.items() if k!='scheduled'} for j in next['jobs']]==[
        {k:v for k,v in j.items() if k!='scheduled'} for j in prior['jobs']]
    for j in next['jobs']:
        assert db.execute('UPDATE repairs SET scheduled=? WHERE team=? AND id=?',
                          (int(j['scheduled']),RESOURCE,j['id'])).rowcount==1
        if fail:raise RuntimeError('real mapper failure after row update')
    assert db.execute('UPDATE teams SET revision=?,capacity=?,note=? WHERE id=?',
                      (next['revision'],next['capacity'],next['note'],RESOURCE)).rowcount==1

def quote(s,x):
    j=next((j for j in s['jobs'] if j['id']==x['job']),None)
    return dict(ok=bool(j and not any(j['scheduled'] for j in s['jobs']) and j['hours']<=s['capacity']),
                urgency=j['urgency'] if j else 0,remaining=s['capacity']-j['hours'] if j else s['capacity'])
def apply(s,x):
    j=next(j for j in s['jobs'] if j['id']==x['job'])
    j['scheduled']=True;s['capacity']-=j['hours'];s['revision']+=1
def undo(s):
    j=next(j for j in s['jobs'] if j['scheduled'])
    j['scheduled']=False;s['capacity']+=j['hours'];s['revision']+=1
APP=SimpleNamespace(view=lambda s:s,quote=quote,apply=apply,undo=undo)

def store(db,write_state=mapper,read=read_state,kind=AsyncSQLiteProjectionStore):
    return kind(db,resource=RESOURCE,read_state=read,write_state=write_state)

def node(file,owner,op,*args,exit=0):
    script=Path(os.environ.get('JANUS_PROJECTION_NODE_FIXTURE',Path(__file__).with_suffix('.mjs')))
    r=subprocess.run(['node',str(script),str(file),RESOURCE,owner,op,*[json.dumps(a) for a in args]],
                     capture_output=True,text=True,timeout=20)
    assert r.returncode==exit,(op,r.returncode,r.stdout,r.stderr)
    if exit:assert not r.stdout;return
    return json.loads(r.stdout)

async def rejected(awaitable,match,kind=ValueError):
    try:await awaitable
    except kind as e:assert match in str(e),(match,e)
    else:raise AssertionError('expected rejection: '+match)

async def lost_child(file,owner,id):
    db=connect(file);base=store(db)
    class Lost:
        read=base.read
        async def commit(self,p,n):
            result=await base.commit(p,n)
            if result:os._exit(91)
            return result
    s=await async_document_provider(Lost(),APP,contract=CONTRACT,owner=owner)
    await s.approve_receipt_keyed(id,1,'python-no-ack')
    raise AssertionError('should exit before acknowledgement')

async def main():
    with tempfile.TemporaryDirectory() as td:
        file=Path(td)/'dispatch.db'
        db=connect(file);db.row_factory=sqlite3.Row
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE teams(id TEXT PRIMARY KEY,revision INTEGER NOT NULL,capacity INTEGER CHECK(capacity>=0),note TEXT NOT NULL);
        CREATE TABLE repairs(team TEXT,id TEXT,hours INTEGER NOT NULL,urgency INTEGER NOT NULL,scheduled INTEGER NOT NULL CHECK(scheduled IN (0,1)),PRIMARY KEY(team,id));
        CREATE TABLE main.janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
        INSERT INTO teams VALUES('atelier',0,5,'réparation 🚲'),('other',12,20,'unrelated');
        INSERT INTO repairs VALUES('atelier','screen',2,4,0),('atelier','motor',4,9,0),('atelier','rebuild',8,15,0),('other','wheel',3,2,1);
        INSERT INTO janus_projection_journal VALUES('other','{"untouched":true}');
        """)
        peer=connect(file)
        def unrelated():
            return tuple(peer.execute(s).fetchall() for s in (
                "SELECT * FROM teams WHERE id='other'","SELECT * FROM repairs WHERE team='other'",
                "SELECT * FROM janus_projection_journal WHERE resource='other'"))
        untouched=unrelated();initial=read_state(peer);writes=[]
        def tracked(d,n,p):writes.append((n,p));mapper(d,n,p)
        base=store(db,tracked)
        pair=await base.read()
        assert pair==dict(state=initial,resource=RESOURCE,journal=None)
        session=await async_document_provider(base,APP,contract=CONTRACT,create=True);owner=session.owner
        assert (await base.read())['meta']['owner']==owner and not writes
        review=await session.review(CHOICES,'urgency')
        assert review['winner']==1 and await session.state()==initial and read_state(peer)==initial and not writes
        # Actual cross-runtime generic owner adopts the Python review from the exact relational data.
        receipt=node(file,owner,'approveReceiptKeyed',review['id'],1,'node-adopt')
        assert receipt==await session.recover(review['id'],'adopt','node-adopt')
        assert receipt['state']==read_state(peer) and receipt['state']['capacity']==1
        assert node(file,owner,'inspect',review['id'])==await session.inspect(review['id'])
        reversal=await session.undo_receipt_keyed(review['id'],'python-undo','node-adopt')
        assert reversal==node(file,owner,'recover',review['id'],'undo','python-undo')
        assert reversal['parent']==receipt['id'] and read_state(peer)=={**initial,'revision':2}
        review=node(file,owner,'review',CHOICES,'urgency','max')
        receipt=await session.approve_receipt_keyed(review['id'],0,'python-adopt')
        assert node(file,owner,'recover',review['id'],'adopt','python-adopt')==receipt
        assert node(file,owner,'undoReceiptKeyed',review['id'],'node-undo','python-adopt')==await session.recover(review['id'],'undo','node-undo')
        assert read_state(peer)=={**initial,'revision':4}
        # One actual Node process publishes and exits without ACK, Python reads original evidence.
        review=await session.review(CHOICES,'urgency')
        node(file,owner,'approveReceiptKeyed',review['id'],1,'node-no-ack',exit=92)
        receipt=await session.recover(review['id'],'adopt','node-no-ack')
        assert receipt['state']==read_state(peer) and receipt['state']['revision']==5
        await rejected(session.recover(review['id'],'adopt','wrong-key'),'no matching')
        assert await session.approve_receipt_keyed(review['id'],1,'node-no-ack')==receipt
        await session.undo_receipt_keyed(review['id'],'undo-node-lost','node-no-ack')
        assert read_state(peer)=={**initial,'revision':6}
        # A same-revision ordinary edit races a review publication on another connection.
        review=await session.review(CHOICES,'urgency');prior=await base.read();old_journal=prior['journal'];session.close()
        class Racing:
            read=base.read
            async def commit(self,p,n):
                with peer:peer.execute('UPDATE teams SET capacity=6 WHERE id=?',(RESOURCE,))
                return await base.commit(p,n)
        session=await async_document_provider(Racing(),APP,contract=CONTRACT,owner=owner)
        await rejected(session.review(CHOICES,'urgency'),'document changed')
        assert (await base.read())['journal']==old_journal
        await rejected(session.approve_receipt_keyed(review['id'],1,'stale'),'review changed')
        assert read_state(peer)['revision']==6 and read_state(peer)['capacity']==6
        session.close();live=read_state(peer)
        session=await async_document_provider(base,APP,contract=CONTRACT,owner=owner)
        review=await session.review(CHOICES,'urgency');old_journal=(await base.read())['journal'];session.close()
        broken=store(db,lambda d,n,p:mapper(d,n,p,True))
        session=await async_document_provider(broken,APP,contract=CONTRACT,owner=owner)
        await rejected(session.approve_receipt_keyed(review['id'],1,'partial'),'outcome uncertain',CommitUncertain)
        assert read_state(peer)==live and (await base.read())['journal']==old_journal
        await rejected(session.recover(review['id'],'adopt','partial'),'no matching')
        await rejected(session.update(lambda s:s.update(revision=s['revision']+1)),'outcome uncertain')
        session.close()
        # Actual Python process publishes and exits before returning any receipt.
        flags='-IB' if os.environ.get('JANUS_INSTALLED_PROJECTION')=='1' else '-BS'
        child=subprocess.run([sys.executable,flags,__file__,'child',str(file),owner,review['id']],
                             capture_output=True,text=True,timeout=20)
        assert child.returncode==91 and not child.stdout,(child.returncode,child.stdout,child.stderr)
        receipt=node(file,owner,'recover',review['id'],'adopt','python-no-ack')
        session=await async_document_provider(base,APP,contract=CONTRACT,owner=owner)
        assert receipt==await session.recover(review['id'],'adopt','python-no-ack')
        assert receipt['state']==read_state(peer) and receipt['state']['revision']==7
        await session.undo_receipt_keyed(review['id'],'undo-python-lost','python-no-ack')
        assert read_state(peer)=={**live,'revision':8};session.close()
        await rejected(async_document_provider(base,APP,contract=CONTRACT,owner='wrong'),'different document owner')
        # Direct adapter guards: real read write, wrong mapped state, trigger,
        # and a pending user transaction all fail without changing prior rows.
        current=await base.read();snapshot=read_state(peer);journal=current['journal']
        def read_writes(d):
            d.execute('UPDATE teams SET note="bad" WHERE id=?',(RESOURCE,))
            return read_state(d)
        await rejected(store(db,read=read_writes).read(),'projection read must not write')
        candidate={**current['state'],'revision':snapshot['revision']+1,'capacity':7}
        def wrong(d,n,p):
            mapper(d,{**n,'capacity':8},p)
        await rejected(store(db,wrong).commit(current,dict(state=candidate,meta=current['meta'])),'mapper did not produce')
        db.execute("""CREATE TRIGGER journal_side AFTER UPDATE ON janus_projection_journal
                       WHEN NEW.resource='atelier' BEGIN UPDATE teams SET note='bad' WHERE id='other'; END""")
        await rejected(base.commit(current,dict(state=candidate,meta=current['meta'])),'journal write must change exactly one row')
        db.execute('DROP TRIGGER journal_side')
        db.execute('BEGIN')
        await rejected(base.read(),'idle');assert db.in_transaction
        await rejected(base.commit(current,dict(state=candidate,meta=current['meta'])),'idle');assert db.in_transaction
        db.execute('ROLLBACK')
        assert read_state(peer)==snapshot and (await base.read())['journal']==journal and unrelated()==untouched
        assert not db.in_transaction and not peer.in_transaction
        # Native sync adapter shares exactly the same schema and CAS.
        sync=store(db,kind=SQLiteProjectionStore)
        assert sync.read()==await base.read()
        with document_provider(sync,APP,contract=CONTRACT) as direct:
            assert direct.owner==owner
            review=direct.review(CHOICES,'urgency')
            direct.approve_keyed(review['id'],0,'sync-adopt')
            assert direct.recover(review['id'],'adopt','sync-adopt')==node(file,owner,'recover',review['id'],'adopt','sync-adopt')
            direct.undo_keyed(review['id'],'sync-undo','sync-adopt')
        assert read_state(peer)=={**snapshot,'revision':snapshot['revision']+2} and unrelated()==untouched
        assert db.row_factory is sqlite3.Row
        db.close();peer.close()
    print('Python normalized SQLite projection: cross-runtime review/adopt/undo, Python+Node no-ACK recovery, same-revision conflict, partial mapper rollback, exact journal, unrelated rows PASS')

if __name__=='__main__':
    asyncio.run(lost_child(*sys.argv[2:]) if len(sys.argv)>1 and sys.argv[1]=='child' else main())
