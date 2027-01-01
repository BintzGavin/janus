#pragma once
#include "resident_wire.hpp"
#include <fcntl.h>
#include <spawn.h>
#include <sys/wait.h>
namespace janus {
struct ComposeFd{
 int fd=-1;
 ComposeFd()=default;ComposeFd(const ComposeFd&)=delete;ComposeFd& operator=(const ComposeFd&)=delete;
 ~ComposeFd(){close();}
 void close(){if(fd>=0){::close(fd);fd=-1;}}
};
inline void compose_pipe(ComposeFd& reader,ComposeFd& writer){
 int p[2];if(pipe2(p,O_CLOEXEC))throw std::runtime_error("compose pipe");
 reader.fd=p[0];writer.fd=p[1];
 // Standard descriptors may be closed in an embedding application.
 for(auto f:{&reader,&writer})if(f->fd<3){
  int n=fcntl(f->fd,F_DUPFD_CLOEXEC,3);if(n<0)throw std::runtime_error("compose pipe descriptor");
  f->close();f->fd=n;
 }
}
inline void compose_nonblocking(int fd){
 int flags=fcntl(fd,F_GETFL);if(flags<0||fcntl(fd,F_SETFL,flags|O_NONBLOCK))throw std::runtime_error("compose pipe mode");
}
struct ComposeSpawn{
 posix_spawn_file_actions_t actions;posix_spawnattr_t attr;bool have_attr=false;
 ComposeSpawn(){if(posix_spawn_file_actions_init(&actions))throw std::runtime_error("compose spawn action");
  if(posix_spawnattr_init(&attr)){posix_spawn_file_actions_destroy(&actions);throw std::runtime_error("compose spawn attributes");}
  have_attr=true;
 }
 ~ComposeSpawn(){if(have_attr)posix_spawnattr_destroy(&attr);posix_spawn_file_actions_destroy(&actions);}
 void dup(int src,int dest){if(posix_spawn_file_actions_adddup2(&actions,src,dest))throw std::runtime_error("compose spawn pipe");}
};
struct ComposeChild{
 pid_t pid=-1;
 ~ComposeChild(){
  if(pid>0){
   // The unreaped direct child keeps the process-group identity reserved.
   kill(-pid,SIGKILL);kill(pid,SIGKILL);int status;
   while(waitpid(pid,&status,0)<0&&errno==EINTR){}
  }
 }
 bool reaped(int&status){
  auto r=waitpid(pid,&status,WNOHANG);
  if(r==pid){pid=-1;return true;}
  if(r<0&&errno!=EINTR){pid=-1;throw std::runtime_error("compose child wait");}
  return false;
 }
};
inline int compose_ms(Deadline end){
 auto now=std::chrono::steady_clock::now();if(now>=end)throw std::runtime_error("compose child deadline");
 return (int)std::max<int64_t>(1,std::chrono::duration_cast<std::chrono::milliseconds>(end-now).count());
}
inline std::string compose_exchange(const std::string& launcher,const std::string& config,const std::string& owner,const std::string& request){
 auto end=resident_end();
 ComposeFd inread,inwrite,outread,outwrite,errread,errwrite;
 compose_pipe(inread,inwrite);compose_pipe(outread,outwrite);compose_pipe(errread,errwrite);
 compose_nonblocking(inwrite.fd);compose_nonblocking(outread.fd);compose_nonblocking(errread.fd);
 ComposeSpawn spawn;spawn.dup(inread.fd,STDIN_FILENO);spawn.dup(outwrite.fd,STDOUT_FILENO);spawn.dup(errwrite.fd,STDERR_FILENO);
 // The trusted bridge receives only its three protocol streams.
 if(posix_spawn_file_actions_addclosefrom_np(&spawn.actions,3))throw std::runtime_error("compose descriptor isolation");
 if(posix_spawnattr_setflags(&spawn.attr,POSIX_SPAWN_SETPGROUP)||posix_spawnattr_setpgroup(&spawn.attr,0))
  throw std::runtime_error("compose process group");
 char *args[]={const_cast<char*>(launcher.c_str()),const_cast<char*>("compose-decision"),const_cast<char*>(config.c_str()),const_cast<char*>(owner.c_str()),nullptr};
 ComposeChild child;
 char path[]="PATH=/usr/bin:/bin",lang[]="LANG=C.UTF-8";
 char *env[]={path,lang,nullptr};
 pid_t pid=-1;if(posix_spawn(&pid,launcher.c_str(),&spawn.actions,&spawn.attr,args,env))throw std::runtime_error("compose launch");
 child.pid=pid;
 inread.close();outwrite.close();errwrite.close();
 std::string result;size_t offset=0,diagnostics=0;
 char block[8192];
 while(inwrite.fd>=0||outread.fd>=0||errread.fd>=0){
  pollfd fds[]={{inwrite.fd,POLLOUT,0},{outread.fd,POLLIN,0},{errread.fd,POLLIN,0}};
  int rc=poll(fds,3,compose_ms(end));if(rc<0&&errno==EINTR)continue;if(rc<=0)throw std::runtime_error("compose child deadline");
  if(fds[0].revents){
   if(!(fds[0].revents&POLLOUT))throw std::runtime_error("compose request pipe");
   ssize_t n=resident_write(inwrite.fd,request.data()+offset,std::min<size_t>(4096,request.size()-offset));
   if(n<0&&(errno==EINTR||errno==EAGAIN)){}else if(n<=0)throw std::runtime_error("compose request write");
   else {offset+=(size_t)n;if(offset==request.size())inwrite.close();}
  }
  for(int i=1;i<=2;i++)if(fds[i].revents){
   auto& fd=i==1?outread:errread;
   if(!(fds[i].revents&(POLLIN|POLLHUP)))throw std::runtime_error("compose response pipe");
   ssize_t n=read(fd.fd,block,sizeof block);
   if(n<0&&(errno==EINTR||errno==EAGAIN))continue;
   if(n<0)throw std::runtime_error("compose response read");
   if(!n){fd.close();continue;}
   if(i==1){if((size_t)n>resident_limit-result.size())throw std::runtime_error("compose response bound");result.append(block,(size_t)n);}
   else {diagnostics+=(size_t)n;if(diagnostics>65536)throw std::runtime_error("compose diagnostic bound");}
  }
 }
 int status=0;
 while(!child.reaped(status)){int ms=compose_ms(end);poll(nullptr,0,std::min(ms,10));}
 compose_ms(end);
 if(!WIFEXITED(status)||WEXITSTATUS(status)||offset!=request.size())throw std::runtime_error("compose unconfirmed exit");
 if(result.empty()||result.back()!='\n'||result.find('\n')!=result.size()-1||result.find('\r')!=std::string::npos)throw std::runtime_error("compose response framing");
 return result;
}
}
