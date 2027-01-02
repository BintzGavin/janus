#!/usr/bin/env python3
"""Build/move a local SDK prefix and consume it from independent native apps."""
import argparse, json, os, pathlib, shlex, shutil, subprocess, sys, tempfile
R=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--source', type=pathlib.Path, default=R,
               help='source checkout or offline-installed npm package')
a=p.parse_args()
S=a.source.resolve()
def run(cmd,**kwargs):
    r=subprocess.run(list(map(str,cmd)),capture_output=True,text=True,timeout=180,**kwargs)
    assert r.returncode==0,(cmd,r.returncode,r.stdout,r.stderr)
    return r.stdout
with tempfile.TemporaryDirectory(prefix='janus-native-sdk-') as td:
    w=pathlib.Path(td)
    first=w/'prefix-original'; moved=w/'prefix-relocated'; app=w/'external'
    app.mkdir()
    run(['sh',S/'native/sdk-build.sh',first],cwd=app)
    first.rename(moved)
    assert not first.exists()
    inc=moved/'include/janus'; lib=moved/'lib'
    assert (lib/'libjanus_local.so').is_symlink()
    assert os.readlink(lib/'libjanus_local.so')=='libjanus_local.so.1'
    for n in ('janus.h','janus.hpp','storage_handler.hpp','value.hpp'):
        assert (inc/n).read_bytes()==(S/'native'/n).read_bytes()
    for n in ('LICENSE','NOTICE'):
        assert (moved/'share/doc/janus'/n).read_bytes()==(S/n).read_bytes()
    for n in ('janus-local','janus-storage'):
        pc=lib/'pkgconfig'/f'{n}.pc'
        assert str(first) not in pc.read_text() and str(moved) not in pc.read_text()
    env=dict(os.environ,PKG_CONFIG_LIBDIR=str(lib/'pkgconfig'),PKG_CONFIG_PATH='')
    env.pop('PKG_CONFIG_SYSROOT_DIR',None)
    def flags(name):
        assert run(['pkg-config','--modversion',name],cwd=app,env=env).strip()=='1'
        return shlex.split(run(['pkg-config','--cflags','--libs',name],cwd=app,env=env))
    client=flags('janus-local'); producer=flags('janus-storage')
    assert '-ljanus_local' in client and all(not x.startswith('-l') for x in producer)
    # Existing SONAME and symbol versions stay intact. Compare the actual
    # unchanged legacy builder to the relocated SDK library, not mock exports.
    legacy=w/'legacy';run(['sh',S/'native/build.sh',legacy],cwd=app)
    def symbols(path):
        rows=run(['nm','-D','--defined-only',path],cwd=app).splitlines()
        return sorted(' '.join(line.split()[-2:]) for line in rows)
    shared=lib/'libjanus_local.so.1'
    assert symbols(shared)==symbols(legacy/shared.name)
    assert 'Library soname: [libjanus_local.so.1]' in run(['readelf','-d',shared],cwd=app)
    # Existing independent registered JSON/SQLite C and C++ lifecycle, built
    # from external sources against the moved prefix via pkg-config.
    print(run([sys.executable,'-BS',R/'qa/native-cpp-resident.py','--sdk-prefix',moved],cwd=app),end='')
    # C++ producer compiles as header-only in the unrelated app directory,
    # then serves actual native CAS, lost-ACK, recovery and undo to Node.
    for source,name in [(R/'qa/storage-handler.cpp','storage-handler'),
                        (R/'examples/executable-storage/dispatch.cpp','dispatch')]:
        local=app/source.name;shutil.copyfile(source,local)
        run(['g++','-std=c++17','-O2','-Wall','-Wextra','-Werror',local,*producer,'-o',app/name],cwd=app)
    print(run([app/'storage-handler'],cwd=app),end='')
    print(run(['node',R/'qa/cpp-storage-producer.mjs',app/'dispatch'],cwd=app),end='')
    print('PASS: relocated C/C++ SDK, original ABI, external registered owners and native storage producer')
