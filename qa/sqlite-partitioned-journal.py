import sqlite3,copy,pathlib,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'sdk'))
from janus_sqlite_table_projection import SQLiteTableProjectionStore as Adapter
for col,second in [('NOCASE','warehouse'),('RTRIM','Warehouse '),('BINARY','warehouse')]:
 for changed in (False,True):
  d=sqlite3.connect(':memory:',isolation_level=None)
  d.executescript(f"""PRAGMA foreign_keys=ON;CREATE TABLE revisions(id TEXT PRIMARY KEY,rev INTEGER) STRICT;INSERT INTO revisions VALUES('r',0);CREATE TABLE janus_projection_journal(resource TEXT COLLATE {col} PRIMARY KEY ON CONFLICT REPLACE,body TEXT NOT NULL) STRICT;CREATE TABLE units(scope TEXT NOT NULL,sku TEXT NOT NULL,qty INTEGER NOT NULL,PRIMARY KEY(scope,sku)) STRICT,WITHOUT ROWID;INSERT INTO units VALUES('West','A',5),('East','A',6),('other','A',7)""")
  def c(s):return dict(table='units',scopeColumn='scope',scopeValue=s,keyColumn='sku',fields=['sku','qty'],writable=['qty'])
  def adapter(resource):return Adapter(d,resource=resource,revision=dict(table='revisions',keyColumn='id',key='r',column='rev'),collections=dict(a=c('West'),b=c('East')),groups=dict(move=['a','b']),partitioned_tables=['units'])
  x=adapter('Warehouse');xs=x.read();assert x.commit(xs,dict(state=xs['state'],meta=dict(owner='owner-one')))
  before=x.read();rows=d.execute('SELECT resource,body FROM janus_projection_journal ORDER BY resource COLLATE BINARY').fetchall();y=adapter(second);ys=y.read();assert ys['journal'] is None;n=copy.deepcopy(ys['state'])
  if changed:n['revision']+=1;n['move']['a'][0]['qty']=8
  if col!='BINARY':
   try:y.commit(ys,dict(state=n,meta=dict(owner='owner-two')))
   except sqlite3.IntegrityError:pass
   else:raise AssertionError('expected rejection')
   assert x.read()==before and d.execute('SELECT resource,body FROM janus_projection_journal ORDER BY resource COLLATE BINARY').fetchall()==rows and d.execute("SELECT qty FROM units WHERE scope='West'").fetchone()==(5,) and d.execute('SELECT rev FROM revisions').fetchone()==(0,) and y.read()['journal'] is None
  else:
   assert y.commit(ys,dict(state=n,meta=dict(owner='owner-two')))
   assert y.read()['meta']['owner']=='owner-two' and x.read()['journal']==before['journal']
  assert d.execute("SELECT qty FROM units WHERE scope='other'").fetchone()==(7,)
  assert not d.in_transaction;d.close();print(col,'app+meta'if changed else'meta-only','PASS')
