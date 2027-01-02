#pragma once
#include <variant>
#include <vector>
#include <map>
#include <string>
#include <stdexcept>
#include <cctype>
#include <cstdint>
#include <charconv>
namespace janus {
struct Json {
 using Object=std::map<std::string,Json>; using Array=std::vector<Json>;
 std::variant<std::nullptr_t,bool,int64_t,std::string,Array,Object> v;
 Json():v(nullptr){} Json(bool b):v(b){} Json(int n):v(int64_t(n)){} Json(int64_t n):v(n){} Json(const char*s):v(std::string(s)){} Json(std::string s):v(std::move(s)){} Json(Array a):v(std::move(a)){} Json(Object o):v(std::move(o)){}
 bool operator==(const Json& b)const{return v==b.v;} bool operator!=(const Json&b)const{return !(*this==b);}
 const Object& obj()const{return std::get<Object>(v);} Object& obj(){return std::get<Object>(v);} const Array& arr()const{return std::get<Array>(v);}
 std::string str()const{return std::get<std::string>(v);} int64_t num()const{return std::get<int64_t>(v);}
 bool has(const std::string& k)const{return std::holds_alternative<Object>(v)&&obj().count(k);}
 const Json& at(const std::string&k)const{return obj().at(k);}
 Json& operator[](const std::string&k){return obj()[k];}
 static std::string quote(const std::string&s){std::string r="\"";const char*h="0123456789abcdef";for(unsigned char c:s){if(c=='"'||c=='\\'){r+='\\';r+=c;}else if(c<32){r+="\\u00";r+=h[c>>4];r+=h[c&15];}else r+=c;}return r+'"';}
 std::string dump()const{
 if(std::holds_alternative<std::nullptr_t>(v))return "null";
 if(auto x=std::get_if<bool>(&v))return *x?"true":"false";
 if(auto x=std::get_if<int64_t>(&v))return std::to_string(*x);
 if(auto x=std::get_if<std::string>(&v))return quote(*x);
 std::string r; if(auto x=std::get_if<Array>(&v)){r="[";for(auto&i:*x){if(r.size()>1)r+=',';r+=i.dump();}return r+']';}
 r="{";for(auto&[k,j]:obj()){if(r.size()>1)r+=',';r+=quote(k)+":"+j.dump();}return r+'}';}
 static Json parse(const std::string& s);
};
struct Parser{
 const std::string&s;size_t p=0;[[noreturn]]void fail(){throw std::runtime_error("invalid bounded integer JSON");}
 void ws(){while(p<s.size()&&(s[p]==' '||s[p]=='\n'||s[p]=='\t'||s[p]=='\r'))++p;}
 bool take(char c){ws();if(p<s.size()&&s[p]==c){++p;return true;}return false;}
 int hex(){if(p>=s.size())fail();char c=s[p++];if(c>='0'&&c<='9')return c-'0';if(c>='a'&&c<='f')return c-'a'+10;if(c>='A'&&c<='F')return c-'A'+10;fail();}
 int code(){int n=0;for(int i=0;i<4;i++)n=n*16+hex();return n;}
 void utf(std::string&r,int n){if(n<128)r+=char(n);else if(n<2048){r+=char(192|(n>>6));r+=char(128|(n&63));}else if(n<65536){r+=char(224|(n>>12));r+=char(128|((n>>6)&63));r+=char(128|(n&63));}else{r+=char(240|(n>>18));r+=char(128|((n>>12)&63));r+=char(128|((n>>6)&63));r+=char(128|(n&63));}}
 std::string string(){if(!take('"'))fail();std::string r;while(p<s.size()){unsigned char c=s[p++];if(c=='"')return r;if(c<32)fail();if(c!='\\'){r+=c;continue;}if(p>=s.size())fail();switch(s[p++]){case '"':r+='"';break;case '\\':r+='\\';break;case '/':r+='/';break;case 'b':r+='\b';break;case 'f':r+='\f';break;case 'n':r+='\n';break;case 'r':r+='\r';break;case 't':r+='\t';break;case 'u':{int n=code();if(n>=0xd800&&n<=0xdbff){if(p+2>s.size()||s[p++]!='\\'||s[p++]!='u')fail();int m=code();if(m<0xdc00||m>0xdfff)fail();n=65536+((n-0xd800)<<10)+(m-0xdc00);}else if(n>=0xdc00&&n<=0xdfff)fail();utf(r,n);break;}default:fail();}}fail();}
 Json val(int depth=0){if(depth>64)fail();ws();if(p>=s.size())fail();if(s[p]=='"')return string();if(take('{')){Json::Object o;if(!take('}')){do{auto k=string();if(!take(':')||o.count(k))fail();o.emplace(k,val(depth+1));}while(take(','));if(!take('}'))fail();}return o;}if(take('[')){Json::Array a;if(!take(']')){do{a.push_back(val(depth+1));}while(take(','));if(!take(']'))fail();}return a;}
 for(auto word:{"null","true","false"}){std::string w=word;if(s.compare(p,w.size(),w)==0){p+=w.size();return w=="null"?Json():Json(w=="true");}}
 size_t st=p;if(s[p]=='-')++p;if(p>=s.size()||!isdigit((unsigned char)s[p]))fail();if(s[p]=='0')++p;else while(p<s.size()&&isdigit((unsigned char)s[p]))++p;int64_t n;auto r=std::from_chars(s.data()+st,s.data()+p,n);if(r.ec!=std::errc()||r.ptr!=s.data()+p)fail();return n;}
};
inline Json Json::parse(const std::string&s){if(s.size()>16*1024*1024)throw std::runtime_error("JSON size bound");Parser p{s};Json j=p.val();p.ws();if(p.p!=s.size())p.fail();return j;}
}
