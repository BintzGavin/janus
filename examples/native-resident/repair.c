#define _POSIX_C_SOURCE 200809L
#include "janus.h"
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
static int intent(const char*owner,const char*id){int dir=open(".",O_RDONLY|O_DIRECTORY);if(dir<0)return 0;int fd=openat(dir,"repair-intent",O_WRONLY|O_CREAT|O_EXCL,0600);char b[512];int n=snprintf(b,sizeof b,"%s %s 0 adopt-test undo-test\n",owner,id);size_t off=0;int ok=fd>=0&&n>0&&(size_t)n<sizeof b;while(ok&&off<(size_t)n){ssize_t z=write(fd,b+off,(size_t)n-off);if(z<0&&errno==EINTR)continue;if(z<=0){ok=0;break;}off+=(size_t)z;}if(ok&&fsync(fd))ok=0;if(fd>=0&&close(fd))ok=0;if(ok&&fsync(dir))ok=0;close(dir);return ok;}
#define REQUIRE(q) do{if(!(q)){fprintf(stderr,"failure line %d code %d\n",__LINE__,r.code);goto fail;}}while(0)
int main(int argc,char**argv){if(argc!=3)return 64;janus_session*s=NULL;int open_code=janus_open_resident(&s,argv[1],argv[2]);if(open_code){fprintf(stderr,"open %d\n",open_code);return open_code;}char id[65],ad[33],un[33];janus_reply r=janus_state(s);REQUIRE(!r.code);r=janus_review(s,"[{\"hours\":3},{\"hours\":7},{\"hours\":13}]","scheduled","max");REQUIRE(!r.code&&r.winner==1);strcpy(id,r.review);r=janus_inspect(s,id);REQUIRE(!r.code);r=janus_resume(s);REQUIRE(!r.code&&!strcmp(r.review,id));REQUIRE(intent(argv[2],id));r=janus_approve(s,id,0,"adopt-test");REQUIRE(!r.code);strcpy(ad,r.receipt);r=janus_recover(s,id,"adopt","adopt-test");REQUIRE(!r.code&&!strcmp(r.receipt,ad));r=janus_state(s);REQUIRE(!r.code);r=janus_undo(s,id,"undo-test","adopt-test");REQUIRE(!r.code);strcpy(un,r.receipt);r=janus_recover(s,id,"undo","undo-test");REQUIRE(!r.code&&!strcmp(r.receipt,un)&&!strcmp(r.parent,ad));r=janus_state(s);REQUIRE(!r.code);fprintf(stderr,"review=%s adoption=%s reversal=%s\n",id,ad,un);janus_close(s);return 0;fail:janus_close(s);return 1;}
