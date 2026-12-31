"""Check an RC14 ZIP against the independent record digest. Integrity only. No payload execution."""
from pathlib import Path
import hashlib,json,sys,zipfile,io
def sha(b):return hashlib.sha256(b).hexdigest()
def pin(b):return dict(sha256=sha(b),bytes=len(b))
def require(ok,msg):
    if not ok:raise ValueError(msg)
def verify(path,record,digest):
    data=Path(record).read_bytes()
    require(sha(data)==digest,'release record digest mismatch')
    r=json.loads(data)
    require(r['format']=='janus.release/1'and r['version']=='0.2.0-rc.14','wrong version')
    package=Path(path).read_bytes()
    require(dict(pin(package),name='Janus-Linux-RC14.zip')==r['archive'],'archive digest mismatch')
    with zipfile.ZipFile(io.BytesIO(package))as z:
        names=z.namelist()
        require(len(names)==len(set(names))==r['members'],'unexpected or duplicate entries')
        require(all(n.startswith('JanusLocal/')and all(segment not in ('','.','..')for segment in n.split('/'))for n in names),'unexpected path')
        files={n.split('/',1)[1]:z.read(n)for n in names}
    checks=files.pop('SHA256SUMS')
    require(pin(checks)==r['checksums']and checks==''.join(sha(b)+'  '+n+'\n'for n,b in sorted(files.items())).encode(),'checksums mismatch')
    encoded=files.pop('MANIFEST.json')
    require(pin(encoded)==r['inventory'],'inventory mismatch')
    m=json.loads(encoded)
    require(m['sourceRevision']==r['sourceRevision']==files['SOURCE_REVISION'].decode().strip()and m['version']==r['version'],'identity mismatch')
    require({k:pin(b)for k,b in files.items()}==m['files']and 'tools/distribute.py'in files,'incomplete inventory')
    require(pin(files['tools/verify.py'])==r['verifier'],'verifier mismatch')
    installer=files['janus-'+r['version']+'.pyz']
    require(pin(installer)==r['installer'],'installer mismatch')
    with zipfile.ZipFile(io.BytesIO(installer))as z:
        require(len(z.namelist())==len(m['insideInstaller'])and {n:pin(z.read(n))for n in z.namelist()}==m['insideInstaller'],'installer inventory')
        release=json.loads(z.read('release.json'))
        require(z.read('__main__.py')==files['tools/install.py']and release['sourceRevision']==m['sourceRevision'],'installer source differs')
        for n,h in {**release['clients'],**release['keys'],**release['peer']}.items():
            require(z.read(n)==files[n]and sha(z.read(n))==h,'client payload differs')
        for n,h in release['files'].items():
            require(z.read(n)==files['sdk/'+n]and sha(z.read(n))==h,'runtime source differs')
    print('Verified',r['version'],len(names),'entries, inventory, checksums and installed sources. No authentication or approval inferred.')
if __name__=='__main__':
    if len(sys.argv)!=4:raise SystemExit('usage: verify.py ZIP RECORD TRUSTED_RECORD_SHA256')
    try:verify(*sys.argv[1:])
    except Exception as exc:raise SystemExit(str(exc))
