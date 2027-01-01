#include "janus.h"
#include "value.hpp"
#include "resident_wire.hpp"
#include "compose_child.hpp"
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
    bool resident=false,active=true;
    void retire(){active=false;wire_drop(link);link=nullptr;}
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
void resident_review_fields(const J&v,const A&args,const S&op){
    hexid(v.at("id").str());check(v.at("revision").num()>=0);
    const auto& quotes=v.at("quotes").arr();check(!quotes.empty()&&quotes.size()<=256);for(auto &q:quotes)q.obj();
    const auto& w=v.at("winner");const auto& i=v.at("index");const auto& receipt=v.at("receipt");
    if(!empty(w))check(w.num()>=0&&(size_t)w.num()<quotes.size());
    if(!empty(i))check(i.num()>=0&&(size_t)i.num()<quotes.size());if(!empty(receipt))hexid(receipt.str(),32);
    const S status=v.at("status").str(),metric=v.at("metric").str(),order=v.at("order").str();check(!metric.empty()&&(order=="min"||order=="max"));
    check(status=="prepared"||status=="adopted"||status=="reversed");check(status=="prepared"?(empty(i)&&empty(receipt)):(!empty(i)&&!empty(receipt)));
    if(op=="review")check(status=="prepared"&&metric==args[1].str()&&order==args[2].str()&&quotes.size()==args[0].arr().size());
}
void resident_receipt_fields(const J&v,const J&receipt,const S&action){
    bool undo=action=="undo";const S id=v.at("id").str();hexid(receipt.at("id").str(),32);
    check(receipt.at("key").str()==(undo?"hu":"ha")+id.substr(0,30));
    // An inspect response contains the latest card and both action receipts.
    // Cross-check their IDs before confirming either requested action.
    const S status=v.at("status").str();const J& adopt=v.at("adopt");
    hexid(adopt.at("id").str(),32);
    if(status=="adopted"){
        check(!undo&&v.at("receipt")==adopt.at("id")&&empty(v.at("undo")));
    }else if(status=="reversed"){
        const J& reversal=v.at("undo");hexid(reversal.at("id").str(),32);
        check(v.at("receipt")==reversal.at("id")&&reversal.at("parent")==adopt.at("id"));
    }else check(false);
    check(receipt.at("base").num()==v.at("revision").num()+(undo?1:0));receipt.at("state").obj();
    if(undo){check(empty(receipt.at("input"))&&empty(receipt.at("quote")));hexid(receipt.at("parent").str(),32);}
    else{check(empty(receipt.at("parent")));const auto idx=(size_t)v.at("index").num();check(receipt.at("input")==v.at("inputs").arr().at(idx)&&receipt.at("quote")==v.at("quotes").arr().at(idx));}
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
    if(!s||(s->resident?!s->active:!s->link))return fail(JANUS_CLOSED,"open a new session with the original owner");
    bool dispatched=false;
    try{
        const A args=make();
        S name(op);
        if(!s->resident)check(s->seq<limit);
        J q=s->resident?J(J::Object{{"op",name},{"args",args}}):J(J::Object{{"protocol","janus.ipc/1"},{"owner",s->owner},{"seq",s->seq+1},{"op",name},{"args",args}});
        S line=q.dump()+"\n";check(line.size()<=1048576);
        if(s->resident)s->active=false;else ++s->seq;
        dispatched=true;
        J reply;
        if(s->resident){
            S row=janus::resident_exchange(line);utf8(row);reply=J::parse(row);validate(reply);check(reply.obj().size()==1);
        }else{reply=exchange_frame(*s,line);check(reply.obj().size()==4&&reply.at("seq").num()==s->seq);}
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
            if(s->resident)resident_review_fields(v,args,name);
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
                if(s->resident)resident_receipt_fields(v,*payload,action);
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
        if(s->resident)s->active=true;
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
int janus_open_resident(janus_session **out,const char *target,const char *expected){
    if(!out)return JANUS_INVALID;*out=nullptr;
    try{
        auto s=std::make_unique<janus_session>();s->owner=input(expected);
        const S label=input(target);check(label[0]=='/');
        try{check(janus::resident_frame(sizeof janus::resident_ready-1,janus::resident_end())==janus::resident_ready);}
        catch(...){return JANUS_CONNECT;}
        s->resident=true;*out=s.release();return JANUS_OK;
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

struct janus_compose_session {
    S launcher,config,owner,text;
    bool active=true;
};
namespace {
S compose_key(const char*k){
    S s=key(k);
    check(std::all_of(s.begin(),s.end(),[](unsigned char c){return c>=32&&c<=126;}));
    return s;
}
void compose_receipt(const J&v,const A&args,const S&op,janus_reply&r){
    const S id=args[0].str();
    const S action=op=="approve"?"adopt":op=="undo"?"undo":args[1].str();
    const bool undo=action=="undo";
    copyid(r.review,id);copyid(r.receipt,v.at("id").str());
    check(v.at("key").str()==(undo?"hu":"ha")+id.substr(0,30));
    int64_t base=v.at("base").num();check(base>=0&&base<limit);
    check(v.at("state").at("revision").num()==base+1);
    if(undo){
        check(empty(v.at("input"))&&empty(v.at("quote")));
        copyid(r.parent,v.at("parent").str());check(S(r.receipt)!=S(r.parent));
        if(op=="undo")check(v.at("parent")==args[3]);
    }else{
        check(empty(v.at("parent")));
        auto idx=v.at("input").at("index").num();check(idx>=0&&idx<256);
        hexid(v.at("input").at("pin").str());
        check(std::get<bool>(v.at("quote").at("eligible").v));
        if(op=="approve")check(idx==args[1].num());
    }
}
template<class Make> janus_reply compose_call(janus_compose_session*s,const char*op,Make make){
    if(!s||!s->active)return fail(JANUS_CLOSED,"open a new saved-decision session with the original owner");
    bool dispatched=false;
    try{
        const A args=make();S name(op);
        S line=J(J::Object{{"op",name},{"args",args}}).dump()+"\n";
        check(line.size()<=janus::resident_limit);
        dispatched=true;s->active=false;
        S row=janus::compose_exchange(s->launcher,s->config,s->owner,line);
        utf8(row);J reply=J::parse(row);validate(reply);
        check(reply.obj().size()==3&&reply.at("owner").str()==s->owner&&reply.at("op").str()==name);
        const J& v=reply.at("result");janus_reply r{};r.winner=-1;
        if(name=="state")check(v.at("revision").num()>=0);
        else if(name=="inspect"){
            check(v.at("owner").str()==s->owner&&v.at("id")==args[0]);
            resident_review_fields(v,args,name);
            copyid(r.review,v.at("id").str());hexid(v.at("pin").str());
            if(!empty(v.at("winner")))r.winner=(int)v.at("winner").num();
            if(!empty(v.at("receipt")))copyid(r.receipt,v.at("receipt").str());
        }else if(name=="evidence"){
            check(v.at("spec").at("schema").str()=="compose.json/1"&&!v.at("variants").arr().empty());
            copyid(r.review,args[0].str());
        }else compose_receipt(v,args,name,r);
        s->text=v.dump();r.text=s->text.c_str();s->active=true;return r;
    }catch(...){
        if(!dispatched)return fail(JANUS_INVALID,"invalid saved-decision arguments, not sent");
        return fail(JANUS_UNCONFIRMED,"unconfirmed saved decision; stop writes and inspect or recover on original owner");
    }
}
}
extern "C" {
int janus_compose_open(janus_compose_session **out,const char*l,const char*c,const char*owner){
    if(!out)return JANUS_INVALID;*out=nullptr;
    try{
        auto s=std::make_unique<janus_compose_session>();s->launcher=input(l);s->config=input(c);s->owner=input(owner);
        check(s->launcher[0]=='/'&&s->config[0]=='/'&&s->launcher.size()<=4096&&s->config.size()<=4096&&s->owner.size()<=4096);
        *out=s.release();return JANUS_OK;
    }catch(...){return JANUS_INVALID;}
}
void janus_compose_close(janus_compose_session*s){delete s;}
janus_reply janus_compose_state(janus_compose_session*s){return compose_call(s,"state",[]{return A{};});}
janus_reply janus_compose_inspect(janus_compose_session*s,const char*id){return compose_call(s,"inspect",[&]{return A{hexid(input(id))};});}
janus_reply janus_compose_evidence(janus_compose_session*s,const char*id){return compose_call(s,"evidence",[&]{return A{hexid(input(id))};});}
janus_reply janus_compose_approve(janus_compose_session*s,const char*id,int index,const char*k){
    return compose_call(s,"approve",[&]{check(index>=0&&index<256);return A{hexid(input(id)),index,compose_key(k)};});
}
janus_reply janus_compose_recover(janus_compose_session*s,const char*id,const char*action,const char*k){
    return compose_call(s,"recover",[&]{S a=input(action);check(a=="adopt"||a=="undo");return A{hexid(input(id)),a,compose_key(k)};});
}
janus_reply janus_compose_undo(janus_compose_session*s,const char*id,const char*k,const char*approval,const char*parent){
    return compose_call(s,"undo",[&]{S a=compose_key(k),b=compose_key(approval);check(a!=b);return A{hexid(input(id)),a,b,hexid(input(parent),32)};});
}
}
