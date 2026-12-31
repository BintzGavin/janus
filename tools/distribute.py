"""Deterministic offline release. No Git, signing material or live application required."""
from inventory import *
def distribute(where):
    entries,inventory=members()
    entries['MANIFEST.json']=inventory
    entries['SHA256SUMS']=''.join(pin(b)['sha256']+'  '+n+'\n'for n,b in sorted(entries.items())).encode()
    where.mkdir(mode=0o700)
    dest=where/ARCHIVE
    with zipfile.ZipFile(dest,'x')as z:
        for name,data in sorted(entries.items()):
            info=zipfile.ZipInfo(ROOT+name,(2026,1,1,0,0,0))
            info.external_attr=0o100600<<16
            z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    record=dict(format='janus.release/1',version=VERSION,archive=dict(pin(dest.read_bytes()),name=ARCHIVE),
        sourceRevision=json.loads(inventory)['sourceRevision'],inventory=pin(inventory),checksums=pin(entries['SHA256SUMS']),
        installer=pin(entries[PACKAGE]),verifier=pin(entries['tools/verify.py']),members=len(entries),
        profile='private supervised Linux x86-64 local',authorization=None,signature='none')
    (where/RECORD).write_bytes(encode(record))
    print(dest,len(entries),record['archive'])
    print(RECORD,pin(encode(record)))
if __name__=='__main__':distribute(Path(sys.argv[1]))
