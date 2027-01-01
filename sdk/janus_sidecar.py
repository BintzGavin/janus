"""Explicit app opt-in. A sidecar borrows the cooperating application's declared storage."""
import asyncio,contextlib,importlib.util,json,os,signal,sqlite3
from pathlib import Path
if __package__:
    from .janus_owner import check,read
else:
    from janus_owner import check,read
if __package__:
    from .janus_service import bind_sqlite,listen
else:
    from janus_service import bind_sqlite,listen

def run(action,path,*args):
    create=action=='app-enable'
    check(len(args)==(0 if create else 1),'use app-enable SPEC or app-serve SPEC EXPECTED_OWNER')
    p=Path(path).resolve(strict=True)
    spec=read(p)
    check(spec.get('schema')=='janus.app/1'and spec.get('store')in ('json','sqlite')and
          all(isinstance(spec.get(k),str)and spec[k]for k in ('contract','app','file','socket')),'expected janus.app/1 spec')
    if spec['store']=='json':
        import shutil
        check(shutil.which('node'),'Node 24 on PATH is required for JSON owners')
        os.execvp('node',['node','--disable-warning=ExperimentalWarning',str(Path(__file__).with_suffix('.mjs')),action,str(p),*args])
    file=(p.parent/spec['file']).resolve(strict=True)
    socket=os.path.abspath(p.parent/spec['socket'])
    adapter=(p.parent/spec['app']).resolve(strict=True)
    check(adapter.suffix=='.py','SQLite requires a trusted Python application adapter')
    module=importlib.util.spec_from_file_location('janus_sidecar_app',adapter)
    app=importlib.util.module_from_spec(module)
    module.loader.exec_module(app)
    with contextlib.closing(sqlite3.connect(file.as_uri()+'?mode=rw',uri=True))as db:
        provider=bind_sqlite(db,app,contract=spec['contract'],clock=spec.get('clock','revision'),gate=spec.get('gate','ok'),create=create)
        target=dict(schema='janus.target/1',owner=provider.owner,socket=socket)
        if create:
            print(json.dumps(target),flush=True)
            return
        check(provider.owner==args[0],'different service owner')
        async def serve():
            done=asyncio.Event()
            for sig in (signal.SIGINT,signal.SIGTERM):
                asyncio.get_running_loop().add_signal_handler(sig,done.set)
            server=await listen(socket,provider)
            try:
                print(json.dumps(target),flush=True)
                await done.wait()
            finally:await server.close()
        asyncio.run(serve())
