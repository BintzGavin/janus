#define _POSIX_C_SOURCE 200809L
#include "wire.h"
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

/* One private, synchronous connection. Never reconnect or replay here. */
struct Link { int fd; int64_t deadline; size_t remaining; int reading; };
void wire_drop(struct Link *s) {
    if (s) { if (s->fd>=0) close(s->fd); free(s); }
}
static int64_t now_ms(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) return -1;
    return t.tv_sec*1000LL+t.tv_nsec/1000000;
}
static int ready(int fd,short ev,int64_t until) {
    struct pollfd p={fd,ev,0};
    for (;;) {
        int64_t now=now_ms();
        if (now<0 || now>=until) return 0;
        int n=poll(&p,1,(int)(until-now));
        if (n<0 && errno==EINTR) continue;
        return n>0 && (p.revents & ev);
    }
}
int wire_dial(const unsigned char *path,size_t n,struct Link **out) {
    struct sockaddr_un a={.sun_family=AF_UNIX};
    if (!n || n>=sizeof a.sun_path || path[0]!='/' || memchr(path,0,n)) return 1;
    memcpy(a.sun_path,path,n);
    int fd=socket(AF_UNIX,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);
    if (fd<0) return 1;
    /* Refuse a saturated backlog instead of retrying. */
    if (connect(fd,(struct sockaddr *)&a,sizeof a)) {close(fd);return 1;}
    struct Link *s=calloc(1,sizeof *s);
    if (!s) {close(fd);return 1;}
    s->fd=fd; *out=s; return 0;
}
/* Each native call returns up to one ABI buffer. Only a complete line ends
   in LF. A continuation can only read from this exchange, never send. */
static int lost(struct Link *s) {
    if (s->fd>=0) close(s->fd);
    s->fd=-1;
    return 1;
}
int wire_next(struct Link *s,unsigned char *dst,size_t cap,size_t *written) {
    if (!s->reading || s->fd<0 || !cap) return lost(s);
    size_t used=0;
    while (used<cap) {
        if (!ready(s->fd,POLLIN,s->deadline)) return lost(s);
        size_t room=cap-used;
        if (room>s->remaining) room=s->remaining;
        ssize_t k=recv(s->fd,dst+used,room,0);
        if (k<0 && (errno==EINTR || errno==EAGAIN)) continue;
        if (k<=0) return lost(s);
        const unsigned char *lf=memchr(dst+used,'\n',(size_t)k);
        used+=(size_t)k;
        s->remaining-=(size_t)k;
        if (lf) {
            if (lf!=dst+used-1) return lost(s);
            s->reading=0;
            break;
        }
        if (!s->remaining) return lost(s);
    }
    *written=used;
    return 0;
}
/* Empty input is only used to receive the greeting. */
int wire_exchange(struct Link *s,const unsigned char *src,size_t n,
                  unsigned char *dst,size_t cap,size_t *written) {
    int64_t start=now_ms();
    if (s->reading || s->fd<0 || start<0 || n>1048576) return lost(s);
    s->deadline=start+5000;
    while (n) {
        if (!ready(s->fd,POLLOUT,s->deadline)) return lost(s);
        ssize_t k=send(s->fd,src,n,MSG_NOSIGNAL);
        if (k<0 && (errno==EINTR || errno==EAGAIN)) continue;
        if (k<=0) return lost(s);
        src+=k; n-=(size_t)k;
    }
    s->reading=1;
    s->remaining=8388608;
    return wire_next(s,dst,cap,written);
}
