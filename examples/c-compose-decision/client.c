#include "janus.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
int main(int argc,char **argv){
 if(argc<5)return 64;
 janus_compose_session *s=NULL;
 int rc=janus_compose_open(&s,argv[1],argv[2],argv[3]);if(rc)return rc;
 janus_reply r={0};const char *op=argv[4];
 if(!strcmp(op,"state")&&argc==5)r=janus_compose_state(s);
 else if(!strcmp(op,"inspect")&&argc==6)r=janus_compose_inspect(s,argv[5]);
 else if(!strcmp(op,"evidence")&&argc==6)r=janus_compose_evidence(s,argv[5]);
 else if(!strcmp(op,"approve")&&argc==8){char *end=NULL;errno=0;long i=strtol(argv[6],&end,10);if(errno||end==argv[6]||*end||i<0||i>=256){janus_compose_close(s);return 64;}r=janus_compose_approve(s,argv[5],(int)i,argv[7]);}
 else if(!strcmp(op,"recover")&&argc==8)r=janus_compose_recover(s,argv[5],argv[6],argv[7]);
 else if(!strcmp(op,"undo")&&argc==9)r=janus_compose_undo(s,argv[5],argv[6],argv[7],argv[8]);
 else {janus_compose_close(s);return 64;}
 rc=r.code;
 if(!rc)puts(r.text);else{
  fprintf(stderr,"%s\n",r.text);
  if(rc!=JANUS_INVALID&&janus_compose_state(s).code!=JANUS_CLOSED){janus_compose_close(s);return 65;}
 }
 janus_compose_close(s);return rc;
}
