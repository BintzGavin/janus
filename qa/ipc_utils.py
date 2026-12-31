import json,os,time,sys,sqlite3,subprocess as sp,tempfile,contextlib,socket,select,shutil
from pathlib import Path
from contextlib import closing,contextmanager
root=Path(__file__).resolve().parents[1]
os.chdir(root)
assert __debug__
sys.path.insert(0,str(root/'examples/depot'))
import depot
py=[sys.executable,'-BS']
node=['node','--disable-warning=ExperimentalWarning']
read=lambda p:json.loads(Path(p).read_bytes())
tariffs=read('qa/billing/bills.json')
cases={'depot':(read('examples/depot/choices.json'),'cost','min'),'tariff':([dict(plan=x)for x in ['flat','metered','tiered']],'score','max')}
def install(tmp,v=5,verb='install'):
    kit=tmp/'kit'
    sp.check_call([*py,'janus-0.2.0-rc.'+str(v)+'.pyz',verb,kit],stdout=sp.DEVNULL)
    sys.path.insert(0,str(kit/'current'))
    return kit/'current'
def seed(db,domain,j=0):
    if domain=='depot':
        depot.seed(db)
        with closing(sqlite3.connect(db))as c,c:c.execute('UPDATE grid SET cents=cents+?',(j,))
    else:
        with closing(sqlite3.connect(db))as c,c:
            c.executescript("CREATE TABLE account(revision,plan,cap);INSERT INTO account VALUES(0,'flat',0);CREATE TABLE usage(id PRIMARY KEY,units)")
        usage(db,0,j)
def usage(db,step,j=0):
    data=tariffs[step]
    with closing(sqlite3.connect(db))as c,c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE account SET revision=revision+1,cap=?',(data['cap'],))
        c.execute('DELETE FROM usage')
        xs=data['usage']
        c.executemany('INSERT INTO usage VALUES(?,?)',enumerate((xs[(k+j)%len(xs)]+(j%3)) for k in range(len(xs)*(1+j//3))))
def change(db,domain,j=0):
    if domain=='depot':depot.service(db)
    else:usage(db,1,j)
def query(db,sql):
    with closing(sqlite3.connect(Path(db).as_uri()+'?mode=ro',uri=True))as c:return c.execute(sql).fetchall()
def fetch(p):
    assert select.select([p.stdout],[],[],10)[0],'no service response'
    line=p.stdout.readline()
    if not line:raise RuntimeError('service terminated '+str(p.poll()))
    return json.loads(line)
@contextmanager
def launch(kit,db,path,domain='depot',mode='enable',engine='janus'):
    if engine=='memory':cmd=[*node,'examples/service/paint.mjs',kit,path]
    elif engine in ('workspace','approve','undo','approve_keyed','undo_keyed'):cmd=[*py,'qa/ipc_host.py',engine,db,path]
    else:cmd=[*py,'examples/service/owner.py'if engine=='janus'else'qa/ipc_direct.py',domain,db,path,mode]
    t=time.perf_counter_ns()
    p=sp.Popen(cmd,env={**os.environ,'PYTHONPATH':str(kit)},stdin=sp.PIPE,stdout=sp.PIPE,text=True)
    try:
        hello=fetch(p)
        assert hello['socket']==str(path)
        p.owner=hello['owner'];p.path=path;p.launch=(time.perf_counter_ns()-t)/1e6
        yield p
    finally:
        if p.poll()is None:
            if engine=='memory':p.stdin.write('close\n');p.stdin.flush()
            else:p.terminate()
        try:exitcode=p.wait(timeout=4)
        except sp.TimeoutExpired:p.kill();p.wait();raise
        p.stdin.close();p.stdout.close()
        if exitcode not in (0,87):raise RuntimeError(str(cmd)+' exited '+str(exitcode))
def client(kit,p,verb,*args,cli=False):
    prog=[kit/'janus','connect']if cli else [*node,'examples/service/review.mjs',kit]
    return json.loads(sp.check_output([*prog,p.path,p.owner,verb,*map(str,args)],timeout=15))
def write(data):
    if len(sys.argv)>1:
        with open(sys.argv[1],'x')as f:json.dump(data,f,separators=(',',':'))
