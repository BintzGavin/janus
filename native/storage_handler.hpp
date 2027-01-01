#pragma once
#include "value.hpp"
#include <functional>
#include <istream>
#include <ostream>
#include <type_traits>

namespace janus {
inline constexpr std::size_t storage_limit=8u*1024u*1024u;
namespace storage_detail {
[[noreturn]] inline void fail(){throw std::runtime_error("invalid storage frame/value");}
inline void utf8(const std::string&s){
 for(std::size_t i=0;i<s.size();){
  unsigned c=(unsigned char)s[i++];if(c<0x80)continue;
  unsigned n=0,lo=0x80,hi=0xbf;
  if(c>=0xc2&&c<=0xdf)n=1;
  else if(c>=0xe0&&c<=0xef){n=2;if(c==0xe0)lo=0xa0;if(c==0xed)hi=0x9f;}
  else if(c>=0xf0&&c<=0xf4){n=3;if(c==0xf0)lo=0x90;if(c==0xf4)hi=0x8f;}
  else fail();
  if(n>s.size()-i)fail();
  unsigned d=(unsigned char)s[i++];if(d<lo||d>hi)fail();
  for(unsigned j=1;j<n;++j){d=(unsigned char)s[i++];if(d<0x80||d>0xbf)fail();}
 }
}
inline void no_negative_zero(const std::string&s){
 bool quoted=false,escaped=false;
 for(std::size_t i=0;i<s.size();++i){
  char c=s[i];
  if(quoted){if(escaped)escaped=false;else if(c=='\\')escaped=true;else if(c=='"')quoted=false;}
  else if(c=='"')quoted=true;
  else if(c=='-'&&i+1<s.size()&&s[i+1]=='0')fail();
 }
}
inline bool object(const Json&j){return std::holds_alternative<Json::Object>(j.v);}
inline void value(const Json&j,unsigned depth=0){
 if(depth>64)fail();
 if(auto n=std::get_if<int64_t>(&j.v)){if(*n<-9007199254740991LL||*n>9007199254740991LL)fail();}
 else if(auto s=std::get_if<std::string>(&j.v))utf8(*s);
 else if(auto a=std::get_if<Json::Array>(&j.v))for(const auto&v:*a)value(v,depth+1);
 else if(auto o=std::get_if<Json::Object>(&j.v))for(const auto&[k,v]:*o){utf8(k);value(v,depth+1);}
}
inline void snapshot(const Json&j,bool meta=false){
 if(!object(j)||!j.has("state")||!object(j.at("state"))||((meta||j.has("meta"))&&(!j.has("meta")||!object(j.at("meta")))))fail();
}
}
template<class Read,class Commit>
std::string handle_storage_frame(const std::string&frame,Read&& read,Commit&& commit){
 static_assert(std::is_same_v<std::decay_t<std::invoke_result_t<Read&>>,Json>,"read callback must return Json");
 static_assert(std::is_same_v<std::decay_t<std::invoke_result_t<Commit&,const Json&,const Json&>>,bool>,"commit callback must return bool");
 using namespace storage_detail;
 if(frame.empty()||frame.size()>storage_limit||frame.back()!='\n'||frame.find('\n')!=frame.size()-1||frame.find('\r')!=std::string::npos)fail();
 utf8(frame);no_negative_zero(frame);
 const auto request=Json::parse(frame.substr(0,frame.size()-1));value(request);
 if(!object(request)||request.obj().size()!=2||!request.has("op")||!request.has("args")||!std::holds_alternative<std::string>(request.at("op").v)||!std::holds_alternative<Json::Array>(request.at("args").v))fail();
 const auto op=request.at("op").str();const auto&args=request.at("args").arr();
 Json result;
 if(op=="read"&&args.empty()){result=std::invoke(read);value(result);snapshot(result);}
 else if(op=="commit"&&args.size()==2){snapshot(args[0]);snapshot(args[1],true);result=Json(std::invoke(commit,args[0],args[1]));}
 else fail();
 auto out=Json(Json::Object{{"result",std::move(result)}}).dump()+"\n";
 if(out.size()>storage_limit)fail();
 return out;
}
template<class Read,class Commit>
void serve_executable_storage(std::istream& in,std::ostream& out,Read&& read,Commit&& commit){
 std::string frame;char block[8192];
 for(;;){
  in.read(block,sizeof block);const auto n=in.gcount();
  if(n<0||std::size_t(n)>storage_limit-frame.size())storage_detail::fail();
  frame.append(block,std::size_t(n));
  if(in.bad()||(!in.eof()&&in.fail()))throw std::runtime_error("storage input failure");
  if(in.eof())break;
 }
 const auto output=handle_storage_frame(frame,std::forward<Read>(read),std::forward<Commit>(commit));
 out.write(output.data(),std::streamsize(output.size()));out.flush();
 if(!out)throw std::runtime_error("storage reply failure");
}
}
