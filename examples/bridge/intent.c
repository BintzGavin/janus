/* One explicitly approved choice, with a caller-owned intent saved before
   dispatch. Run from a trusted private directory. Recovery is read-only. */
#define _POSIX_C_SOURCE 200809L
#include "janus.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
static int safe(const char *s,size_t n){
    return s&&*s&&strlen(s)<=n&&strspn(s,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")==strlen(s);
}
int main(int argc,char **argv){
    int apply=argc==8&&!strcmp(argv[4],"approve");
    if((!apply&&!(argc==5&&!strcmp(argv[4],"recover")))||!safe(argv[3],80)||!safe(argv[2],80)){
        fputs("intent TARGET OWNER RECORD approve REVIEW INDEX KEY\n"
              "intent TARGET OWNER RECORD recover\n",stderr);
        return 64;
    }
    char review[65]={0},key[129]={0};
    int index=-1;
    if(apply){
        char *end;
        errno=0;
        long n=strtol(argv[6],&end,10);
        if(!*argv[6]||*end||errno||n<0||n>255||strlen(argv[5])!=64||
           strspn(argv[5],"0123456789abcdef")!=64||!safe(argv[7],128))return 64;
        index=(int)n;
        strcpy(review,argv[5]);
        strcpy(key,argv[7]);
    }else{
        FILE *file=fopen(argv[3],"r");
        char owner[81],num[4],extra;
        if(!file){perror("read intent");return 1;}
        int fields=fscanf(file,"%80s %64s %3[0-9] %128s %c",owner,review,num,key,&extra);
        int ok=fields==4&&!ferror(file)&&!strcmp(owner,argv[2])&&strlen(review)==64&&safe(key,128)&&atoi(num)<=255;
        fclose(file);
        if(!ok){fputs("inspect the original record and owner\n",stderr);return 1;}
        index=atoi(num);
    }
    janus_session *s=NULL;
    int status=janus_open(&s,argv[1],argv[2]);
    if(status){fprintf(stderr,"open failed (%d)\n",status);return status;}
    if(apply){
        int dir=open(".",O_RDONLY|O_DIRECTORY);
        int fd=dir<0?-1:openat(dir,argv[3],O_WRONLY|O_CREAT|O_EXCL,0600);
        char line[320];
        int len=snprintf(line,sizeof line,"%s %s %d %s\n",argv[2],review,index,key);
        int ok=fd>=0&&len>0&&(size_t)len<sizeof line&&write(fd,line,len)==len&&fsync(fd)==0;
        if(fd>=0&&close(fd))ok=0;
        if(dir>=0){if(fsync(dir))ok=0;close(dir);}
        if(!ok){fputs("No dispatch. Preserve existing records and recover first.\n",stderr);janus_close(s);return 65;}
    }
    janus_reply r=apply?janus_approve(s,review,index,key):janus_recover(s,review,"adopt",key);
    if(r.code==JANUS_OK)puts(r.text);
    else fprintf(stderr,"%s (%d). Stop writes and check the original owner.\n",r.text,r.code);
    janus_close(s);
    return r.code;
}
