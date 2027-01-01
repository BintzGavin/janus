#include "storage_handler.hpp"
#include <cerrno>
#include <cstdio>
#include <iostream>
#include <vector>
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

using janus::Json;
namespace {
[[noreturn]] void fail(){throw std::runtime_error("native dispatch storage failure");}
struct FD{
 int n;
 explicit FD(int x):n(x){if(n<0)fail();}
 ~FD(){if(n>=0)::close(n);}
 FD(const FD&)=delete;FD&operator=(const FD&)=delete;
 void close_checked(){int x=n;n=-1;if(::close(x)!=0)fail();}
};
void sync_fd(int fd){while(::fsync(fd)!=0){if(errno!=EINTR)fail();}}
void regular(int fd){struct stat st{};if(::fstat(fd,&st)!=0||!S_ISREG(st.st_mode))fail();}
struct Lock{
 FD fd;
 explicit Lock(const std::string&path):fd(::open((path+".lock").c_str(),O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600)){
  regular(fd.n);while(::flock(fd.n,LOCK_EX)!=0){if(errno!=EINTR)fail();}
 }
};
Json load(const std::string&path){
 FD fd(::open(path.c_str(),O_RDONLY|O_CLOEXEC|O_NOFOLLOW));regular(fd.n);
 std::string s;char b[8192];
 for(;;){auto n=::read(fd.n,b,sizeof b);if(n<0){if(errno==EINTR)continue;fail();}if(!n)break;if(std::size_t(n)>janus::storage_limit-s.size())fail();s.append(b,std::size_t(n));}
 janus::storage_detail::utf8(s);janus::storage_detail::no_negative_zero(s);
 auto j=Json::parse(s);janus::storage_detail::value(j);return j;
}
void publish(const std::string&path,const Json&db,const std::string&mode){
 auto text=db.dump()+"\n";if(text.size()>janus::storage_limit)fail();
 std::string pattern=path+".tmp.XXXXXX";std::vector<char> tmp(pattern.begin(),pattern.end());tmp.push_back(0);
 FD fd(::mkstemp(tmp.data()));
 try{
  std::size_t at=0;while(at<text.size()){auto n=::write(fd.n,text.data()+at,text.size()-at);if(n<0){if(errno==EINTR)continue;fail();}if(!n)fail();at+=std::size_t(n);}
  sync_fd(fd.n);fd.close_checked();
  if(mode=="before")::_exit(90); // unpublished same-directory temporary file
  if(::rename(tmp.data(),path.c_str())!=0)fail();
  const auto slash=path.find_last_of('/');const auto dir=slash==std::string::npos?".":slash==0?"/":path.substr(0,slash);
  FD parent(::open(dir.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC));sync_fd(parent.n);parent.close_checked();
  if(mode=="after")::_exit(91); // published durably, response lost
 }catch(...){::unlink(tmp.data());throw;}
}
void business(const Json&old,const Json&next){
 if(old.obj().size()!=2||next.obj().size()!=2)fail();
 auto rev=old.at("revision").num(),newrev=next.at("revision").num();
 if(rev<0||newrev<0)fail();
 if(old!=next&&(rev>=9007199254740991LL||newrev!=rev+1))fail();
 const auto&a=old.at("jobs").arr(),&b=next.at("jobs").arr();if(a.size()!=b.size())fail();
 for(std::size_t i=0;i<a.size();++i){
  if(a[i].obj().size()!=3||b[i].obj().size()!=3||a[i].at("id")!=b[i].at("id")||a[i].at("priority")!=b[i].at("priority")||
     !std::holds_alternative<bool>(a[i].at("assigned").v)||!std::holds_alternative<bool>(b[i].at("assigned").v))fail();
  if(b[i].at("id").str().empty()||b[i].at("priority").num()<0)fail();
 }
}
std::string advance(const Json&j){
 const auto s=j.str();int64_t n=0;auto r=std::from_chars(s.data(),s.data()+s.size(),n);
 if(r.ec!=std::errc()||r.ptr!=s.data()+s.size()||n<0||n>=9007199254740991LL)fail();
 return std::to_string(n+1);
}
}
int main(int argc,char**argv){
 if(argc!=3)return 64;
 const std::string path=argv[1],mode=argv[2];
 try{
  if(mode=="peer"){
   Lock lock(path);auto db=load(path);
   auto&west=db["west"];auto&jobs=std::get<Json::Array>(west["state"]["jobs"].v);
   jobs.at(0)["priority"]=7; // independent ordinary application writer; unchanged revision/stamp
   publish(path,db,"normal");return 0;
  }
  if(mode!="normal"&&mode!="before"&&mode!="after")return 64;
  janus::serve_executable_storage(std::cin,std::cout,[&]()->Json{
   Lock lock(path);return load(path).at("west");
  },[&](const Json&prior,const Json&next)->bool{
   Lock lock(path);auto db=load(path);const auto&now=db.at("west");
   if(now!=prior)return false;
   business(now.at("state"),next.at("state"));
   Json newWest=next;newWest["stamp"]=advance(now.at("stamp"));
   db["west"]=std::move(newWest);publish(path,db,mode);return true;
  });
  return 0;
 }catch(...){std::cerr<<"native dispatch storage failure\n";return 1;}
}
