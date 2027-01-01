"""Awaitable Python worker adopts saved Node Compose decisions on real normalized SQLite."""
import asyncio,concurrent.futures,json,pathlib,runpy,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
fixture=runpy.run_path(str(ROOT/'qa'/'compose-cross-python.py'))
init,db_open,RepairStore,node,ordinary,TECH=(fixture[k] for k in ('init','db_open','RepairStore','node','ordinary','TECH'))
if '--installed' in sys.argv:
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
 from swirlcreative_janus_source.janus_async_document import CommitUncertain
 from swirlcreative_janus_source.compose_document_client import digest
else:
 sys.path.insert(0,str(ROOT/'sdk'))
 from compose_async_document_client import async_compose_document_client
 from janus_async_document import CommitUncertain
 from compose_document_client import digest

class WorkerStore:
 def __init__(self,file):
  self.file=file;self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1)
  self.store=None;self.mode=None;self.hook=None;self.calls=0
  self.committed=asyncio.Event();self.ack=asyncio.Event()
 async def call(self,fn):return await asyncio.get_running_loop().run_in_executor(self.pool,fn)
 async def open(self):self.store=await self.call(lambda:RepairStore(db_open(self.file)));return self
 async def close(self):
  if self.store:await self.call(self.store.db.close)
  self.pool.shutdown(wait=True)
 async def read(self):return await self.call(self.store.read)
 async def commit(self,prior,next):
  self.calls+=1
  if self.hook:
   fn=self.hook;self.hook=None;fn()
  mode=self.mode;self.mode=None
  def publish():
   if mode=='lost':self.store.lost='raise'
   return self.store.commit(prior,next)
  result=await self.call(publish)
  if mode=='cancel' and result:
   self.committed.set()
   await self.ack.wait()
  return result

async def reject(aw,match,cls=ValueError):
 try:await aw
 except cls as e:assert match in str(e),(match,e);return e
 raise AssertionError('expected '+match)

async def main():
 with tempfile.TemporaryDirectory() as tmp:
  root=pathlib.Path(tmp);file=root/'app.db';plan=root/'plan';plan.mkdir();init(file)
  async def n(op,owner,*args,**kw):return await asyncio.to_thread(node,file,op,owner,*args,**kw)
  owner=(await n('init',''))['owner'];peer=db_open(file);worker=WorkerStore(file);s=None
  def unrelated():return peer.execute("SELECT * FROM jobs WHERE company='other'").fetchall(),peer.execute("SELECT * FROM companies WHERE id='other'").fetchall(),peer.execute('SELECT * FROM audit').fetchall()
  untouched=unrelated()
  async def reopen():return await async_compose_document_client(worker,owner=owner)
  try:
   await worker.open();await reject(async_compose_document_client(worker,owner='wrong'),'different document owner')
   s=await reopen();base=await s.state();assert base['technician']==TECH
   r=await n('compare',owner,str(plan));b=await s.evidence(r['id']);assert digest(b)==r['pin'];assert r['winner']==1
   assert [x['id'] for x in b['variants'][2]['draft']['scheduled']]==['G','C']
   assert b['variants'][2]['metrics']==dict(minutes=60,weighted=12,remaining=6)
   original=peer.execute("SELECT body FROM decision_journal WHERE company='repair'").fetchone()[0]
   damaged=json.loads(original);damaged['reviews'][-1]['winner']=2
   peer.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(json.dumps(damaged),))
   count=worker.calls
   await reject(s.approve(r['id'],2,'bad-winner'),'invalid evidence winner');assert worker.calls==count
   peer.execute("UPDATE decision_journal SET body=? WHERE company='repair'",(original,))
   a=await s.approve(r['id'],2,'python-approved');assert a['state']=={**base,'revision':1,'work':b['variants'][2]['draft']};assert a==await n('recover',owner,r['id'],'adopt','python-approved')
   assert (await n('replay',owner,r['id']))['matches'] is True
   u=await s.undo(r['id'],'python-undo','python-approved');assert u['parent']==a['id'] and u['state']=={**base,'revision':2};assert u==await n('recover',owner,r['id'],'undo','python-undo')
   r=await n('compare',owner,str(plan));worker.mode='lost';count=worker.calls
   ex=await reject(s.approve(r['id'],2,'lost-ack'),'outcome uncertain',CommitUncertain);assert ex.owner==owner and worker.calls==count+1
   await reject(s.undo(r['id'],'blocked-undo','lost-ack'),'outcome uncertain');assert worker.calls==count+1
   a=await s.recover(r['id'],'adopt','lost-ack');assert a==await n('recover',owner,r['id'],'adopt','lost-ack');s.close();s=await reopen()
   worker.mode='cancel';task=asyncio.create_task(s.undo(r['id'],'cancelled-undo','lost-ack'))
   await asyncio.wait_for(worker.committed.wait(),5)
   await reject(s.state(),'busy');task.cancel()
   try:await task
   except asyncio.CancelledError as error:assert error.owner==owner
   else:raise AssertionError('expected actual cancellation')
   await reject(s.approve(r['id'],2,'blocked-approve'),'outcome uncertain')
   u=await s.recover(r['id'],'undo','cancelled-undo');assert u['parent']==a['id'] and u['state']=={**base,'revision':4};assert u==await n('recover',owner,r['id'],'undo','cancelled-undo');s.close();s=await reopen()
   r=await n('compare',owner,str(plan));ordinary(peer,False);count=worker.calls
   await reject(s.approve(r['id'],2,'stale'),'changed');assert worker.calls==count
   r=await n('compare',owner,str(plan));worker.hook=lambda:ordinary(peer,True);count=worker.calls
   await reject(s.approve(r['id'],2,'race'),'document changed');assert worker.calls==count+1;assert (await s.inspect(r['id']))['status']=='prepared'
   await reject(s.recover(r['id'],'adopt','race'),'matching')
   assert (await s.state())['work']==base['work'] and unrelated()==untouched
   assert not hasattr(s,'compare') and not hasattr(s,'replay') and not hasattr(s,'update')
   assert any(x['id']==r['id'] for x in await s.history())
   print('Async Python saved Node decision: independent worker SQLite, pin+nonwinner, native exact receipt, lost and cancelled postcommit ACK, quarantine, Node recovery, stale/CAS, isolated tenants PASS')
  finally:
   if s:s.close()
   await worker.close();peer.close()
if __name__=='__main__':asyncio.run(main())
