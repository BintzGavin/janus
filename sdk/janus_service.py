"""Cooperating local owners. Import network libraries only when requested."""
import json,os,uuid
from pathlib import Path
if __package__:
    from .janus_owner import Owner,check,digest,binding,raw
else:
    from janus_owner import Owner,check,digest,binding,raw

class Methods:
    def state(self):return self._request('state')
    def history(self):return self._request('history')
    def review(self,inputs,metric,order='max'):return self._request('review',inputs,metric,order)
    def inspect(self,id):return self._request('inspect',id)
    def recover(self,id,action,key):
        check(action in ('adopt','undo')and type(key)is str and key,'expected adopt or undo and request key')
        h=self.inspect(id)
        check(h.get('owner')==self.owner and h.get('id')==id and h.get('requests',{}).get(action)==key and
              h.get(action),'no matching confirmed receipt, inspect the original decision')
        if action=='undo':check(h[action]['parent']==h['adopt']['id'],'wrong parent')
        return h[action]
    def approve(self,id,index):return self._request('approve',id,index)
    def approve_keyed(self,id,index,key):return self._request('approveKeyed',id,index,key)
    def undo_keyed(self,id,key,parent):return self._request('undoKeyed',id,key,parent)
    def resume(self):return self._request('resume')
    def undo(self,id):return self._request('undo',id)


PROTOCOL='janus.ipc/1'
OPS={'state':(0,),'review':(2,3),'history':(0,),'inspect':(1,),'approve':(2,),'resume':(0,),'undo':(1,),'approveKeyed':(3,),'undoKeyed':(3,)}
MAX=8*1024*1024
class ServiceLost(RuntimeError):
    """The application may have committed. Inspect with a new, pinned session."""
    code='JANUS_REPLY_UNAVAILABLE'

class Embedded(Owner,Methods):
    """Borrow one dedicated sqlite3 connection on its owning thread."""
    def __init__(self,db,app,spec,create):
        self.app,self.spec,self.db=app,spec,db
        self.gate,self.clock=spec['gate'],spec['clock']
        self.archive=[]
        self.closed=False
        check(all(callable(getattr(app,n,None))for n in ('view','quote','apply','undo')),'expected view, quote, apply and undo')
        self._ready()
        with db:
            db.execute('BEGIN IMMEDIATE'if create else 'BEGIN')
            if create:
                meta={'format':'janus.sqlite/1','owner':str(uuid.uuid4()),'spec':spec}
                db.execute('CREATE TABLE janus_service(identity TEXT NOT NULL)')
                db.execute('INSERT INTO janus_service VALUES(?)',(raw(meta).decode(),))
                db.execute('CREATE TABLE janus_binding(binding TEXT PRIMARY KEY)')
                db.execute('INSERT INTO janus_binding VALUES(?)',(digest(meta),))
                db.execute('CREATE TABLE janus_reviews(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
            rows=db.execute('SELECT identity FROM janus_service').fetchall()
            check(len(rows)==1,'missing or ambiguous service identity')
            meta=json.loads(rows[0][0])
            self.owner,self.bound=meta['owner'],digest(meta)
            check(meta['format']=='janus.sqlite/1'and raw(meta['spec'])==raw(spec)and binding(db)==self.bound,'wrong service binding or application contract')
            self.view()
    def _ready(self):
        check(not self.closed,'provider closed')
        check(not self.db.in_transaction and self.db.isolation_level is not None and
              getattr(self.db,'autocommit',-1)==-1,'use an idle dedicated connection with default transaction control')
    def _request(self,op,*args):
        self._ready()
        return self.request(op,*args)
    def close(self):self.closed=True

def bind_sqlite(db,app,*,contract,create=False,clock='revision',gate='ok'):
    """Explicitly enable once. On restart reopen the same application tables."""
    check(all(type(x)is str and x for x in (clock,gate,contract))and type(create)is bool,'expected application contract, clock, gate and boolean create')
    return Embedded(db,app,dict(contract=contract,clock=clock,gate=gate),create)

def frame(v):
    return json.dumps(v,allow_nan=False,separators=(',',':')).encode()+b'\n'

async def listen(path,provider):
    """Start one app-owned Unix listener on a new private socket. Await close()."""
    import asyncio
    root=Path(path).parent
    check(root.is_absolute()and root.stat().st_mode&0o077==0 and not os.path.lexists(path),'use a new absolute socket path inside a private directory')
    owner=provider.owner
    check(type(owner)is str and owner,'missing owner')
    hello={'protocol':PROTOCOL,'owner':owner}
    writers=set()
    async def accept(reader,writer):
        writers.add(writer)
        try:
            writer.write(frame(hello))
            await writer.drain()
            seq=0
            while not writer.is_closing():
                line=await reader.readline()
                if writer.is_closing():return
                if not line or not line.endswith(b'\n'):return
                q=json.loads(line)
                seq+=1
                if q.get('protocol')!=PROTOCOL or q.get('owner')!=owner or type(q.get('seq'))is not int or q['seq']!=seq:return
                op,args=q.get('op'),q.get('args')
                reply=dict(hello,seq=seq)
                try:
                    check(type(args)is list and len(args)in OPS.get(op,()),'invalid operation or arity')
                    check(provider.owner==owner,'owner changed')
                    # One synchronous request per transaction, no lock over a network await.
                    value=getattr(provider,{'approveKeyed':'approve_keyed','undoKeyed':'undo_keyed'}.get(op,op))(*args)
                except Exception as e:
                    reply.update(error=str(e))
                else:reply.update(result=value)
                response=frame(reply)
                if len(response)>MAX:return
                writer.write(response)
                await writer.drain()
        except (ConnectionError,ValueError,TypeError,AttributeError):pass
        finally:
            writers.discard(writer)
            writer.close()
    server=await asyncio.start_unix_server(accept,path=str(path),limit=1024*1024-1,backlog=16)
    stat=os.lstat(path)
    class Listener:
        async def close(self):
            server.close()
            for writer in list(writers):writer.close()
            await server.wait_closed()
            if os.path.lexists(path)and os.path.samestat(stat,os.lstat(path)):os.unlink(path)
    return Listener()

class Remote(Methods):
    def __init__(self,path,owner,timeout):
        import socket,threading
        check(Path(path).is_absolute()and type(owner)is str and owner,'use absolute socket path and pinned owner')
        self.owner,self.seq,self.lock=owner,0,threading.Lock()
        self.socket=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.stream=None
        self.closed=False
        try:
            self.socket.settimeout(timeout)
            self.socket.connect(os.fspath(path))
            self.stream=self.socket.makefile('rb')
            check(self._read()==dict(protocol=PROTOCOL,owner=owner),'different service owner or protocol')
        except BaseException:
            self.close()
            raise
    def _read(self):
        line=self.stream.readline(MAX+1)
        check(len(line)<=MAX and line.endswith(b'\n'),'missing or oversized reply')
        return json.loads(line)
    def __enter__(self):return self
    def __exit__(self,*a):self.close()
    def close(self):
        self.closed=True
        if self.stream:self.stream.close()
        self.socket.close()
    def _request(self,op,*args):
        check(self.lock.acquire(False),'session busy')
        try:
            check(not self.closed,'session closed')
            header=dict(protocol=PROTOCOL,owner=self.owner,seq=self.seq+1)
            message=frame(dict(header,op=op,args=args))
            check(len(message)<=1024*1024,'request too large')
            self.seq+=1
            try:
                self.socket.sendall(message)
                r=self._read()
                check(type(r)is dict and type(r.get('seq'))is int and all(r[k]==v for k,v in header.items())and ('error'in r)!=('result'in r))
            except BaseException as e:
                self.close()
                if not isinstance(e,Exception):raise
                raise ServiceLost('reply unavailable; inspect the same owner before any further change')from e
            if 'error'in r:raise ValueError(r['error'])
            return r['result']
        finally:self.lock.release()

def attach(path,owner,*,timeout=10):
    return Remote(path,owner,timeout)

def command(path,owner,op,*args):
    with attach(path,owner)as session:return invoke(session,op,*args)

def invoke(session,op,*args):
    if op=='recover'and len(args)==3:return session.recover(*args)
    check(len(args)in OPS.get(op,()),'invalid operation or arity')
    if op=='review':args=(json.loads(Path(args[0]).read_bytes()),*args[1:])
    if op in ('approve','approveKeyed'):
        check(args[1].isascii()and args[1].isdecimal(),'expected zero-based index')
        args=(args[0],int(args[1]),*args[2:])
    return session._request(op,*args)
