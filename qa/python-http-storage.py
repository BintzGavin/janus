"""Native loopback workshop booking app, saved-decision and HTTP transport controls."""
import asyncio,copy,http.server,json,os,pathlib,shutil,sqlite3,ssl,subprocess,sys,tempfile,threading,time
R=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_HTTP')=='1':
 from swirlcreative_janus_source.janus_http_store import HttpDocumentStore
 from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client
 from swirlcreative_janus_source.janus_async_document import CommitUncertain
else:
 sys.path.insert(0,str(R/'sdk'))
 from janus_http_store import HttpDocumentStore
 from compose_async_document_client import async_compose_document_client
 from janus_async_document import CommitUncertain
NODE=shutil.which('node')
APP=pathlib.Path(os.environ.get('JANUS_HTTP_FIXTURE',R/'qa/workshop.mjs'))
ORACLE=pathlib.Path(os.environ.get('JANUS_HTTP_ORACLE',R/'qa/oracle.json'))
AUTH={'authorization':'Bearer fixture-workshop-only'}
def setup(file):
 with sqlite3.connect(file)as db:
  db.executescript("""PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE workshops(id TEXT PRIMARY KEY,rev INTEGER);
CREATE TABLE bookings(workshop TEXT,id TEXT,seats INTEGER,priority INTEGER,assigned TEXT,label TEXT,PRIMARY KEY(workshop,id));
CREATE TABLE sessions(workshop TEXT,id TEXT,capacity INTEGER,PRIMARY KEY(workshop,id));
CREATE TABLE audit(v TEXT);
INSERT INTO workshops VALUES('north',0),('south',0);
INSERT INTO bookings VALUES('north','A',3,9,NULL,'urgent café'),('north','B',2,4,NULL,'short'),('south','A',3,9,'other','tenant');
INSERT INTO sessions VALUES('north','AM',8),('south','PM',8);""")
async def reject(awaitable,match,cls=Exception):
 try:await awaitable
 except cls as e:assert match in str(e),(match,e);return e
 raise AssertionError('expected '+match)
def node(endpoint,op,owner,*args):
 r=subprocess.run([NODE,str(APP),op,endpoint,owner,*[json.dumps(x)for x in args]],capture_output=True,text=True,timeout=20)
 assert r.returncode==0,(op,r.returncode,r.stderr)
 return json.loads(r.stdout)
async def lifecycle(file):
 setup(file);db=sqlite3.connect(file,isolation_level=None)
 proc=subprocess.Popen([NODE,str(APP),'serve',str(file)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 endpoint=proc.stdout.readline().strip();assert endpoint.startswith('http://127.0.0.1:')
 data=json.loads(ORACLE.read_text());state=data['base']
 def store(mode='normal',timeout=5000):return HttpDocumentStore(endpoint+'/'+mode,headers=AUTH,timeout_ms=timeout)
 def ordinary():return db.execute("SELECT id,seats,priority,assigned,label FROM bookings WHERE workshop='north' ORDER BY id").fetchall()
 def foreign():return db.execute("SELECT id,assigned FROM bookings WHERE workshop='south'").fetchall()
 def journal():return db.execute("SELECT body FROM janus_projection_journal WHERE resource='workshop-north'").fetchone()[0]
 def table(st):return [tuple(b[k]for k in ('id','seats','priority','assigned','label'))for b in st['bookings']]
 try:
  owner=node(endpoint+'/normal','init','')['owner'];base=store()
  async def session(mode='normal'):return await async_compose_document_client(store(mode),owner=owner)
  await reject(async_compose_document_client(base,owner='wrong'),'different document owner')
  s=await session();assert await s.state()==state and ordinary()==table(state)
  r=node(endpoint+'/normal','compare',owner);assert r['winner']==data['winner']
  a=await s.approve(r['id'],data['explicitIndex'],'nonwinner');assert a['state']==data['expectedAdoption'] and ordinary()==table(data['expectedAdoption'])
  assert a==node(endpoint+'/normal','recover',owner,r['id'],'adopt','nonwinner')
  u=node(endpoint+'/normal','undo',owner,r['id'],'reverse','nonwinner');assert u==await s.recover(r['id'],'undo','reverse') and u['parent']==a['id'] and u['state']['revision']==data['expectedUndoRevision'];assert ordinary()==table(state)
  r=node(endpoint+'/normal','compare',owner);db.execute("UPDATE bookings SET seats=4 WHERE workshop='north' AND id='A'")
  await reject(s.approve(r['id'],2,'stale'),'changed')
  state['bookings'][0]['seats']=4;s.close()
  r=node(endpoint+'/normal','compare',owner);before=journal()
  class Race:
   read=base.read
   async def commit(self,p,n):
    db.execute("UPDATE bookings SET seats=5 WHERE workshop='north' AND id='A'")
    return await base.commit(p,n)
  s=await async_compose_document_client(Race(),owner=owner)
  await reject(s.approve(r['id'],2,'race'),'document changed');assert journal()==before;s.close();state['bookings'][0]['seats']=5
  r=node(endpoint+'/normal','compare',owner);s=await session('before');before=journal()
  await reject(s.approve(r['id'],2,'rollback'),'uncertain',CommitUncertain)
  assert ordinary()==table(state) and journal()==before and db.execute('SELECT count(*) FROM audit').fetchone()[0]==0
  s.close()
  r=node(endpoint+'/normal','compare',owner);s=await session('lost')
  await reject(s.approve(r['id'],2,'lost'),'uncertain',CommitUncertain)
  a=await s.recover(r['id'],'adopt','lost');assert a==node(endpoint+'/normal','recover',owner,r['id'],'adopt','lost')
  await reject(s.undo(r['id'],'no-dispatch','lost'),'uncertain');s.close()
  s=await session();await s.undo(r['id'],'undo-lost','lost');assert ordinary()==table(state);s.close()
  # Cancel after seeing actual committed row but before full reply.
  r=node(endpoint+'/normal','compare',owner);s=await session('pause');task=asyncio.create_task(s.approve(r['id'],1,'cancel'))
  for _ in range(300):
   if ordinary()[0][3]=='AM':break
   await asyncio.sleep(.01)
  assert ordinary()[0][3]=='AM';task.cancel()
  try:await task
  except asyncio.CancelledError as e:assert e.owner==owner
  else:raise AssertionError('expected cancellation')
  a=await s.recover(r['id'],'adopt','cancel');assert a==node(endpoint+'/normal','recover',owner,r['id'],'adopt','cancel')
  await reject(s.undo(r['id'],'blocked','cancel'),'uncertain');s.close()
  s=await session();await s.undo(r['id'],'undo-cancel','cancel');assert ordinary()==table(state) and foreign()==[(data['otherTenant']['id'],data['otherTenant']['assigned'])];s.close()
  for mode,expected in [('redirect','not 200'),('over','exceeds'),('encoded','encoding'),('duplicate','invalid storage HTTP reply')]:
   await reject(store(mode).read(),expected)
  assert (await store('count').read())['state']['sink']==0
  for mode in ('slow-headers','slow-body','trickle'):
   now=time.monotonic();await reject(store(mode,300).read(),'deadline',TimeoutError);assert time.monotonic()-now<2
  await reject(HttpDocumentStore(endpoint+'/normal',headers={'authorization':'WRONG'}).read(),'not 200')
  print('Workshop native HTTP: independent frozen exact state/receipt, explicit nonwinner, real stale/CAS, trigger rollback, lost/cancelled after COMMIT, quarantine/recovery/undo, unrelated tenant, no redirect/auth/cap/deadline PASS')
 finally:
  proc.terminate()
  try:proc.communicate(timeout=5)
  except subprocess.TimeoutExpired:proc.kill();proc.communicate()
  db.close()

class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_POST(self):
  self.rfile.read(int(self.headers['content-length']))
  if self.path.startswith('/chunk-') or self.path=='/fixed-ack':
   b=b'{"result":true}\n'
   self.send_response(200);self.send_header('Content-Type','application/x-ndjson')
   if self.path=='/fixed-ack':
    self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b);return
   self.send_header('Transfer-Encoding','chunked');self.end_headers()
   def size_line(n):return f'{n:x}\r\n'.encode('ascii')
   valid=size_line(len(b))+b+b'\r\n'
   if self.path=='/chunk-valid':raw=size_line(5)+b[:5]+b'\r\n'+size_line(len(b)-5)+b[5:]+b'\r\n0\r\n\r\n'
   elif self.path=='/chunk-missing-final-crlf':raw=valid+b'0\r\n'
   elif self.path=='/chunk-invalid-delimiter':raw=size_line(len(b))+b+b'XX0\r\n\r\n'
   elif self.path=='/chunk-invalid-hex':raw=b'0x'+size_line(len(b))+b+b'\r\n0\r\n\r\n'
   elif self.path=='/chunk-extension':raw=f'{len(b):x};name=value\r\n'.encode()+b+b'\r\n0\r\n\r\n'
   elif self.path=='/chunk-trailer':raw=valid+b'0\r\nX-Foo: value\r\n\r\n'
   else:raise AssertionError(self.path)
   self.wfile.write(raw);self.close_connection=True;return
  b=b'{"result":{"state":{"revision":0}}}\n'
  self.send_response(200);self.send_header('Content-Type','application/x-ndjson')
  if self.path=='/short':
   self.send_header('Content-Length',str(len(b)+10));self.end_headers();self.wfile.write(b);return
  self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)

async def tls_and_framing(root):
 # Actual local TLS with a disposable self-signed trust anchor, no external network.
 cert=root/'cert.pem';key=root/'key.pem'
 r=subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cert)],capture_output=True,timeout=30);assert r.returncode==0,r.stderr
 srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(cert,key);srv.socket=context.wrap_socket(srv.socket,server_side=True)
 thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start();port=srv.server_port
 try:
  s=HttpDocumentStore(f'https://localhost:{port}/',ca_file=str(cert));assert (await s.read())['state']['revision']==0
  await reject(HttpDocumentStore(f'https://127.0.0.1:{port}/',ca_file=str(cert)).read(),'failed')
  await reject(HttpDocumentStore(f'https://localhost:{port}/').read(),'failed')
  await reject(HttpDocumentStore(f'https://localhost:{port}/short',ca_file=str(cert)).read(),'incomplete')
  for suffix in ('fixed-ack','chunk-valid'):
   s=HttpDocumentStore(f'https://localhost:{port}/{suffix}',ca_file=str(cert))
   assert await s.commit({'state':{}},{'state':{},'meta':{}}) is True
  for suffix in ('chunk-missing-final-crlf','chunk-invalid-delimiter','chunk-invalid-hex','chunk-extension','chunk-trailer'):
   s=HttpDocumentStore(f'https://localhost:{port}/{suffix}',ca_file=str(cert))
   await reject(s.commit({'state':{}},{'state':{},'meta':{}}),'chunk')

 finally:srv.shutdown();srv.server_close();thread.join()
 for bad in ['http://example.invalid/','https://u:p@example.invalid/','https://example.invalid/#','https://example.invalid/\n','https://example.invalid:0/']:
  try:HttpDocumentStore(bad)
  except ValueError:pass
  else:raise AssertionError('accepted unsafe endpoint')
 for headers in [{'host':'evil'},{'Authorization':'SECRET\ninvalid'},{'Authorization':'x','authorization':'y'}]:
  try:HttpDocumentStore('https://example.invalid/',headers=headers)
  except ValueError as e:assert 'SECRET'not in str(e)
  else:raise AssertionError('accepted unsafe headers')
 print('Actual loopback TLS trusted CA success/unknown CA and wrong host refusal, truncated body refusal, valid fixed/chunked ACK, 5 malformed chunked ACK refusals, unsafe URL/header controls PASS')
async def main():
 with tempfile.TemporaryDirectory()as td:
  root=pathlib.Path(td);await lifecycle(root/'workshop.db');await tls_and_framing(root)
if __name__=='__main__':asyncio.run(main())
