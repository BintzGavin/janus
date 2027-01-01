"""One owner-pinned saved Compose decision request for native applications."""
import asyncio
import json
import os
import sys
from pathlib import Path
if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
if __package__:
    from .compose_async_document_client import async_compose_document_client
    from .janus_executable_store import ExecutableDocumentStore, _portable
    from .janus_http_store import HttpDocumentStore
    from .janus_storage_handler import _unique, _constant
else:
    from compose_async_document_client import async_compose_document_client
    from janus_executable_store import ExecutableDocumentStore, _portable
    from janus_http_store import HttpDocumentStore
    from janus_storage_handler import _unique, _constant

LIMIT=1024*1024
CONFIG_LIMIT=64*1024
METHODS={'state':0,'inspect':1,'evidence':1,'approve':3,'undo':4,'recover':3}


def parse(data):
    x=json.loads(data.decode('utf-8'),object_pairs_hook=_unique,parse_constant=_constant)
    _portable(x)
    return x


def require(test):
    if not test:
        raise ValueError('invalid saved decision request or configuration')


def config(path):
    require(type(path)is str and os.path.isabs(path))
    with open(path,'rb') as f:
        data=f.read(CONFIG_LIMIT+1)
    require(len(data)<=CONFIG_LIMIT)
    c=parse(data)
    require(type(c)is dict and c.get('schema')=='janus.compose-decision/1')
    if c.get('transport')=='executable':
        require(set(c)<= {'schema','transport','executable','args','timeoutMs'} and 'executable'in c)
        return ExecutableDocumentStore(c['executable'],c.get('args',[]),timeout_ms=c.get('timeoutMs',5000))
    require(c.get('transport')=='http' and set(c)<= {'schema','transport','endpoint','headers','timeoutMs','caFile'} and 'endpoint'in c)
    return HttpDocumentStore(c['endpoint'],headers=c.get('headers'),timeout_ms=c.get('timeoutMs',5000),ca_file=c.get('caFile'))


def request():
    line=sys.stdin.buffer.readline(LIMIT+1)
    require(len(line)<=LIMIT and line.endswith(b'\n') and b'\n'not in line[:-1] and b'\r'not in line and not sys.stdin.buffer.read(1))
    msg=parse(line[:-1])
    require(type(msg)is dict and set(msg)=={'op','args'} and type(msg['op'])is str and msg['op']in METHODS
            and type(msg['args'])is list and len(msg['args'])==METHODS[msg['op']])
    op,args=msg['op'],msg['args']
    if args:
        id=args[0]
        require(type(id)is str and len(id)==64 and all(c in '0123456789abcdef'for c in id))
    def key(x):
        return type(x)is str and 1<=len(x)<=128 and all(32<=ord(c)<=126 for c in x)
    if op=='approve':
        require(type(args[1])is int and 0<=args[1]<=2**53-1 and key(args[2]))
    if op=='undo':
        require(key(args[1]) and key(args[2]) and type(args[3])is str and len(args[3])==32 and all(c in '0123456789abcdef'for c in args[3]))
    if op=='recover':
        require(args[1] in ('adopt','undo') and key(args[2]))
    return op,args


async def call(path,owner,op,args):
    require(type(owner)is str and bool(owner))
    storage=config(path)
    session=await async_compose_document_client(storage,owner=owner)
    try:
        if op=='undo':
            id,reversal,approval,expected_receipt=args
            prior=await session.recover(id,'adopt',approval)
            require(prior['id']==expected_receipt)
            result=await session.undo(id,reversal,approval)
        else:
            result=await getattr(session,op)(*args)
        if op=='inspect':
            # Avoid requiring native callers to parse/retransmit the archived
            # policies and large base state just to show the review choices.
            result={k:result[k]for k in ('id','owner','revision','status','winner','index','receipt','metric','order','quotes','pin')}
        return result
    finally:
        session.close()


def main(argv=None):
    args=sys.argv[1:]if argv is None else argv
    try:
        require(len(args)==2)
        op,values=request()
        async def bounded():
            # Leave time for the underlying adapter to cancel/reap before a
            # native caller's five-second process deadline. A lost reply is
            # still uncertain; OS startup/cleanup are not hard-real-time.
            return await asyncio.wait_for(call(args[0],args[1],op,values),3.5)
        result=asyncio.run(bounded())
        body=json.dumps({'owner':args[1],'op':op,'result':result},ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')+b'\n'
        require(len(body)<=LIMIT)
        if sys.stdout.buffer.write(body)!=len(body):
            raise OSError('short saved decision response')
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        # Never manufacture a negative ACK after a possible durable commit,
        # and never expose a trusted transport's private exception text.
        print('unconfirmed saved decision call; inspect or recover on original owner',file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
