"""An ordinary application's existing database stays at its original path."""
import asyncio,sqlite3,sys,signal,json
from pathlib import Path
from contextlib import closing
root=Path(__file__).resolve().parents[2]
def adapter(domain):
    if domain=='depot':
        sys.path.insert(0,str(root/'examples/depot'))
        import app
        return app
    if domain=='tariff':
        sys.path.insert(0,str(root/'qa/billing'))
        import tariff
        return tariff
    raise ValueError('expected depot or tariff')

async def serve(domain,file,socket,mode):
    import janus
    if mode not in ('enable','reopen'):raise ValueError('use enable once, then reopen')
    app=adapter(domain)
    with closing(sqlite3.connect(Path(file).resolve().as_uri()+'?mode=rw',uri=True))as db:
        provider=janus.bind_sqlite(db,app,contract=domain+'/1',create=mode=='enable')
        server=await janus.listen(socket,provider)
        try:await wait(socket,provider.owner)
        finally:
            await server.close()
            provider.close()

async def wait(socket,owner):
    done=asyncio.Event()
    for s in (signal.SIGINT,signal.SIGTERM):asyncio.get_running_loop().add_signal_handler(s,done.set)
    print(json.dumps(dict(socket=socket,owner=owner)),flush=True)
    await done.wait()

if __name__=='__main__':asyncio.run(serve(*sys.argv[1:]))
