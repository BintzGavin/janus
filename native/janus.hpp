#ifndef JANUS_LOCAL_CPP_1
#define JANUS_LOCAL_CPP_1

#include "janus.h"
#include <memory>
#include <string>
#include <string_view>
#include <utility>

namespace janus::local {

enum class Code : int {
    ok=JANUS_OK, invalid=JANUS_INVALID, connect=JANUS_CONNECT,
    remote=JANUS_REMOTE, unconfirmed=JANUS_UNCONFIRMED,
    no_receipt=JANUS_NO_RECEIPT, closed=JANUS_CLOSED
};
enum class Order { min, max };
enum class Action { adopt, undo };

// All bytes are owned. A reply remains valid across calls, moves of the
// session, and close. Text is JSON on success, a diagnostic otherwise.
struct Reply {
    Code code=Code::closed;
    int winner=-1;
    std::string review, receipt, parent, text;
    [[nodiscard]] bool ok() const noexcept { return code==Code::ok; }
};

struct UndoKeys {
    std::string_view reversal;
    std::string_view approval;
};

class Session {
    struct Deleter {
        void operator()(janus_session* s) const noexcept { janus_close(s); }
    };
    std::unique_ptr<janus_session,Deleter> handle_;
    Code open_code_=Code::closed;

    static bool input(std::string_view value) noexcept {
        return !value.empty() && value.size()<=1048576 &&
               value.find('\0')==std::string_view::npos;
    }
    static Reply invalid() {
        return {Code::invalid,-1,{},{},{},"invalid input (not sent)"};
    }
    static Reply closed() {
        return {Code::closed,-1,{},{},{},"open a new session with the original owner"};
    }

    template<class Call> Reply invoke(Call&& call) {
        if(!handle_) return closed();
        // Once dispatched the operation may have committed. Never retry.
        // Copying a response can allocate; fail closed even if that throws.
        try {
            const janus_reply raw=call(handle_.get());
            Reply out{static_cast<Code>(raw.code),raw.winner,
                      raw.review,raw.receipt,raw.parent,raw.text?raw.text:""};
            if(out.code!=Code::ok && out.code!=Code::invalid) close();
            return out;
        } catch(...) {
            close();
            throw;
        }
    }

public:
    Session() noexcept=default;
    ~Session()=default;
    Session(const Session&)=delete;
    Session& operator=(const Session&)=delete;
    Session(Session&& other) noexcept
        :handle_(std::move(other.handle_)),open_code_(std::exchange(other.open_code_,Code::closed)) {}
    Session& operator=(Session&& other) noexcept {
        if(this!=&other) {
            handle_=std::move(other.handle_);
            open_code_=std::exchange(other.open_code_,Code::closed);
        }
        return *this;
    }

    // Only inside the existing supervised resident application. The original
    // owner is pinned by the supervisor; this consumes its ready greeting.
    // Do not start two residents on the same stdin/stdout or move to another
    // thread. The supervisor owns/reaps the child processes.
    [[nodiscard]] static Session open_resident(std::string_view absolute_target,
                                                std::string_view original_owner) {
        Session result;
        if(!input(absolute_target)||!input(original_owner)||absolute_target.front()!='/') {
            result.open_code_=Code::invalid;
            return result;
        }
        const std::string target(absolute_target),owner(original_owner);
        janus_session* raw=nullptr;
        result.open_code_=static_cast<Code>(janus_open_resident(&raw,target.c_str(),owner.c_str()));
        result.handle_.reset(raw);
        return result;
    }
    [[nodiscard]] Code open_code() const noexcept { return open_code_; }
    // Logical handle only, not a live provider reachability guarantee.
    [[nodiscard]] bool has_handle() const noexcept { return bool(handle_); }
    void close() noexcept { handle_.reset(); }

    [[nodiscard]] Reply state() { return invoke(janus_state); }
    [[nodiscard]] Reply history() { return invoke(janus_history); }
    [[nodiscard]] Reply resume() { return invoke(janus_resume); }

    [[nodiscard]] Reply review(std::string_view choices_json,std::string_view metric,Order order) {
        if(!handle_) return closed();
        if(!input(choices_json)||!input(metric)||(order!=Order::min&&order!=Order::max)) return invalid();
        const std::string choices(choices_json),name(metric);
        return invoke([&](janus_session* s){
            return janus_review(s,choices.c_str(),name.c_str(),order==Order::min?"min":"max");
        });
    }
    [[nodiscard]] Reply inspect(std::string_view review_id) {
        if(!handle_) return closed();
        if(!input(review_id)) return invalid();
        const std::string id(review_id);
        return invoke([&](janus_session* s){return janus_inspect(s,id.c_str());});
    }
    [[nodiscard]] Reply approve(std::string_view review_id,int selected_index,std::string_view approval_key) {
        if(!handle_) return closed();
        if(!input(review_id)||!input(approval_key)||selected_index<0||selected_index>=256) return invalid();
        const std::string id(review_id),key(approval_key);
        return invoke([&](janus_session* s){return janus_approve(s,id.c_str(),selected_index,key.c_str());});
    }
    [[nodiscard]] Reply recover(std::string_view review_id,Action action,std::string_view request_key) {
        if(!handle_) return closed();
        if(!input(review_id)||!input(request_key)||(action!=Action::adopt&&action!=Action::undo)) return invalid();
        const std::string id(review_id),key(request_key);
        return invoke([&](janus_session* s){
            return janus_recover(s,id.c_str(),action==Action::adopt?"adopt":"undo",key.c_str());
        });
    }
    [[nodiscard]] Reply undo(std::string_view review_id,UndoKeys keys) {
        if(!handle_) return closed();
        if(!input(review_id)||!input(keys.reversal)||!input(keys.approval)||keys.reversal==keys.approval) return invalid();
        const std::string id(review_id),reversal(keys.reversal),approval(keys.approval);
        return invoke([&](janus_session* s){
            return janus_undo(s,id.c_str(),reversal.c_str(),approval.c_str());
        });
    }
};

// Saved Compose decisions, separate from the supervised legacy session.
class ComposeSession {
    struct Deleter {void operator()(janus_compose_session* s) const noexcept {janus_compose_close(s);}};
    std::unique_ptr<janus_compose_session,Deleter> handle_;
    Code open_code_=Code::closed;
    static bool input(std::string_view v) noexcept{return !v.empty()&&v.size()<=1048576&&v.find('\0')==std::string_view::npos;}
    static Reply invalid(){return {Code::invalid,-1,{},{},{},"invalid input (not sent)"};}
    static Reply closed(){return {Code::closed,-1,{},{},{},"open a new session with the original owner"};}
    template<class Call> Reply invoke(Call&& call){
        if(!handle_)return closed();
        try {
            const janus_reply r=call(handle_.get());
            Reply out{static_cast<Code>(r.code),r.winner,r.review,r.receipt,r.parent,r.text?r.text:""};
            if(out.code!=Code::ok&&out.code!=Code::invalid)close();
            return out;
        }catch(...){close();throw;}
    }
public:
    ComposeSession() noexcept=default;
    ComposeSession(const ComposeSession&)=delete;ComposeSession& operator=(const ComposeSession&)=delete;
    ComposeSession(ComposeSession&& other) noexcept:handle_(std::move(other.handle_)),open_code_(std::exchange(other.open_code_,Code::closed)){}
    ComposeSession& operator=(ComposeSession&& other) noexcept {
        if(this!=&other){handle_=std::move(other.handle_);open_code_=std::exchange(other.open_code_,Code::closed);}return *this;
    }
    [[nodiscard]] static ComposeSession open(std::string_view launcher,std::string_view config,std::string_view owner){
        ComposeSession result;
        if(!input(launcher)||!input(config)||!input(owner)||launcher.front()!='/'||config.front()!='/'){result.open_code_=Code::invalid;return result;}
        const std::string l(launcher),c(config),o(owner);janus_compose_session* raw=nullptr;
        result.open_code_=static_cast<Code>(janus_compose_open(&raw,l.c_str(),c.c_str(),o.c_str()));result.handle_.reset(raw);return result;
    }
    [[nodiscard]] Code open_code()const noexcept{return open_code_;}
    [[nodiscard]] bool has_handle()const noexcept{return bool(handle_);}
    void close()noexcept{handle_.reset();}
    [[nodiscard]] Reply state(){return invoke(janus_compose_state);}
    [[nodiscard]] Reply inspect(std::string_view review){
        if(!handle_)return closed();
        if(!input(review))return invalid();
        std::string r(review);
        return invoke([&](auto s){return janus_compose_inspect(s,r.c_str());});
    }
    [[nodiscard]] Reply evidence(std::string_view review){
        if(!handle_)return closed();
        if(!input(review))return invalid();
        std::string r(review);
        return invoke([&](auto s){return janus_compose_evidence(s,r.c_str());});
    }
    [[nodiscard]] Reply approve(std::string_view review,int index,std::string_view approval){
        if(!handle_)return closed();
        if(!input(review)||!input(approval))return invalid();
        std::string r(review),a(approval);return invoke([&](auto s){return janus_compose_approve(s,r.c_str(),index,a.c_str());});
    }
    [[nodiscard]] Reply recover(std::string_view review,Action action,std::string_view key){
        if(!handle_)return closed();
        if(!input(review)||!input(key)||(action!=Action::adopt&&action!=Action::undo))return invalid();
        std::string r(review),k(key);return invoke([&](auto s){return janus_compose_recover(s,r.c_str(),action==Action::adopt?"adopt":"undo",k.c_str());});
    }
    [[nodiscard]] Reply undo(std::string_view review,UndoKeys keys,std::string_view original_receipt){
        if(!handle_)return closed();
        if(!input(review)||!input(keys.reversal)||!input(keys.approval)||!input(original_receipt))return invalid();
        std::string r(review),u(keys.reversal),a(keys.approval),p(original_receipt);
        return invoke([&](auto s){return janus_compose_undo(s,r.c_str(),u.c_str(),a.c_str(),p.c_str());});
    }
};
} // namespace janus::local
#endif
