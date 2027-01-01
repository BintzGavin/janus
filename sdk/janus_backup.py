"""Offline backup for registered v1 projects. No in-place restore, no live sidecars."""
import json,os,fcntl,sqlite3,zipfile,tempfile,shutil,hashlib
from pathlib import Path
from contextlib import closing
if __package__:
    from .janus_owner import read,check,sha,binding,digest,conn
else:
    from janus_owner import read,check,sha,binding,digest,conn
FORMAT='janus.backup/1'

def members(identity):
    spec=identity['spec']
    check(identity['v']==1 and spec['store']in ('sqlite','json'),'expected a v1 registered project')
    return ['identity.json','app.py'if identity.get('runtime')=='python'else'app.mjs',
            'app.db'if spec['store']=='sqlite'else'app.json']

def validate(folder):
    identity=read(folder/'identity.json')
    names=members(identity)
    check(sha((folder/names[1]).read_bytes())==identity['source'],'adapter changed')
    if names[2]=='app.db':
        with closing(conn(folder,'ro'))as db:
            check(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'failed SQLite integrity check')
            check(binding(db)==digest(identity),'wrong owner or transferred project, use app backup')
    else:check(read(folder/names[2])['binding']==digest(identity),'wrong JSON owner')
    return dict(format=FORMAT,owner=identity['owner'],files={n:sha((folder/n).read_bytes())for n in names})

def sync(path):
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

def record(root,manifest,stream):
    """Read only owner-managed metadata. No app code is loaded."""
    if 'app.db'in manifest['files']:
        with closing(conn(root,'ro'))as db:
            count=db.execute('SELECT count(*) FROM janus_reviews').fetchone()[0]
            rows=(json.loads(r[0])for r in db.execute('SELECT body FROM janus_reviews ORDER BY rowid DESC'))
            latest,event=anchors(rows)
    else:
        reviews=read(root/'app.json')['reviews']
        count=len(reviews)
        latest,event=anchors(reversed(reviews))
    stream.seek(0)
    return {**manifest,'verification':dict(schema='janus.recovery/1',reviews=count,latest=latest,
        lastRecordedEvent=event,bytes=os.fstat(stream.fileno()).st_size,
        sha256=hashlib.file_digest(stream,'sha256').hexdigest())}

def anchors(rows):
    latest=event=None
    for r in rows:
        if latest is None:latest=r['id']
        for verb in ('undo','adopt'):
            if r.get(verb):
                e=r[verb]
                if event is None or e['base']+1>event['revision']:
                    event=dict(review=r['id'],action=verb,id=e['id'],revision=e['base']+1)
                break
    return latest,event

def backup(project,path):
    src=Path(project).resolve(strict=True)
    out=Path(path).absolute()
    check(not out.parent.resolve().is_relative_to(src),'back up outside the workspace')
    names=members(read(src/'identity.json'))
    check({p.name for p in src.iterdir()}==set(names)and all(
        (src/n).is_file()and not(src/n).is_symlink()for n in names),
        'use a closed, checkpointed v1 project with only registration files')
    with open(src/'identity.json','rb')as lock,tempfile.TemporaryDirectory(dir=out.parent)as d:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('project busy, close clients before backup')
        root=Path(d)
        for name in names:
            if name=='app.db':
                with closing(conn(src,'ro'))as db,closing(sqlite3.connect(root/name))as dst:
                    db.backup(dst)
            else:shutil.copyfile(src/name,root/name)
        manifest=validate(root)
        with open(root/'snapshot','x+b')as f:
            os.fchmod(f.fileno(),0o600)
            with zipfile.ZipFile(f,'w')as z:
                z.writestr('manifest',json.dumps(manifest))
                for name in names:z.write(root/name,name)
            f.flush();os.fsync(f.fileno())
            proof=record(root,manifest,f)
        os.link(root/'snapshot',out)
        sync(out.parent)
    return proof

def restore(path,destination=None,expected=None):
    dst=Path(destination).absolute()if destination is not None else None
    check(dst is None or not os.path.lexists(dst),'restore requires a new path')
    with open(path,'rb')as stream,zipfile.ZipFile(stream)as z,tempfile.TemporaryDirectory(dir=dst.parent if dst else None)as d:
        root=Path(d)/'new'
        root.mkdir(mode=0o700)
        manifest=json.loads(z.read('manifest'))
        names=members(json.loads(z.read('identity.json')))
        check(sorted(z.namelist())==sorted(['manifest',*names]),'unexpected backup members')
        for name in names:
            with open(root/name,'xb')as f:
                os.fchmod(f.fileno(),0o600)
                f.write(z.read(name))
                if dst:f.flush();os.fsync(f.fileno())
        check(validate(root)==manifest,'damaged backup')
        proof=record(root,manifest,stream)
        if expected is not None:
            previous=read(expected)
            check(previous.get('verification',{}).get('schema')=='janus.recovery/1','expected an independent RC8 recovery record')
            check(previous==proof,'wrong recovery point, compare owner, digest and event before restoring')
        if dst:
            sync(root)
            check(not os.path.lexists(dst),'destination changed')
            root.rename(dst)
            sync(dst.parent)
        return proof
