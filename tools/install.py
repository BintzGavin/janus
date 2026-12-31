"""Offline SDK release switch. Keep applications outside the software root."""
from pathlib import Path
import json,hashlib,zipfile,sys,os,tempfile,fcntl,uuid
def check(v,why):
    if not v:raise ValueError(why)
def digest(b):return hashlib.sha256(b).hexdigest()
pins={}
def clients(folder,manifest):
    expected=manifest.get('clients')
    if not expected:return {'state':'not included'}
    d=folder/'clients'
    if not os.path.lexists(d):return {'state':'available','command':'clients PREFIX'}
    check(d.is_dir() and not d.is_symlink(),'invalid client folder')
    check({'clients/'+p.name for p in d.iterdir()}==set(expected),'unexpected client contents')
    for name,pin in expected.items():
        p=folder/name
        check(not p.is_symlink() and p.is_file() and digest(p.read_bytes())==pin,'changed client '+name)
    return dict(state='installed',directory=str(d),library='libjanus_local.so.1',
                wheel=next(n.split('/')[1] for n in expected if n.endswith('.whl')),
                importName='swirlcreative_janus_local')
def keys(folder,m):
    if not m.get('keys'):return {'state':'not included'}
    d=folder/'keys'
    if not os.path.lexists(d):return {'state':'available','command':'keys PREFIX ABSOLUTE_CLASSIC_LEVEL_DIR'}
    check(d.is_dir() and not d.is_symlink(),'invalid Keys directory')
    check({'keys/'+p.name for p in d.iterdir()}==set(m['keys']),'unexpected Keys contents')
    for n,h in m['keys'].items():
        p=folder/n
        check(p.is_file() and not p.is_symlink() and digest(p.read_bytes())==h,'changed Keys file '+n)
    return dict(state='installed',external='classic-level 3.0.0',driver='checked on explicit selection only')
def peer(folder,m):
    if not m.get('peer'):return {'state':'not included'}
    d=folder/'peer'
    if not os.path.lexists(d):return dict(state='available',command='peer PREFIX')
    check(d.is_dir()and not d.is_symlink()and list(d.iterdir())==[d/'loop.mjs'],'unexpected Peer contents')
    p=d/'loop.mjs'
    check(not p.is_symlink()and p.is_file()and digest(p.read_bytes())==m['peer']['peer/loop.mjs'],'changed Peer module')
    return dict(state='installed',scope='supervised loopback',activation='explicit application call to serve')
def verify(folder):
    check(folder.is_dir()and not folder.is_symlink()and folder.name in pins,'unknown installation')
    check(digest((folder/'release.json').read_bytes())==pins[folder.name],'unrecognized release manifest')
    manifest=json.loads((folder/'release.json').read_text())
    check(manifest['version']==folder.name and manifest['protocol']=='janus.local/1','version mismatch')
    for file,expected in manifest['files'].items():
        check(not (folder/file).is_symlink()and digest((folder/file).read_bytes())==expected,'changed SDK member '+file)
    clients(folder,manifest)
    keys(folder,manifest)
    peer(folder,manifest)
    return manifest
def main(op=None,where=None,*args):
    if op=='doctor'and not where:return doctor()
    if op=='doctor':op='status'
    check(op in ('install','update','rollback','status','clients','peer','keys','uninstall')and where and len(args)==int(op in ('uninstall','keys')),
          'use doctor, install DIR, update DIR, rollback DIR, status DIR, clients DIR, peer DIR, keys DIR ABSOLUTE_CLASSIC_LEVEL_DIR, or uninstall DIR NEW_SIBLING')
    check(not Path(where).is_symlink(),'use installation root, not symlink')
    root=Path(where).resolve()
    if op in ('install','update','status','clients','peer','keys'):runtime=doctor()
    if op=='install':
        check(not root.exists(),'install needs an unused directory, use status or update for an existing kit')
        root.mkdir(mode=0o700)
    with open(sys.argv[0],'rb') as bundle:
        with zipfile.ZipFile(bundle)as z:
            manifest=json.loads(z.read('release.json'))
            pins.update(manifest['priorManifests'])
            name=manifest['version']
            pins[name]=digest(z.read('release.json'))
            for k,h in manifest['files'].items():check(digest(z.read(k))==h,'damaged package')
            for n,h in manifest['clients'].items():
                check(n=='clients/'+Path(n).name and digest(z.read(n))==h,'damaged optional client')
            for n,h in manifest['keys'].items():
                check(n=='keys/'+Path(n).name and digest(z.read(n))==h,'damaged optional Keys provider')
            check(manifest['peer']=={'peer/loop.mjs':digest(z.read('peer/loop.mjs'))},'damaged optional Peer module')
            fd=os.open(root,os.O_RDONLY)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX)
                link=root/'current'
                old=None
                if op!='install':
                    old=link.resolve(strict=True)
                    check(old.parent==root,'wrong install root')
                    check(link.is_symlink(),'missing current link')
                    live=verify(old)
                    if op=='peer':
                        check(live==manifest,'activate RC14 before adding Peer')
                        if peer(old,live)['state']=='available':
                            with tempfile.TemporaryDirectory(dir=root) as scratch:
                                base=Path(scratch)
                                (base/'peer').mkdir(mode=0o700)
                                (base/'peer/loop.mjs').write_bytes(z.read('peer/loop.mjs'))
                                peer(base,live)
                                (base/'peer').rename(old/'peer')
                        return dict(current=name,peer=peer(old,live))
                    if op=='keys':
                        check(live==manifest,'activate RC14 before enabling Keys')
                        check(Path(args[0]).is_absolute(),'expected absolute path to existing classic-level 3.0.0')
                        with tempfile.TemporaryDirectory(dir=root)as scratch:
                            base=Path(scratch)
                            (base/'keys').mkdir(mode=0o700)
                            for n in live['keys']:(base/n).write_bytes(z.read(n))
                            keys(base,live)
                            selected=json.loads(run(['node',base/'keys'/'driver.mjs',args[0]]))
                            if keys(old,live)['state']=='available':(base/'keys').rename(old/'keys')
                        return dict(current=name,level=keys(old,live),selected=selected)
                    if op=='clients':
                        check(live==manifest,'activate this release before adding clients')
                        if clients(old,live)['state']=='available':
                            # The visible clients directory is published only after all files are verified.
                            with tempfile.TemporaryDirectory(dir=root)as scratch:
                                base=Path(scratch)
                                payload=base/'clients'
                                payload.mkdir(mode=0o700)
                                for n in live['clients']:(base/n).write_bytes(z.read(n))
                                clients(base,live)
                                payload.rename(old/'clients')
                        return dict(current=name,optional=clients(old,live))
                    if op=='uninstall':
                        out=Path(args[0]).absolute()
                        check(out.parent.resolve()==root.parent and not os.path.lexists(out),'use a new sibling directory')
                        for folder in root.iterdir():
                            if folder.name=='current':continue
                            if folder.name=='previous':
                                check(not folder.is_symlink()and folder.read_text()in pins,'invalid prior release')
                                continue
                            m=verify(folder)
                            extra={p.name for p in folder.iterdir()}-set(m['files'])-{'release.json','__pycache__'}
                            if m.get('clients'):extra.discard('clients')
                            if m.get('keys'):extra.discard('keys')
                            if m.get('peer'):extra.discard('peer')
                            check(not extra,'unexpected content, move your data outside the SDK')
                        root.rename(out)
                        return dict(uninstalled=str(root),retained=str(out),version=live['version'])
                    if op=='status':
                        probe(old,live)
                        return {**live,'runtime':runtime,'current':live['version'],
                          'previous':(root/'previous').read_text()if (root/'previous').is_file()else None,
                          'updateFrom':manifest['from'],'optional':clients(old,live),'level':keys(old,live),'peer':peer(old,live),'stream':stream_status(old,live)}
                if op=='rollback':
                    check((root/'previous').is_file(),'no previous release, keep current installed')
                    name=(root/'previous').read_text()
                    check((root/name).parent==root,'invalid prior release')
                    manifest=verify(root/name)
                else:
                    if old:check(old.name==manifest['from'],'expected '+manifest['from']+', found '+old.name)
                    dest=root/name
                    if dest.exists():check(verify(dest)==manifest,'release differs')
                    else:
                        temp=Path(tempfile.mkdtemp(dir=root))
                        for k in [*manifest['files'],'release.json']:
                            (temp/k).write_bytes(z.read(k))
                        (temp/'janus').chmod(0o755)
                        (temp/'januspipe').chmod(0o700)
                        temp.rename(dest)
                    probe(dest,manifest)
                if old:(root/'previous').write_text(old.name)
                tmp=root/uuid.uuid4().hex
                tmp.symlink_to(name)
                os.replace(tmp,link)
                return dict(current=name,protocol=manifest['protocol'],previous=old and old.name,optional=clients(root/name,manifest),level=keys(root/name,manifest),peer=peer(root/name,manifest),stream=stream_status(root/name,manifest))
            finally:os.close(fd)
def run(cmd):
    import subprocess
    p=subprocess.run(cmd,text=True,capture_output=True,timeout=15)
    check(p.returncode==0,'entry point failed '+str(cmd[0])+' '+p.stderr[:180])
    return p.stdout.strip()

def stream_status(folder,m):
    if 'januspipe' not in m['files']:
        return dict(pipe='not included',sdk='use the standard client')
    import subprocess
    info=dict(default='sdk',sdk='janus stream TARGET EXPECTED_OWNER',
              pipe='unavailable',frameBytes=65536)
    if m['version'] in ('0.2.0-rc.10','0.2.0-rc.11','0.2.0-rc.12','0.2.0-rc.13','0.2.0-rc.14'):
        info.update(frameBytes=1048576,replyBytes=8388608,prefer='janus stream TARGET EXPECTED_OWNER --prefer-pipe')
    try:
        # Argument validation runs before any socket or target access.
        p=subprocess.run([folder/'januspipe'],capture_output=True,timeout=3)
        if p.returncode==2 and b'expected TARGET.json PINNED_OWNER' in p.stderr:
            info['pipe']='ready'
    except (OSError,subprocess.SubprocessError):
        pass
    return info

def probe(root,m):
    cli=root/'janus'
    check(os.access(cli,os.X_OK),'missing executable current/janus, reinstall in a new prefix')
    check(json.loads(run([cli,'version']))=={'protocol':m['protocol'],'version':m['version']},'CLI version mismatch')
    if 'janus_compose_cli.py' in m['files']:
        check(json.loads(run([cli,'compose','version']))['version']==m['version'],'Compose CLI version mismatch')
    check(run(['python3','-IBS','-c',
        'import sys;sys.path.insert(0,sys.argv[1]);import janus;print(janus.VERSION)',root])==m['version'],'Python import mismatch')
    check(run(['node','--input-type=module','-e',
        'import {pathToFileURL} from "node:url";const j=await import(pathToFileURL(process.argv[1]));console.log(j.version)',
        root/'janus.mjs'])==m['version'],'JS import mismatch')

def doctor():
    import sqlite3,platform,shutil,subprocess,socket,zlib
    host=platform.system()+' '+platform.machine()
    check(host=='Linux x86_64'and hasattr(socket,'AF_UNIX'),'requires Linux x86_64 with Unix sockets')
    check(sys.version_info[:2]==(3,12)and platform.python_implementation()=='CPython','expected CPython 3.12')
    for cmd in ('python3','node','flock','sh','dirname'):
        check(shutil.which(cmd),'missing '+cmd+' on PATH for the full SDK')
    check(Path(shutil.which('python3')).resolve()==Path(sys.executable).resolve(),'use the same Python 3.12 executable on PATH')
    n=json.loads(run(['node','--disable-warning=ExperimentalWarning','-e',
        'const db=new(require("node:sqlite").DatabaseSync)(":memory:"); console.log(JSON.stringify([process.version,db.prepare("select sqlite_version() v").get().v]));db.close()']))
    check(n[0].startswith('v24.'),'expected Node 24 with built-in SQLite')
    with tempfile.TemporaryFile() as f:
        subprocess.run(['flock','-xn',str(f.fileno())],pass_fds=(f.fileno(),),check=True)
    return dict(host=host,python=platform.python_version(),sqlite=sqlite3.sqlite_version,node=n[0],nodeSQLite=n[1],
                flock=run(['flock','--version']),zlib=zlib.ZLIB_RUNTIME_VERSION)
try:print(json.dumps(main(*sys.argv[1:])))
except Exception as exc:raise SystemExit(str(exc))
