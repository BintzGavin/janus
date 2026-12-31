"""Source-build the C client and exercise it against a disposable SQLite owner."""
import asyncio,json,os,sqlite3,subprocess,sys,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'sdk'),str(root/'examples'/'bridge')]
import janus,pantry

async def run(work):
    out=work/'native'
    subprocess.run(['sh',str(root/'native/build.sh'),str(out)],check=True)
    cc=os.environ.get('CC','gcc')
    program=work/'operator'
    flag=[f'-I{out}',f'-L{out}','-l:libjanus_local.so.1',f'-Wl,-rpath,{out}']
    subprocess.run([cc,'-std=c11',str(root/'qa/native-smoke.c'),*flag,'-o',str(program)],check=True)
    for name in ('history','intent'):
        subprocess.run([cc,'-std=c11',str(root/f'examples/bridge/{name}.c'),*flag,'-o',str(work/name)],check=True)
    pantry.seed(work/'stock.db')
    with sqlite3.connect(work/'stock.db') as db:
        provider=janus.bind_sqlite(db,pantry,contract='pantry/1',create=True)
        sock=work/'server.sock'; service=await janus.listen(sock,provider)
        try:
            target=work/'target.json'
            target.write_text(json.dumps(dict(schema='janus.target/1',owner=provider.owner,socket=str(sock))))
            raw=await asyncio.to_thread(subprocess.check_output,[program,target,provider.owner],text=True,timeout=30)
            a,u,review=raw.splitlines(); a,u=json.loads(a),json.loads(u)
            assert u['parent']==a['id']
            def inspect():
                with janus.attach(str(sock),provider.owner) as client:
                    assert client.recover(review,'adopt','c-adopt')==a
                    assert client.recover(review,'undo','c-undo')==u
                    return client.history()
            assert await asyncio.to_thread(inspect)
            final=pantry.view(db)
            assert final==dict(revision=44,cold=6,dry=20,slips=[[40,2,3]]),final
            print('C11 source-built ABI: compare, inspect, adopt, reopen, recover, reverse, Python receipt equality PASS')
            print('Application database preserved original stock and prior slip')
        finally:
            await service.close();provider.close()

with tempfile.TemporaryDirectory(prefix='janus-c-') as path:
    asyncio.run(run(Path(path)))
