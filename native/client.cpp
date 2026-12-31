#include "janus.h"
#include "value.hpp"
extern "C" {
#include "wire.h"
}
#include <cstring>
#include <fstream>
#include <memory>
#include <algorithm>

using J=janus::Json;
using A=J::Array;
using S=std::string;
struct janus_session {
    Link *link=nullptr;
    S owner, text;
    int64_t seq=0;
    void retire(){wire_drop(link);link=nullptr;}
    ~janus_session(){retire();}
};

namespace {
void check(bool valid){if(!valid)throw std::invalid_argument("invalid Janus message");}
bool empty(const J& x){return std::holds_alternative<std::nullptr_t>(x.v);}
constexpr int64_t limit=9007199254740991LL;
bool ascii(const S& x){
    return std::all_of(x.begin(),x.end(),[](unsigned char c){return c<=127;});
}
void utf8(const S& s){
    for(size_t i=0;i<s.size();){
        unsigned c=(unsigned char)s[i++];
        if(c<128)continue;
        check(c>=194 && c<=244);
        unsigned n=c<224?1:c<240?2:3;
        unsigned v=c&(127>>(n+1));
        for(unsigned j=0;j<n;j++){
            check(i<s.size());
            unsigned t=(unsigned char)s[i++];
            check((t&192)==128);
            v=(v<<6)|(t&63);
        }
        check(v>=(n==1?128u:n==2?2048u:65536u) && v<=0x10ffff && !(v>=0xd800&&v<=0xdfff));
    }
}
void validate(const J& x){
    if(auto p=std::get_if<int64_t>(&x.v))check(*p>=-limit&&*p<=limit);
    if(auto p=std::get_if<A>(&x.v))for(auto& y:*p)validate(y);
    if(auto p=std::get_if<J::Object>(&x.v))for(auto& y:*p){check(ascii(y.first));validate(y.second);}
}
S input(const char *v){check(v&&*v);S s(v);utf8(s);return s;}
S key(const char *v){S s=input(v);check(ascii(s)&&s.size()<=128);return s;}
S hexid(S x,size_t n=64){
    check(x.size()==n && x.find_first_not_of("0123456789abcdef")==S::npos);
    return x;
}
template<size_t N> void copyid(char (&out)[N],const S& s){
    hexid(s,N-1);std::memcpy(out,s.c_str(),N);
}
J exchange_frame(janus_session& s,const S& msg){
    unsigned char block[65536];
    size_t n=0;
    check(!wire_exchange(s.link,(const unsigned char*)msg.data(),msg.size(),block,sizeof block,&n));
    S line;
    for(;;){
        check(n>0);
        line.append((const char*)block,n);
        if(line.back()=='\n')break;
        check(!wire_next(s.link,block,sizeof block,&n));
    }
    utf8(line);
    J v=J::parse(line);
    validate(v);
    check(v.at("owner").str()==s.owner&&v.at("protocol").str()=="janus.ipc/1");
    return v;
}
janus_reply fail(int code,const char* message){
    janus_reply r{};r.winner=-1;r.code=code;r.text=message;return r;
}
template<class Make>
janus_reply call(janus_session *s,const char *op,Make make,
                 const char *action=nullptr,const char *requestKey=nullptr){
    if(!s||!s->link)return fail(JANUS_CLOSED,"open a new session with the original owner");
    bool dispatched=false;
    try{
        const A args=make();
        S name(op);
        check(s->seq<limit);
        J q=J::Object{{"protocol","janus.ipc/1"},{"owner",s->owner},{"seq",s->seq+1},
                      {"op",name},{"args",args}};
        S line=q.dump()+"\n";
        check(line.size()<=1048576);
        ++s->seq;
        dispatched=true;
        const J reply=exchange_frame(*s,line);
        check(reply.obj().size()==4 && reply.at("seq").num()==s->seq);
        if(reply.has("error")){
            s->text=reply.at("error").str();
            return fail(JANUS_REMOTE,s->text.c_str());
        }
        const J& v=reply.at("result");
        const J *payload=&v;
        janus_reply r{};r.winner=-1;
        if(name=="history")v.arr();
        else if(name=="state")v.obj();
        else {
            copyid(r.review,v.at("id").str());
            if(name=="inspect" || name=="approveKeyed" || name=="undoKeyed")
                check(args[0]==v.at("id"));
            if(name=="inspect")check(v.at("owner").str()==s->owner);
            if(name=="approveKeyed")check(v.at("index")==args[1]&&v.at("status").str()=="adopted");
            if(name=="undoKeyed")check(v.at("status").str()=="reversed");
            if(v.has("winner")&&!empty(v.at("winner"))){
                auto w=v.at("winner").num();
                check(w>=0&&w<256);r.winner=(int)w;
            }
            if(action){
                if(!v.has("requests")||!v.at("requests").has(action)||
                   v.at("requests").at(action).str()!=requestKey||!v.has(action)||empty(v.at(action)))
                    return fail(JANUS_NO_RECEIPT,"no confirmed receipt for this request key");
                payload=&v.at(action);
                copyid(r.receipt,payload->at("id").str());
                if(S(action)=="undo"){
                    copyid(r.parent,payload->at("parent").str());
                    check(payload->at("parent")==v.at("adopt").at("id"));
                }else check(empty(payload->at("parent")));
            }else if(v.has("receipt")&&!empty(v.at("receipt")))
                copyid(r.receipt,v.at("receipt").str());
            if(name=="approveKeyed" || name=="undoKeyed")check(r.receipt[0]);
        }
        s->text=payload->dump();
        r.text=s->text.c_str();
        return r;
    }catch(...){
        if(!dispatched)return fail(JANUS_INVALID,"invalid arguments or request too large, not sent");
        s->retire();
        return fail(JANUS_UNCONFIRMED,"unconfirmed reply, stop writes and inspect the same owner");
    }
}
}
extern "C" {
int janus_open(janus_session **out,const char *target,const char *expected){
    if(!out)return JANUS_INVALID;
    *out=nullptr;
    try{
        auto s=std::make_unique<janus_session>();
        s->owner=input(expected);
        check(target&&*target);
        std::ifstream f(target,std::ios::binary);
        S bytes(65537,0);
        f.read(bytes.data(),bytes.size());
        check(f.eof()&&!f.bad()&&f.gcount()<=65536);
        bytes.resize(f.gcount());utf8(bytes);
        J d=J::parse(bytes);
        check(d.obj().size()==3&&d.at("schema").str()=="janus.target/1"&&d.at("owner").str()==s->owner);
        S path=d.at("socket").str();
        if(wire_dial((const unsigned char*)path.data(),path.size(),&s->link))return JANUS_CONNECT;
        try{check(exchange_frame(*s,"").obj().size()==2);}
        catch(...){return JANUS_CONNECT;}
        *out=s.release();return JANUS_OK;
    }catch(...){return JANUS_INVALID;}
}
void janus_close(janus_session *s){delete s;}
janus_reply janus_state(janus_session*s){return call(s,"state",[]{return A{};});}
janus_reply janus_history(janus_session*s){return call(s,"history",[]{return A{};});}
janus_reply janus_resume(janus_session*s){return call(s,"resume",[]{return A{};});}
janus_reply janus_inspect(janus_session*s,const char*id){
    return call(s,"inspect",[&]{return A{hexid(input(id))};});
}
janus_reply janus_review(janus_session*s,const char*choices,const char*metric,const char*order){
    return call(s,"review",[&]{
        S m=input(metric),o=input(order);
        check(ascii(m)&&(o=="min"||o=="max"));
        S raw=input(choices);check(raw.size()<=1048576);
        J v=J::parse(raw);validate(v);
        check(!v.arr().empty()&&v.arr().size()<=256);
        for(auto& item:v.arr())item.obj();
        return A{v,m,o};
    });
}
janus_reply janus_approve(janus_session*s,const char*id,int index,const char*k){
    return call(s,"approveKeyed",[&]{
        check(index>=0&&index<256);return A{hexid(input(id)),index,key(k)};
    });
}
janus_reply janus_undo(janus_session*s,const char*id,const char*k,const char*parent){
    return call(s,"undoKeyed",[&]{
        check(key(k)!=key(parent));return A{hexid(input(id)),key(k),key(parent)};
    });
}
janus_reply janus_recover(janus_session*s,const char*id,const char*action,const char*k){
    return call(s,"inspect",[&]{
        S a=input(action);check(a=="adopt"||a=="undo");key(k);return A{hexid(input(id))};
    },action,k);
}
}
