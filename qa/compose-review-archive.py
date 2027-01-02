"""Actual bounded review journal rollover, protected undo and cross-runtime archive."""
import sqlite3,json,copy,time,os,pathlib,sys,tempfile,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[1]
if os.environ.get('JANUS_INSTALLED_REVIEW_ARCHIVE')=='1':
    from swirlcreative_janus_source.compose_review_archive import compact_compose_reviews as compact,inspect_archived_review as inspect_old,recover_archived_receipt as recover
    from swirlcreative_janus_source.janus_sqlite_json_column import SQLiteJSONColumnStore
    from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient
    from swirlcreative_janus_source.janus_storage_handler import handle_storage_frame,STORAGE_LIMIT
else:
    sys.path.insert(0,str(ROOT/'sdk'))
    from compose_review_archive import compact_compose_reviews as compact,inspect_archived_review as inspect_old,recover_archived_receipt as recover
    from janus_sqlite_json_column import SQLiteJSONColumnStore
    from compose_document_client import ComposeDocumentClient
    from janus_storage_handler import handle_storage_frame,STORAGE_LIMIT
d=sqlite3.connect(':memory:',isolation_level=None)
d.executescript("CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;CREATE TABLE jobs(id TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;CREATE TABLE archive(pin TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT")
rows=[dict(id=i,group='regional-service',note='ordinary-work-order-'+str(i).zfill(5)+'-current',selected=False)for i in range(360)]
d.execute('INSERT INTO jobs VALUES(?,?)',('west',json.dumps(dict(revision=0,items=rows),separators=(',',':'))));d.execute('INSERT INTO jobs VALUES(?,?)',('east','{"revision":9,"items":[]}'))
s=SQLiteJSONColumnStore(d,resource='r',table='jobs',keys={'id':'west'},column='body');c=ComposeDocumentClient(s,create=True)
def p(state):return {name:[{**r,'selected':r['id']%k==0}for r in state['items']]for name,k in [('every2',2),('every3',3),('every5',5)]}
def q(state):return {'count':sum(r['selected']for r in state['items'])}
class Archive:
 def put(self,pin,chunk):
  body=json.dumps(chunk,ensure_ascii=False,separators=(',',':'))
  d.execute('INSERT OR IGNORE INTO archive VALUES(?,?)',(pin,body))
  return self.read(pin)==chunk
 def read(self,pin):
  row=d.execute('SELECT body FROM archive WHERE pin=?',(pin,)).fetchone()
  if row is None:raise ValueError('missing immutable archive')
  return json.loads(row[0])
a=Archive();first=c.compare_drafts('items',p,q,metric='count',policy_id='growth/v1');adopt=c.approve(first['id'],1,'original-adopt');ids=[]
for i in range(21):ids.append(c.compare_drafts('items',p,q,metric='count',policy_id='growth/v1')['id'])
prior=s.read();oldbytes=len(prior['journal'].encode())
try:handle_storage_frame(b'{"op":"read","args":[]}\n',read=s.read,commit=s.commit)
except ValueError as e:assert 'reply exceeds 8 MiB' in str(e)
else:raise AssertionError('expected wire bound')
r=compact(s,a,owner=c.owner,retain_latest=2)
assert r['committed'] and r['archived']==19,(r,len(ids))
head=r['head'];after=s.read();assert after['state']==prior['state'] and [x['id'] for x in after['meta']['reviews']]==[first['id'],*ids[-2:]]
assert not s.commit(prior,dict(state=prior['state'],meta=prior['meta']))
wire=len(handle_storage_frame(b'{"op":"read","args":[]}\n',read=s.read,commit=s.commit))
assert c.history()[0]['id']==first['id'] and len(c.history())==3
try:c.inspect(ids[0])
except ValueError:pass
else:raise AssertionError('old client unexpectedly archive-aware')
arch=inspect_old(s,a,owner=c.owner,review=ids[0]);assert arch['archived'] and arch['prior']==first['id']
# Old client's existing owner remains operational, and retained adoption can undo.
u=c.undo(first['id'],'original-undo','original-adopt');assert u['parent']==adopt['id'] and s.read()['meta']['reviewArchive']==head
class WireStore:
 def call(self,op,args):
  frame=(json.dumps(dict(op=op,args=args),ensure_ascii=False,separators=(',',':'))+'\n').encode()
  value=handle_storage_frame(frame,read=s.read,commit=s.commit)
  return json.loads(value)['result']
 def read(self):return self.call('read',[])
 def commit(self,p,n):return self.call('commit',[p,n])
wc=ComposeDocumentClient(WireStore(),owner=c.owner)
fresh=wc.compare_drafts('items',p,q,metric='count',policy_id='growth/v1');wc.close()
assert s.read()['meta']['reviewArchive']==head and fresh['prior']==ids[-1]
r2=compact(s,a,owner=c.owner,retain_latest=2);assert r2['archived']==2 # first reversed, oldest remaining prepared
assert recover(s,a,owner=c.owner,review=first['id'],action='adopt',key='original-adopt')==adopt
assert recover(s,a,owner=c.owner,review=first['id'],action='undo',key='original-undo')==u
try:recover(s,a,owner=c.owner,review=first['id'],action='adopt',key='wrong')
except ValueError:pass
else:raise AssertionError('wrong archived receipt key')
assert d.execute("SELECT body FROM jobs WHERE id='east'").fetchone()==('{"revision":9,"items":[]}',)
print('actual >20 reviews protected gap archive',oldbytes,'journal bytes ->',len(after['journal'].encode()),'wire reply',wire,'chunks',d.execute('SELECT count(*) FROM archive').fetchone()[0],'old-client undo, onward review, old receipt exact')
# Corrupt current archive chunk: inspection fails closed. Restore afterwards.
pin=r2['head']['pin'];body=d.execute('SELECT body FROM archive WHERE pin=?',(pin,)).fetchone()[0];bad=json.loads(body);bad['owner']='other';d.execute('UPDATE archive SET body=? WHERE pin=?',(json.dumps(bad),pin))
try:inspect_old(s,a,owner=c.owner,review=first['id'])
except ValueError:pass
else:raise AssertionError('corrupt archive accepted')
d.execute('UPDATE archive SET body=? WHERE pin=?',(body,pin));assert recover(s,a,owner=c.owner,review=first['id'],action='undo',key='original-undo')==u
print('corrupt chunk refused, verified restore exact')


# Native shared-file reciprocal archive compatibility, smaller app to keep
# the repeated all-lineage verification fixture fast.
c.close();d.close()
PEER=pathlib.Path(os.environ.get('JANUS_REVIEW_ARCHIVE_NODE_FIXTURE',ROOT/'qa/compose-review-archive-peer.mjs'))
with tempfile.TemporaryDirectory(prefix='janus-review-archive-') as td:
 file=pathlib.Path(td)/'app.db';d=sqlite3.connect(file,isolation_level=None,timeout=5)
 d.executescript("PRAGMA synchronous=FULL;CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;CREATE TABLE jobs(id TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;CREATE TABLE archive(pin TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;INSERT INTO jobs VALUES('west','{\"revision\":0,\"stock\":[0,0,0]}'),('east','{\"revision\":9,\"stock\":[]}')")
 s=SQLiteJSONColumnStore(d,resource='r',table='jobs',keys={'id':'west'},column='body');c=ComposeDocumentClient(s,create=True);a=Archive()
 def p(state):return {'first':[1,0,0],'best':[1,1,0]}
 def q(state):return {'count':sum(state['stock'])}
 def compare():return c.compare_drafts('stock',p,q,metric='count',policy_id='stock/v1')
 h=compare();ad=c.approve(h['id'],1,'chosen');ids=[compare()['id']for _ in range(5)]
 assert compact(s,a,owner=c.owner,retain_latest=2)['archived']==3
 u=c.undo(h['id'],'rev','chosen');compare();assert compact(s,a,owner=c.owner,retain_latest=2)['archived']==2
 assert recover(s,a,owner=c.owner,review=h['id'],action='undo',key='rev')==u
 peer=subprocess.run(['node',str(PEER),str(file),c.owner,h['id']],capture_output=True,text=True,timeout=40);assert peer.returncode==0,(peer.returncode,peer.stdout,peer.stderr)
 result=json.loads(peer.stdout);assert result['adopt']==ad and result['undo']==u
 assert inspect_old(s,a,owner=c.owner,review=result['review'])['pin']==result['pin']
 assert recover(s,a,owner=c.owner,review=h['id'],action='undo',key='rev')==u
 assert s.read()['meta']['reviewArchive']==result['head'] and d.execute("SELECT body FROM jobs WHERE id='east'").fetchone()==('{"revision":9,"stock":[]}',)
 c.close();d.close();print('shared-file Python/Node archive read, stale CAS, old client and exact original receipts PASS')
