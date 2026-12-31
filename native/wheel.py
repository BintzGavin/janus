"""Build offline without package tools. Repack the exact RC10 modules retained by RC11."""
from pathlib import Path
import hashlib,zipfile,base64,sys
here=Path(__file__).resolve().parent
sdk=here.parent/'sdk'
name='swirlcreative_janus_local'
version='0.2.0rc10+bridge.1'
info=f'{name}-{version}.dist-info'
files={name+'/__init__.py':(here/'__init__.py').read_bytes()}
for part in ('codec','owner','service'):
        filename='janus_'+part+'.py'
        b=(sdk/filename).read_bytes()
        files[name+'/'+filename]=b.replace(b'from janus_',b'from .janus_')
files[info+'/NOTICE.md']=(sdk/'NOTICE.md').read_bytes()
files[info+'/WHEEL']=b'Wheel-Version: 1.0\nGenerator: Janus-private\nRoot-Is-Purelib: true\nTag: py3-none-any\n'
files[info+'/METADATA']=f"""Metadata-Version: 2.1
Name: swirlcreative-janus-local
Version: {version}
Summary: Private local Janus service client and cooperating SQLite owner
Requires-Python: >=3.12,<3.13

Proposed import namespace only. Evaluation on Linux x86-64.
""".encode()
def digest(b):
    return base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip('=')
files[info+'/RECORD']=(''.join(f'{k},sha256={digest(v)},{len(v)}\n'for k,v in sorted(files.items()))+info+'/RECORD,,\n').encode()
p=Path(sys.argv[1])/f'{name}-{version}-py3-none-any.whl'
with zipfile.ZipFile(p,'x')as z:
    for k,v in sorted(files.items()):
        entry=zipfile.ZipInfo(k,(2026,1,1,0,0,0))
        entry.external_attr=0o100600<<16
        z.writestr(entry,v,zipfile.ZIP_DEFLATED,9)
print(p,hashlib.sha256(p.read_bytes()).hexdigest())
