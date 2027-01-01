#include "storage_handler.hpp"
#include <cassert>
#include <sstream>
#include <streambuf>
using janus::Json;
int main(){
 const auto readframe=std::string("{\"op\":\"read\",\"args\":[]}\n");
 const auto commitframe=std::string("{\"op\":\"commit\",\"args\":[{\"state\":{\"label\":\"caf\\u00e9 \\ud83d\\ude00\",\"min\":-9007199254740991},\"opaque\":\"-0\"},{\"state\":{},\"meta\":{}}]}\n");
 int reads=0,commits=0;
 auto read=[&]()->Json{++reads;return Json::Object{{"state",Json::Object{{"text","café 😀"},{"max",int64_t(9007199254740991LL)}}}};};
 auto commit=[&](const Json&p,const Json&n)->bool{++commits;assert(p.at("opaque").str()=="-0"&&p.at("state").at("min").num()==-9007199254740991LL&&p.at("state").at("label").str()=="café 😀"&&n.has("meta"));return true;};
 auto reject=[](auto&&fn){bool failed=false;try{fn();}catch(const std::exception&){failed=true;}assert(failed);};
 assert(Json::parse(janus::handle_storage_frame(readframe,read,commit)).at("result").at("state").at("max").num()==9007199254740991LL);
 assert(janus::handle_storage_frame(commitframe,read,commit)=="{\"result\":true}\n");
 assert(janus::handle_storage_frame(commitframe,read,[](const Json&,const Json&){return false;})=="{\"result\":false}\n");
 std::vector<std::string> bad={readframe+"x",readframe+"\n","{\"op\":\"read\",\"args\":[]}","{\"op\":\"read\",\"args\":[]}\r\n","\xef\xbb\xbf"+readframe,
  "{\"op\":\"read\",\"\\u006f\\u0070\":\"commit\",\"args\":[]}\n",
  "{\"op\":\"read\",\"args\":[],\"extra\":0}\n","{\"op\":\"read\",\"args\":{}}\n","{\"op\":\"read\",\"args\":[0]}\n","{\"op\":\"run\",\"args\":[]}\n",
  "{\"op\":\"commit\",\"args\":[{},{}]}\n","{\"op\":\"commit\",\"args\":[{\"state\":{}},{\"state\":{}}]}\n"};
 auto numeric=[&](const std::string&v){return "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":"+v+"}},{\"state\":{},\"meta\":{}}]}\n";};
 for(auto v:{"9007199254740992","-9007199254740992","-0","1.25","1e2","1e999","NaN","01","\"\\ud800\"","{\"x\":1,\"\\u0078\":2}"})bad.push_back(numeric(v));
 for(auto v:{"\xc0\x80","\xed\xa0\x80","\xf4\x90\x80\x80","\xe2\x82"})bad.push_back(numeric(std::string("\"")+v+"\""));
 bad.push_back(numeric(std::string(65,'[')+"0"+std::string(65,']')));bad.push_back(std::string(janus::storage_limit+1,'x'));
 for(const auto&b:bad)reject([&]{janus::handle_storage_frame(b,read,commit);});
 assert(reads==1&&commits==1);
 for(const Json&j:std::vector<Json>{Json::Object{},Json::Object{{"state",Json::Object{{"x",int64_t(9007199254740992LL)}}}},Json::Object{{"state",Json::Object{{"x",std::string("\xc0\x80")}}}},Json::Object{{"state",Json::Object{{"x",std::string(janus::storage_limit,'x')}}}}})
  reject([&]{janus::handle_storage_frame(readframe,[&]()->Json{return j;},commit);});
 std::istringstream input(commitframe);std::ostringstream out;
 reject([&]{janus::serve_executable_storage(input,out,read,[&](const Json&,const Json&)->bool{++commits;throw std::runtime_error("no ack");});});assert(out.str().empty()&&commits==2);
 std::istringstream extra(readframe+"x");std::ostringstream empty;
 reject([&]{janus::serve_executable_storage(extra,empty,read,commit);});assert(empty.str().empty()&&reads==1);
 struct Short:std::streambuf{std::streamsize xsputn(const char*,std::streamsize n)override{return n-1;}}buf;
 std::istringstream good(readframe);std::ostream broken(&buf);reject([&]{janus::serve_executable_storage(good,broken,read,commit);});assert(reads==2);
}
