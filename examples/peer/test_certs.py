"""Synthetic fixtures only. Create a temporary set under a new private subdirectory."""
import subprocess,os
from pathlib import Path
def create(folder):
    root=Path(folder)
    root.mkdir(mode=0o700)
    def run(*args):
        subprocess.run(['openssl',*args],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True)
    def new(name):
        run('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-256','-out',name+'.key')
    new('ca')
    run('req','-new','-x509','-key','ca.key','-out','ca.pem','-days','1','-subj','/CN=Disposable Janus Local Demo',
        '-addext','basicConstraints=critical,CA:true','-addext','keyUsage=critical,keyCertSign,cRLSign')
    for serial,name in enumerate(['server','observer','planner','decider','unenrolled'],10):
        new(name)
        run('req','-new','-key',name+'.key','-subj','/CN=local-'+name,'-out','leaf.csr')
        ext='basicConstraints=critical,CA:false\nkeyUsage=critical,digitalSignature\nextendedKeyUsage='
        ext+='serverAuth\nsubjectAltName=IP:127.0.0.1' if name=='server' else 'clientAuth'
        (root/'ext').write_text(ext+'\n')
        run('x509','-req','-in','leaf.csr','-CA','ca.pem','-CAkey','ca.key','-set_serial',str(serial),'-days','1','-extfile','ext','-out',name+'.pem')
    for name in ['ca.key','ext','leaf.csr']:(root/name).unlink()
if __name__=='__main__':
    import sys
    os.umask(0o077);create(sys.argv[1])
