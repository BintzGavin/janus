"""Exact staged custody and callback compatibility controls for the opt-in path."""
import asyncio,copy,json,os,pathlib,sqlite3,sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
import janus_document as document
from janus_async_document import async_document_provider,CommitUncertain,_Stage
from janus_sqlite_projection import AsyncSQLiteProjectionStore

class App:
 def __init__(self):self.refs=[];self.calls=[]
 def view(self,state):
  self.refs.append(state);self.calls.append('view');return state
 def quote(self,state,choice):
  self.refs.extend((state,choice));self.calls.append(('quote',choice['value']))
  value=choice['value'];state['value']=999;choice['value']=888
  return {'ok':True,'score':value}
 def apply(self,state,choice):
  self.refs.append(choice);self.calls.append('apply');state['value']=choice['value'];state['revision']+=1
 def undo(self,state):
  self.calls.append('undo');state['value']=0;state['revision']+=1

async def main():
 db=sqlite3.connect(':memory:',isolation_level=None)
 db.executescript("""CREATE TABLE data(id INTEGER PRIMARY KEY,rev INTEGER NOT NULL,value INTEGER NOT NULL);
 CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
 INSERT INTO data VALUES(1,0,0),(2,9,99);
 INSERT INTO janus_projection_journal VALUES('other','{"keep":true}');""")
 def read_state(d):
  rev,value=d.execute('SELECT rev,value FROM data WHERE id=1').fetchone();return {'revision':rev,'value':value}
 def write_state(d,n,p):
  d.execute('UPDATE data SET rev=?,value=? WHERE id=1',(n['revision'],n['value']))
 base=AsyncSQLiteProjectionStore(db,resource='main',read_state=read_state,write_state=write_state)
 calls=0;lost=False;last_prior=None
 class Store:
  async def read(self):return await base.read()
  async def commit(self,p,n):
   nonlocal calls,lost,last_prior
   calls+=1;last_prior=copy.deepcopy(p)
   if 'meta' in p:
    assert p['state'] is not n['state'] and p['meta'] is not n['meta']
    for old,new in zip(p['meta']['reviews'],n['meta']['reviews']):
     assert old is not new and old['plan'] is not new['plan']
   ok=await base.commit(p,n)
   assert p==last_prior,'application CAS prior changed during staged publication'
   if ok and lost:lost=False;raise OSError('committed then acknowledgement lost')
   return ok
 storage=Store();app=App()
 client=await async_document_provider(storage,app,contract='generic-test/v1',create=True)
 owner=client.owner
 r=await client.review([{'value':3},{'value':7}],'score')
 assert r['winner']==1
 h=await client.inspect(r['id'])
 assert h['inputs']==[{'value':3},{'value':7}] and [q['score']for q in h['quotes']]==[3,7]
 for ref in app.refs:
  if 'value'in ref:ref['value']=-123
 assert await client.state()=={'revision':0,'value':0}
 h['inputs'][0]['value']=42
 again=await client.inspect(r['id']);assert again['inputs'][0]['value']==3
 r2=await client.review([{'value':4},{'value':8}],'score');before=await base.read()
 assert before['meta']['reviews'][0]['id']==r['id']
 calls_before=calls;lost=True
 try:await client.approve_receipt_keyed(r2['id'],0,'actual-key')
 except CommitUncertain:pass
 else:raise AssertionError('postcommit failure reported success')
 assert calls==calls_before+1 and await client.state()=={'revision':1,'value':4}
 try:await client.approve_receipt_keyed(r2['id'],0,'different-key')
 except (ValueError,CommitUncertain):pass
 else:raise AssertionError('uncertain owner wrote again')
 assert calls==calls_before+1
 receipt=await client.recover(r2['id'],'adopt','actual-key')
 client.close();client=await async_document_provider(storage,app,contract='generic-test/v1',owner=owner)
 assert await client.recover(r2['id'],'adopt','actual-key')==receipt
 u=await client.undo_receipt_keyed(r2['id'],'reverse','actual-key');assert u['parent']==receipt['id']
 after=await base.read()
 assert after['meta']['reviews'][0]==before['meta']['reviews'][0]
 assert after['state']=={'revision':2,'value':0}
 assert db.execute('SELECT rev,value FROM data WHERE id=2').fetchone()==(9,99)
 assert db.execute("SELECT body FROM janus_projection_journal WHERE resource='other'").fetchone()[0]=='{"keep":true}'
 client.close();db.close()
 # Alias control: borrowed stage's selected mutable row/native dictionary can
 # occur elsewhere in an in-process JSON-like journal. Keep original fallback.
 if hasattr(document,'_own_staged_review'):
  native={'adopt':'original'}
  r={'id':'r','native':native};other={'id':'s','nested':[native]}
  rows=[r,other];selected=document._own_staged_review(rows,r)
  selected['native']['undo']='new'
  assert native=={'adopt':'original'} and rows[1]['nested'][0]['undo']=='new'
  r={'id':'r','native':{'adopt':'old'}};other={'id':'s','plan':{'read':'unchanged'}}
  rows=[r,other];selected=document._own_staged_review(rows,r);selected['native']['undo']='x'
  assert rows[1] is other and r['native']=={'adopt':'old'}
 print('generic staged callback isolation, exact CAS prior/replacement, real committed failure and original recovery, untouched history and alias fallback PASS',flush=True)
if __name__=='__main__':asyncio.run(main())
