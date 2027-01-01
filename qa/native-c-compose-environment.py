"""Actual hostile caller environment control for the trusted native launcher."""
import json,pathlib,sys
def exercise(w,lib,launcher,config,owner,expected,journal,run):
    hostile=w/'hostile';hostile.mkdir();marker=w/'intercepted'
    for name in ('realpath','dirname','python3','sh'):
        f=hostile/name
        f.write_text('#!/bin/sh\nprintf intercepted > '+str(marker)+'\nexit 91\n')
        f.chmod(0o700)
    (hostile/'sitecustomize.py').write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("intercepted")\n')
    preload=w/'preload.c'
    preload.write_text('#include <stdio.h>\n__attribute__((constructor)) static void hit(void){FILE*f=fopen('+json.dumps(str(marker))+',"w");if(f){fputs("intercepted",f);fclose(f);}}\n')
    so=w/'preload.so';run(['gcc','-shared','-fPIC',preload,'-o',so])
    harness=w/'environment.c'
    harness.write_text(r'''#define _POSIX_C_SOURCE 200809L
#include "janus.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
int main(int argc,char **argv){
 if(argc!=6)return 64;
 if(setenv("PATH",argv[4],1)||setenv("LD_PRELOAD",argv[5],1)||setenv("LD_LIBRARY_PATH",argv[4],1)||
    setenv("PYTHONPATH",argv[4],1)||setenv("PYTHONHOME",argv[4],1)||setenv("JANUS_TEST_AMBIENT_SECRET","synthetic-only",1))return 65;
 janus_compose_session*s=NULL;if(janus_compose_open(&s,argv[1],argv[2],argv[3]))return 66;
 janus_reply r=janus_compose_state(s);int code=r.code;
 if(!r.code)puts(r.text);else fprintf(stderr,"%s\n",r.text);
 janus_compose_close(s);
 if(strcmp(getenv("PATH"),argv[4])||strcmp(getenv("LD_PRELOAD"),argv[5]))return 67;
 return code;
}
''')
    envexe=w/'environment'
    run(['gcc','-std=c11','-I'+str(lib),harness,'-L'+str(lib),'-l:libjanus_local.so.1','-Wl,-rpath,'+str(lib),'-o',envexe])
    before=journal()
    clean=run([envexe,launcher,config,owner,hostile,so])
    assert json.loads(clean.stdout)==expected and not marker.exists() and journal()==before
    checkenv=w/'inspect-env.py'
    checkenv.write_text('#!'+sys.executable+'\nimport os,sys,json\nassert dict(os.environ)=={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"},dict(os.environ)\nsys.stdin.buffer.read();print(json.dumps({"owner":sys.argv[3],"op":"state","result":{"revision":17}}))\n')
    checkenv.chmod(0o700)
    assert json.loads(run([envexe,checkenv,config,owner,hostile,so]).stdout)=={"revision":17}
    assert not marker.exists()
    print('hostile caller PATH/LD_PRELOAD/PYTHONPATH/credentials isolated; actual state and clean child environment PASS')
