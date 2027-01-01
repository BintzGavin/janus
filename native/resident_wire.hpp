#pragma once
#include <algorithm>
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <unistd.h>
namespace janus {
using Deadline=std::chrono::steady_clock::time_point;
inline constexpr char resident_ready[]="{\"ready\":true}\n";
inline constexpr size_t resident_limit=1048576;
inline Deadline resident_end(){return std::chrono::steady_clock::now()+std::chrono::seconds(5);}
inline void resident_wait(int fd,short event,Deadline end){
 for(;;){auto now=std::chrono::steady_clock::now();if(now>=end)throw std::runtime_error("resident deadline");
  auto ms=std::chrono::duration_cast<std::chrono::milliseconds>(end-now).count();int timeout=(int)std::max<int64_t>(1,ms);
  pollfd p{fd,event,0};int rc=poll(&p,1,timeout);if(rc<0&&errno==EINTR)continue;
  if(rc>0&&((p.revents&event)||(event==POLLIN&&(p.revents&POLLHUP))))return;
  throw std::runtime_error("resident stream unavailable");
 }
}
// Keep the application's SIGPIPE disposition. Block only on this owning thread
// during a bounded pipe write, and consume only a newly generated EPIPE signal.
inline ssize_t resident_write(int fd,const char*p,size_t n){
 sigset_t set,old,pending;sigemptyset(&set);sigaddset(&set,SIGPIPE);
 if(pthread_sigmask(SIG_BLOCK,&set,&old))throw std::runtime_error("resident signal mask");
 if(sigpending(&pending)){pthread_sigmask(SIG_SETMASK,&old,nullptr);throw std::runtime_error("resident pending signal");}
 bool already=sigismember(&pending,SIGPIPE)==1;ssize_t rc=write(fd,p,n);int saved=errno;
 if(rc<0&&saved==EPIPE&&!already){timespec zero{0,0};while(sigtimedwait(&set,nullptr,&zero)<0&&errno==EINTR){}}
 if(pthread_sigmask(SIG_SETMASK,&old,nullptr))throw std::runtime_error("resident restore signal mask");
 errno=saved;return rc;
}
inline std::string resident_frame(size_t limit,Deadline end){
 std::string line;char block[8192];
 while(line.size()<limit){resident_wait(STDIN_FILENO,POLLIN,end);size_t room=std::min(sizeof block,limit-line.size());ssize_t k=read(STDIN_FILENO,block,room);
  if(k<0&&(errno==EINTR||errno==EAGAIN))continue;if(k<=0)throw std::runtime_error("resident reply incomplete");
  const char* lf=(const char*)memchr(block,'\n',(size_t)k);if(lf&&lf!=block+k-1)throw std::runtime_error("unsolicited resident reply");
  line.append(block,(size_t)k);if(lf)return line;
 }
 throw std::runtime_error("resident reply too large");
}
inline std::string resident_exchange(const std::string&request){
 Deadline end=resident_end();size_t off=0;
 while(off<request.size()){resident_wait(STDOUT_FILENO,POLLOUT,end);size_t room=std::min<size_t>(4096,request.size()-off);ssize_t n=resident_write(STDOUT_FILENO,request.data()+off,room);
  if(n<0&&(errno==EINTR||errno==EAGAIN))continue;if(n<=0)throw std::runtime_error("resident write failed");off+=(size_t)n;
 }
 return resident_frame(resident_limit-(sizeof resident_ready-1),end);
}
}
