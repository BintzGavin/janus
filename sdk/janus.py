"""Public local client. Python SQLite runs in process. Node projects retain a serial client."""
import json,os,subprocess,threading,sys
if __package__:
    from . import janus_owner as local
else:
    import janus_owner as local
if __package__:
    from .janus_owner import migrate
else:
    from janus_owner import migrate
if __package__:
    from .janus_import import import_recheck
else:
    from janus_import import import_recheck
from pathlib import Path
PROTOCOL='janus.local/1'
VERSION='0.2.0-rc.16'
CMD=['node','--disable-warning=ExperimentalWarning',str(Path(__file__).resolve().with_name('cli.mjs'))]

def register(project,spec,seed):
    if local.read(spec)['app'].endswith('.py'):
        ident=local.register(project,spec,seed)
        return dict(owner=ident['owner'],store='sqlite',protocol=PROTOCOL)
    p=subprocess.run([*CMD,'register',project,spec,seed],capture_output=True,text=True)
    if p.returncode:raise ValueError(p.stderr.strip())
    return json.loads(p.stdout)

def history(project):
    with Project(project)as client:return client.history()

if __package__:
    from .janus_service import Methods,bind_sqlite,listen,attach,ServiceLost
else:
    from janus_service import Methods,bind_sqlite,listen,attach,ServiceLost

class Project(Methods):
    def __init__(self,path,*,node=None):
        self._local=local.is_local(path)
        self._closed=False
        if self._local:
            self._provider=local.Owner(path)
            self.owner=self._provider.owner
            return
        if node is not None:local.check(os.path.isabs(node),'expected absolute Node executable')
        self.child=subprocess.Popen([node or CMD[0],*CMD[1:],'serve',path],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.seq=0
        self.lock=threading.Lock()
        try:
            hello=json.loads(self.child.stdout.readline())
            if hello['protocol']!=PROTOCOL or hello['version']!=VERSION:raise ValueError('incompatible Janus session')
            self.owner=hello['owner']
        except Exception:
            self.close()
            raise
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
    def close(self):
        if self._closed:return
        self._closed=True
        if self._local:return self._provider.close()
        if self.child.stdin.closed:return
        try:self.child.stdin.close()
        except BrokenPipeError:pass
        self.child.wait()
        self.child.stdout.close()
    def _request(self,op,*args):
        if self._closed:raise ValueError('session closed')
        if self._local:return self._provider.request(op,*args)
        with self.lock:
            self.seq+=1
            msg=dict(protocol=PROTOCOL,seq=self.seq,owner=self.owner,op=op,args=args)
            line=json.dumps(msg,allow_nan=False)
            try:
                self.child.stdin.write(line+'\n')
                self.child.stdin.flush()
                r=json.loads(self.child.stdout.readline())
                if (r['seq'],r['owner'],r['protocol'])!=(self.seq,self.owner,PROTOCOL):raise ValueError()
            except Exception as exc:
                self.close()
                raise ServiceLost('reply unavailable, inspect the original project before any mutation')from exc
            if 'error'in r:raise ValueError(r['error'])
            return r['result']
    def export_review(self,id,folder):return self._request('exportReview',id,os.fspath(folder))

def client(target,*,node=None):
    """Open a registered project or cooperating service using a pinned target."""
    desc=local.read(target)if isinstance(target,(str,os.PathLike))else target
    local.check(type(desc)is dict and desc.get('schema')=='janus.target/1'and
                set(desc)in ({'schema','owner','project'},{'schema','owner','socket'})and
                type(desc.get('owner'))is str and desc['owner'],'invalid Janus target')
    if 'socket'in desc:return attach(desc['socket'],desc['owner'])
    local.check(os.path.isabs(desc['project']),'expected absolute project path')
    c=Project(desc['project'],node=node)
    if c.owner!=desc['owner']:
        c.close()
        raise ValueError('different project owner')
    return c

def emit(obj):
    print(json.dumps(obj,separators=(',',':'),allow_nan=False),flush=True)
def serve(c):
    emit(dict(protocol=PROTOCOL,version=VERSION,owner=c.owner))
    for line in sys.stdin:
        out=dict(protocol=PROTOCOL,owner=c.owner,seq=None)
        try:
            q=json.loads(line)
            out['seq']=q.get('seq')
            if q['protocol']!=PROTOCOL or q['owner']!=c.owner or not local.num(out['seq']):
                raise ValueError('protocol or owner mismatch')
            if type(q['args'])is not list:raise ValueError('expected argument list')
            out['result']=c._request(q['op'],*q['args'])
        except Exception as e:out['error']=str(e)
        emit(out)
def cli(op=None,work=None,*args):
    if op in ('backup','restore','backup-check'):
        if __package__:
            from .janus_backup import backup,restore
        else:
            from janus_backup import backup,restore
        local.check(work and len(args)in {'backup':(1,),'restore':(1,2),'backup-check':(0,1)}[op],
            'use backup PROJECT NEW_ARCHIVE, backup-check ARCHIVE [RECORD] or restore ARCHIVE NEW_PROJECT [RECORD]')
        if op=='backup':return emit(backup(work,*args))
        if op=='backup-check':return emit(restore(work,None,*args))
        return emit(restore(work,*args))
    if op in ('app-enable','app-serve'):
        if work is None:raise ValueError('use app-enable SPEC or app-serve SPEC OWNER')
        if __package__:
            from .janus_sidecar import run
        else:
            from janus_sidecar import run
        return run(op,work,*args)
    if op=='stream':
        if not work or len(args)!=1:raise ValueError('use janus stream TARGET EXPECTED_OWNER')
        if __package__:
            from .janus_stream import stream
        else:
            from janus_stream import stream
        return stream(work,args[0],client,emit)
    if op=='via':
        if __package__:
            from .janus_service import invoke
        else:
            from janus_service import invoke
        with client(work)as c:return emit(invoke(c,*args))
    if op=='connect':
        if __package__:
            from .janus_service import command
        else:
            from janus_service import command
        return emit(command(work,*args))
    if op in ('version','--version'):return emit(dict(protocol=PROTOCOL,version=VERSION))
    if op=='--help'or not work:
        return print('janus compose help\njanus register PROJECT SPEC SEED\njanus review PROJECT INPUTS METRIC [min|max]\njanus resume PROJECT\njanus approve PROJECT ID INDEX\njanus inspect PROJECT ID\njanus history PROJECT\njanus state PROJECT\njanus undo PROJECT ID\njanus export PROJECT ID NEW_FOLDER\njanus import-recheck SOURCE NEW_PROJECT SPEC\njanus migrate PROJECT ADAPTER.py|--back\njanus app-enable SPEC\njanus app-serve SPEC EXPECTED_OWNER\njanus stream TARGET EXPECTED_OWNER [--prefer-pipe] (SDK by default, optional native socket route)\njanuspipe TARGET EXPECTED_OWNER (optional native socket client)\njanus via TARGET OP [ARGS]\njanus connect SOCKET OWNER OP [ARGS]\njanus backup PROJECT NEW_ARCHIVE\njanus backup-check ARCHIVE [RECORD]\njanus restore ARCHIVE NEW_PROJECT [RECORD]\njanus version')
    if op=='import-recheck':return emit(import_recheck(work,*args))
    if op=='migrate':return emit(migrate(work,*args))
    if op=='register':return emit(register(work,*args))
    if not local.is_local(work):os.execvp(CMD[0],[*CMD,op,work,*args])
    with Project(work)as c:
        if op=='serve':return serve(c)
        if op=='review':args=(local.read(args[0]),*args[1:])
        if op=='approve':
            if len(args)!=2 or not args[1].isascii()or not args[1].isdecimal():raise ValueError('expected zero-based index')
            args=(args[0],int(args[1]))
        emit(c._request('exportReview'if op=='export'else op,*args))
# Lazy optional binding; ordinary CLI startup keeps its existing import path.
def bind_json(path,app,**options):
    if __package__:
        from .janus_document import bind_json as bind
    else:
        from janus_document import bind_json as bind
    return bind(path,app,**options)

def bind_sqlite_document(db,app,*,table,id,**options):
    if __package__:
        from .janus_document import bind_sqlite_document as bind
    else:
        from janus_document import bind_sqlite_document as bind
    return bind(db,app,table=table,id=id,**options)

def document_provider(storage,app,**options):
    if __package__:
        from .janus_document import document_provider as bind
    else:
        from janus_document import document_provider as bind
    return bind(storage,app,**options)

if __name__=='__main__':
    try:cli(*sys.argv[1:])
    except Exception as exc:raise SystemExit(str(exc))
