"""Compile Janus Pipe with the exact local Portal 1.15.0 toolchain."""
import sys,tempfile,shutil,subprocess as sp,os,json,hashlib
from pathlib import Path
here=Path(__file__).resolve().parent
def build(compiler,dest):
    compiler=compiler.resolve()
    summary=json.loads(sp.check_output([compiler,'support','--cc','gcc']))
    if not summary['ok'] or summary['version']['source_sha256']!='45376f6c935f2bcc6db4fdb28d0b89d48ad250cdd11f3eb8a381209ce2b2c679':
        raise ValueError('expected the full Portal 1.15.0 source profile')
    if dest.exists():raise FileExistsError('use a new output path')
    with tempfile.TemporaryDirectory() as d:
        d=Path(d)
        # Only this scratch bridge uses the file layout required by the 1.15.0 graph loader.
        shutil.copytree(here/'native',d/'native')
        shutil.copyfile(here/'native-spec.json',d/'native-spec.json')
        (d/'src').mkdir()
        for src in (here/'src').glob('*.portal'):
            (d/'src'/src.with_suffix('.live').name).write_text(src.read_text().replace('use "protocol.portal"', 'use "protocol.live"'))
        manifest=json.loads((here/'portal.json').read_text())
        manifest['entry']=str(Path(manifest['entry']).with_suffix('.live'))
        (d/'livetick.json').write_text(json.dumps(manifest))
        def cmd(*args):sp.check_call([compiler,*args],cwd=d)
        cmd('native','prepare','--project',d,'--spec','native-spec.json','--out','prep')
        cmd('native','verify','--project',d,'--receipt','prep/receipt.json')
        cmd('build','--opt','O2','--native-receipt','prep/receipt.json')
        data=(d/'.live/bin/januspipe').read_bytes()
        if data[:4]!=b'\x7fELF':raise ValueError('expected Linux executable')
        dest.parent.mkdir(exist_ok=True)
        with dest.open('xb')as f:
            f.write(data)
            os.fchmod(f.fileno(),0o700)
        print(dest.name,hashlib.sha256(data).hexdigest())
    return summary
if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('python3 -BS build.py /absolute/path/to/portal')
    build(Path(sys.argv[1]),here/'bin/januspipe')
