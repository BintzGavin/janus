"""Actual ASGI storage route: normalized application tables and native HTTP clients.

Uvicorn is an already installed test-only dependency; the SDK itself uses stdlib.
"""
import asyncio,copy,json,os,pathlib,socket,sqlite3,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_ASGI_INSTALLED')=='1':
 from swirlcreative_janus_source.janus_asgi_storage import ASGIStorageHandler,STORAGE_LIMIT
 from swirlcreative_janus_source.janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
 from swirlcreative_janus_source.janus_http_store import HttpDocumentStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
 from swirlcreative_janus_source.janus_async_document import CommitUncertain
else:
 sys.path.insert(0,str(ROOT/'sdk'))
 from janus_asgi_storage import ASGIStorageHandler,STORAGE_LIMIT
 from janus_sqlite_table_projection import AsyncSQLiteTableProjectionStore
 from janus_http_store import HttpDocumentStore
 from compose_async_document_client import async_compose_document_client
 from janus_async_document import CommitUncertain
import uvicorn

def wire(op,*args):
 return json.dumps({'op':op,'args':list(args)},separators=(',',':')).encode()+b'\n'
READ=wire('read')
MEDIA=(b'content-type',b'application/x-ndjson')
def scope(path='/loans',headers=(),method='POST'):
 return {'type':'http','method':method,'path':path,'root_path':'','scheme':'http','query_string':b'', 'headers':[MEDIA,*headers]}
def event(data,more=False):
 return {'type':'http.request','body':data,'more_body':more}
async def direct(handler,request_scope,messages):
 q=asyncio.Queue()
 for m in messages:q.put_nowait(m)
 sent=[];reads=0
 async def receive():
  nonlocal reads
  reads+=1
  return await q.get()
 async def send(m):sent.append(m)
 await handler(request_scope,receive,send)
 return sent,reads
def status(sent,expected):
 assert len(sent)==2 and sent[0]['type']=='http.response.start' and sent[0]['status']==expected,sent
 headers=dict(sent[0]['headers']);assert headers[b'cache-control']==b'no-store'
 assert sent[1]['type']=='http.response.body' and not sent[1]['more_body']
 if expected!=200:assert sent[1]['body']==b'';return None
 assert headers[b'content-type']==b'application/x-ndjson'
 return json.loads(sent[1]['body'])['result']

async def main(file):
 db=sqlite3.connect(file,isolation_level=None)
 if file!=':memory:':db.execute('PRAGMA synchronous=FULL')
 db.executescript("""
 CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
 CREATE TABLE branches(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
 CREATE TABLE loans(branch TEXT,id TEXT,copies INTEGER NOT NULL,allocated INTEGER NOT NULL CHECK(allocated BETWEEN 0 AND copies),PRIMARY KEY(branch,id));
 CREATE TABLE teams(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
 CREATE TABLE work(team TEXT,id TEXT,priority INTEGER NOT NULL,assignee TEXT,PRIMARY KEY(team,id));
 INSERT INTO branches VALUES('north',0),('south',7);
 INSERT INTO loans VALUES('north','A',10,0),('north','B',8,0),('south','A',90,9);
 INSERT INTO teams VALUES('repair',0),('other',5);
 INSERT INTO work VALUES('repair','A',12,NULL),('repair','B',5,NULL),('other','A',99,'other');
 INSERT INTO janus_projection_journal VALUES('unrelated','{"preserve":true}');
 """)
 fixtures={
  'loans':dict(token='fixture-loans',table='loans',column='branch',scope='north',revision='branches',fields=['id','copies','allocated'],writable=['allocated'],
  changes=lambda rows,i:[{**r,'allocated':i*2}for r in rows],score=lambda s:sum(r['allocated']for r in s['rows']),
  mutate="UPDATE loans SET copies=11 WHERE branch='north' AND id='A'",other="SELECT * FROM loans WHERE branch='south'"),
  'work':dict(token='fixture-work',table='work',column='team',scope='repair',revision='teams',fields=['id','priority','assignee'],writable=['assignee'],
  changes=lambda rows,i:[{**r,'assignee':'crew'if r['id']==('B'if i==1 else'A')else None}for r in rows],score=lambda s:sum(r['priority']for r in s['rows']if r['assignee']),
  mutate="UPDATE work SET priority=13 WHERE team='repair' AND id='A'",other="SELECT * FROM work WHERE team='other'")
 }
 stats={'authorize':0,'read':0,'commit':0};stores={};hook=None
 class Store:
  def __init__(self,inner):self.inner=inner
  async def read(self):
   stats['read']+=1
   return await self.inner.read()
  async def commit(self,p,n):
   nonlocal hook
   stats['commit']+=1
   ok=await self.inner.commit(p,n)
   if ok and hook is not None:
    fn=hook;hook=None;await fn()
   return ok
 for name,f in fixtures.items():
  stores[name]=Store(AsyncSQLiteTableProjectionStore(db,resource=name,
   revision={'table':f['revision'],'keyColumn':'id','key':f['scope'],'column':'rev'},
   collections={'rows':{'table':f['table'],'scopeColumn':f['column'],'scopeValue':f['scope'],'keyColumn':'id','fields':f['fields'],'writable':f['writable']}}))
 async def authorize(ctx):
  stats['authorize']+=1;assert ctx.method=='POST' and not hasattr(ctx,'receive')
  tokens=[v for k,v in ctx.headers if k==b'authorization']
  name=ctx.path.rsplit('/',1)[-1]
  return stores[name] if name in fixtures and tokens==[fixtures[name]['token'].encode()] else None
 handler=ASGIStorageHandler(authorize,input_timeout_ms=1000)
 auth=(b'authorization',fixtures['loans']['token'].encode())
 before=lambda: (stats['read'],stats['commit'],db.execute('SELECT * FROM janus_projection_journal ORDER BY resource').fetchall())
 async def refused(sc,messages,expected,app=handler):
  prior=before();sent,reads=await direct(app,sc,messages)
  if expected is None:assert sent==[],sent
  else:status(sent,expected)
  assert before()==prior
  return reads
 try:
  assert await refused(scope(headers=((b'authorization',b'wrong'),)),[event(READ)],403)==0
  assert await refused(scope('/work',(auth,)),[event(READ)],403)==0
  assert await refused(scope(headers=(auth,),method='GET'),[],405)==0
  assert await refused(scope(headers=(auth,(b'content-type',b'application/json'))),[],400)==0
  assert await refused(scope(headers=(auth,(b'content-encoding',b'gzip'))),[],415)==0
  assert await refused(scope(headers=(auth,(b'content-length',b'8388609'))),[],413)==0
  await refused(scope(headers=(auth,(b'content-length',b'1'))),[event(READ)],400)
  await refused(scope(headers=(auth,(b'content-length',str(len(READ)+1).encode()))),[event(READ)],400)
  await refused(scope(headers=(auth,(b'content-length',str(len(READ)).encode()),(b'transfer-encoding',b'chunked'))),[event(READ)],400)
  await refused(scope(headers=(auth,)),[event(b'{"op":"read","op":"read","args":[]}\n')],400)
  await refused(scope(headers=(auth,)),[event(b'\xff\n')],400)
  await refused(scope(headers=(auth,)),[event(b'x'*(STORAGE_LIMIT+1))],413)
  await refused(scope(headers=(auth,)),[event(READ[:2],True),{'type':'http.disconnect'}],None)
  await refused(scope(headers=(auth,)),[event(READ),{'type':'http.disconnect'}],None)
  await refused(scope(headers=(auth,)),[event(READ[:2],True)],408,ASGIStorageHandler(authorize,input_timeout_ms=20))
  late=False
  async def late_auth(ctx):
   nonlocal late
   try:await asyncio.sleep(.05)
   except asyncio.CancelledError:late=True
   return stores['loans']
  await refused(scope(headers=(auth,)),[event(READ)],408,ASGIStorageHandler(late_auth,input_timeout_ms=20))
  assert late
  async def broken_auth(ctx):raise ValueError('private authorization failure')
  await refused(scope(headers=(auth,)),[event(READ)],503,ASGIStorageHandler(broken_auth))
  sent,_=await direct(handler,scope(headers=(auth,)),[event(bytes([x]),i!=len(READ)-1)for i,x in enumerate(READ)])
  assert status(sent,200)['state']['revision']==0
  print('ASGI raw request authorization, EOF, cap, duplicate frame, disconnect, input deadline and no-dispatch PASS',flush=True)

  # Real already installed Uvicorn, separate HTTP clients using exact SDK wire.
  sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen()
  endpoint='http://127.0.0.1:'+str(sock.getsockname()[1])
  disconnects=0;starts=[]
  async def observed(scope,receive,send):
   async def watched_receive():
    nonlocal disconnects
    message=await receive()
    if message.get('type')=='http.disconnect':disconnects+=1
    return message
   async def watched_send(message):
    if message.get('type')=='http.response.start':starts.append(message['status'])
    await send(message)
   await handler(scope,watched_receive,watched_send)
  server=uvicorn.Server(uvicorn.Config(observed,host='127.0.0.1',port=0,lifespan='off',log_level='error',access_log=False))
  serving=asyncio.create_task(server.serve(sockets=[sock]))
  for _ in range(200):
   if server.started:break
   await asyncio.sleep(.01)
  assert server.started
  try:
   # A real incomplete HTTP upload: no ordinary application callback.
   previous=before();reader,writer=await asyncio.open_connection('127.0.0.1',sock.getsockname()[1])
   try:
    writer.write(b'POST /loans HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: fixture-loans\r\nContent-Type: application/x-ndjson\r\nContent-Length: 60\r\n\r\n{');await writer.drain()
    line=await asyncio.wait_for(reader.readline(),3);assert b' 408 ' in line,line
   finally:writer.close();await writer.wait_closed()
   assert before()==previous
   owners={}
   for name,f in fixtures.items():
    transport=HttpDocumentStore(endpoint+'/'+name,headers={'authorization':f['token']})
    client=await async_compose_document_client(transport,create=True);owner=client.owner;owners[name]=owner
    other=db.execute(f['other']).fetchall()
    def propose(s):return {k:f['changes'](s['rows'],i)for i,k in enumerate(('careful','large'),1)}
    def score(s):return {'score':f['score'](s)}
    async def compare():return await client.compare_drafts('rows',propose,score,metric='score',policy_id=name+'/v1')
    r=await compare();assert r['winner']==2
    db.execute(f['mutate']);live=await client.state()
    try:await client.approve(r['id'],1,'stale')
    except (ValueError,RuntimeError):pass
    else:raise AssertionError('stale review applied')
    r=await compare();prior=await transport.read()
    client.close();client=await async_compose_document_client(transport,owner=owner)
    count=stats['commit']
    if name=='loans':
     committed=asyncio.Event();release=asyncio.Event()
     async def postcommit():
      committed.set();await release.wait()
     hook=postcommit
     task=asyncio.create_task(client.approve(r['id'],1,'original'))
     await asyncio.wait_for(committed.wait(),3)
     assert db.execute("SELECT rev FROM branches WHERE id='north'").fetchone()[0]==1
     response_count=len(starts);old_disconnects=disconnects
     task.cancel()
     try:
      try:await task
      except asyncio.CancelledError:pass
      else:raise AssertionError('lost response unexpectedly acknowledged')
      for _ in range(200):
       if disconnects>old_disconnects:break
       await asyncio.sleep(.01)
      assert disconnects>old_disconnects
     finally:release.set()
     await asyncio.sleep(.02);assert len(starts)==response_count,'sent response despite observed disconnect'
    else:
     async def postcommit():raise RuntimeError('private committed failure')
     hook=postcommit
     try:await client.approve(r['id'],1,'original')
     except CommitUncertain:pass
     else:raise AssertionError('uncertain response reported success')
    assert stats['commit']==count+1
    recovered=await client.recover(r['id'],'adopt','original')
    assert recovered['state']=={'revision':1,'rows':f['changes'](live['rows'],1)}
    assert await transport.commit(prior,{'state':prior['state'],'meta':prior['meta']}) is False
    client.close();client=await async_compose_document_client(transport,owner=owner)
    assert recovered==await client.recover(r['id'],'adopt','original')
    undone=await client.undo(r['id'],'reverse','original');assert undone['parent']==recovered['id'] and undone['state']=={**live,'revision':2}
    assert db.execute(f['other']).fetchall()==other
    client.close()
    print(name,'actual Uvicorn normalized app: stale, lost postcommit response, exact original receipt recovery and reversal PASS',flush=True)
   # Same original saved review consumed by the native Node SDK. Separate
   # process, real HTTP. A read-only worker may substitute exact transport-only
   # source if the complete current Node SDK is not locally materialized.
   transport=HttpDocumentStore(endpoint+'/work',headers={'authorization':fixtures['work']['token']})
   client=await async_compose_document_client(transport,owner=owners['work'])
   f=fixtures['work']
   r=await client.compare_drafts('rows',lambda s:{'careful':f['changes'](s['rows'],1),'large':f['changes'](s['rows'],2)},
                                  lambda s:{'score':f['score'](s)},metric='score',policy_id='work/v1')
   js="""import {asyncDocumentSession,fetchDocumentStore} from './sdk/janus_compose.mjs';
const [endpoint,token,owner,id]=process.argv.slice(1);
const s=await asyncDocumentSession(fetchDocumentStore(endpoint,{headers:{authorization:token}}),{owner});
try{const card=await s.inspect(id);if(card.winner!==2)throw Error('wrong comparison');
const a=await s.approve(id,1,'node-choice');const u=await s.undo(id,'node-reverse','node-choice');
console.log(JSON.stringify([a,u]));}finally{s.close()}
"""
   node_cwd=os.environ.get('JANUS_ASGI_NODE_CWD',str(ROOT))
   if os.environ.get('JANUS_ASGI_NODE_CWD'):js=js.replace('./sdk/janus_compose.mjs','@swirlcreative/janus/compose')
   proc=await asyncio.create_subprocess_exec('node','--input-type=module','-e',js,endpoint+'/work',f['token'],client.owner,r['id'],
    cwd=node_cwd,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
   out,err=await asyncio.wait_for(proc.communicate(),20);assert proc.returncode==0,err
   a,u=json.loads(out);assert a==await client.recover(r['id'],'adopt','node-choice') and u==await client.recover(r['id'],'undo','node-reverse')
   assert a['input']['index']==1 and u['parent']==a['id']
   client.close()
   assert db.execute("SELECT body FROM janus_projection_journal WHERE resource='unrelated'").fetchone()[0]=='{"preserve":true}'
   print('actual Uvicorn + separate Node native saved-decision client: exact Python/Node original-key receipt and reversal PASS',flush=True)
  finally:
   server.should_exit=True
   await asyncio.wait_for(serving,5)
   sock.close()
 finally:db.close()

if __name__=='__main__':
 if '--disk' in sys.argv:
  with tempfile.TemporaryDirectory(prefix='janus-asgi-')as t:
   f=str(pathlib.Path(t)/'app.db');asyncio.run(main(f))
   db=sqlite3.connect(f)
   try:
    assert db.execute("SELECT rev FROM branches WHERE id='north'").fetchone()[0]==2
    assert db.execute("SELECT rev FROM teams WHERE id='repair'").fetchone()[0]==4
    assert db.execute("SELECT count(*) FROM janus_projection_journal").fetchone()[0]==3
   finally:db.close()
   print('file-backed independent readback of both owners PASS')
 else:asyncio.run(main(':memory:'))
