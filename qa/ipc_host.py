"""Test-only latency-independent fault boundary or RC4 compatibility host."""
import sys,os,asyncio,janus
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/service'))
import owner
async def test(mode,db,path):
    if mode=='workspace':
        with janus.Project(db)as c:
            listener=await janus.listen(path,c)
            try:await owner.wait(path,c.owner)
            finally:await listener.close()
        return
    real=janus.listen
    async def cutting(path,c):
        operation=getattr(c,mode)
        def cut(*args):
            result=operation(*args)
            if result['receipt']:os._exit(87)
            return result
        setattr(c,mode,cut)
        return await real(path,c)
    janus.listen=cutting
    await owner.serve('depot',db,path,'reopen')
asyncio.run(test(*sys.argv[1:]))
