"""Optional asyncio bridge: evaluate detached SQLite policy evidence in one child."""
import asyncio,contextlib,json,os,sys,threading
from pathlib import Path
if __package__:
    from .compose_model import evaluate,encode,require
else:
    from compose_model import evaluate,encode,require

MAX_REQUEST=16*1024*1024
MAX_EVIDENCE=8*1024*1024
MAX_RESPONSE=MAX_EVIDENCE+16*1024
_SLOTS=threading.BoundedSemaphore(4)

def _command():
    return (sys.executable,'-B',str(Path(__file__).resolve()),'--worker')

async def _reap(launch):
    try:
        proc=await launch
    except Exception:
        return
    if proc.returncode is None:
        try:proc.kill()
        except ProcessLookupError:pass
    proc.stdin.close()
    # Read remaining pipe data after termination so wait() cannot stall on
    # asyncio's pipe high-water mark. Never accumulate discarded output.
    while await proc.stdout.read(65536):pass
    await proc.wait()

async def _cleanup(launch):
    task=asyncio.create_task(_reap(launch))
    cancelled=False
    while not task.done():
        try:await asyncio.shield(task)
        except asyncio.CancelledError:cancelled=True
    task.result()
    if cancelled:raise asyncio.CancelledError

async def evaluate_async(frozen,prior=None,*,timeout_s=30):
    """Return identical detached bundle and reuse labels. No live DB access."""
    require(type(timeout_s) in (int,float) and .01<=timeout_s<=120,'timeout_s must be 0.01–120 seconds')
    request=encode(dict(frozen=frozen,prior=prior)).encode()
    require(len(request)<=MAX_REQUEST,'async comparison request exceeds 16 MiB')
    require(_SLOTS.acquire(False),'async comparison capacity reached')
    launch=None
    try:
        launch=asyncio.create_task(asyncio.create_subprocess_exec(
            *_command(),stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL))
        async with asyncio.timeout(timeout_s):
            proc=await asyncio.shield(launch)
            proc.stdin.write(request)
            await proc.stdin.drain()
            proc.stdin.close()
            response=bytearray()
            while chunk:=await proc.stdout.read(65536):
                require(len(response)+len(chunk)<=MAX_RESPONSE,'async comparison response exceeds limit')
                response.extend(chunk)
            require(await proc.wait()==0,'async comparison child failed')
            r=json.loads(response)
            require(type(r)is dict,'invalid async comparison response')
            if set(r)=={'error'}:raise ValueError(r['error'])
            require(set(r)=={'bundle','reused'} and type(r['bundle'])is dict
                    and type(r['reused'])is list and all(type(x)is str for x in r['reused']),
                    'invalid async comparison result')
            b=r['bundle']
            require(all(k in b and b[k]==v for k,v in frozen.items())
                    and len(encode(b))<=MAX_EVIDENCE,'async comparison evidence changed or oversized')
            return b,r['reused']
    finally:
        try:
            if launch is not None:await _cleanup(launch)
        finally:_SLOTS.release()

def _worker():
    try:
        data=sys.stdin.buffer.read(MAX_REQUEST+1)
        require(len(data)<=MAX_REQUEST,'async comparison request exceeds 16 MiB')
        r=json.loads(data)
        require(type(r)is dict and set(r)=={'frozen','prior'},'invalid async comparison request')
        reused=[]
        # Trusted policies must not write protocol bytes or spawn children;
        # ordinary Python print output is not part of evidence.
        with open(os.devnull,'w')as sink,contextlib.redirect_stdout(sink):
            b=evaluate(r['frozen'],r['prior'],reused)
        require(len(encode(b))<=MAX_EVIDENCE,'experiment exceeds 8 MiB')
        out=encode(dict(bundle=b,reused=reused)).encode()
        require(len(out)<=MAX_RESPONSE,'async comparison response exceeds limit')
    except Exception as e:
        out=encode(dict(error=str(e)[:512] or type(e).__name__)).encode()
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()

if __name__=='__main__':
    if sys.argv[1:]!=['--worker']:raise SystemExit(2)
    _worker()
