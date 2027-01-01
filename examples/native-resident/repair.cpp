// Source-only supervised example. Domain choices are explicit fixture inputs,
// not a rule that the largest schedule should automatically win.
#include "janus.hpp"
#include <cerrno>
#include <fcntl.h>
#include <fstream>
#include <iostream>
#include <type_traits>
#include <unistd.h>

using janus::local::Action;
using janus::local::Code;
using janus::local::Order;
using janus::local::Reply;
using janus::local::Session;
using janus::local::UndoKeys;
static_assert(!std::is_copy_constructible_v<Session>);
static_assert(!std::is_copy_assignable_v<Session>);
static_assert(std::is_nothrow_move_constructible_v<Session>);
static_assert(std::is_nothrow_move_assignable_v<Session>);

constexpr auto approval="adopt-test";
constexpr auto reversal="undo-test";
constexpr auto intent_file="cpp-repair-intent";

static bool save_intent(const std::string& owner,const std::string& review) {
    const std::string row=owner+" "+review+" 0 "+approval+" "+reversal+"\n";
    int dir=open(".",O_RDONLY|O_DIRECTORY);
    if(dir<0) return false;
    int fd=openat(dir,intent_file,O_WRONLY|O_CREAT|O_EXCL,0600);
    bool ok=fd>=0;
    std::size_t offset=0;
    while(ok&&offset<row.size()) {
        ssize_t n=write(fd,row.data()+offset,row.size()-offset);
        if(n<0&&errno==EINTR) continue;
        if(n<=0){ok=false;break;}
        offset+=static_cast<std::size_t>(n);
    }
    if(ok&&fsync(fd)) ok=false;
    if(fd>=0&&close(fd)) ok=false;
    if(ok&&fsync(dir)) ok=false;
    close(dir);
    return ok;
}
static bool load_intent(const std::string& owner,std::string& review) {
    std::ifstream f(intent_file);
    std::string saved,choice,adopt,undo,trailing;
    return bool(f>>saved>>review>>choice>>adopt>>undo)&&!(f>>trailing)
           &&saved==owner&&review.size()==64&&choice=="0"
           &&adopt==approval&&undo==reversal;
}
static bool require(bool condition,const char* label) {
    if(!condition) std::cerr<<"failure: "<<label<<"\n";
    return condition;
}
#define REQUIRE(x) do { if(!require(bool(x),#x)) return 1; } while(false)

int main(int argc,char** argv) {
    if(argc!=4) return 64;
    const std::string target=argv[1],owner=argv[2],phase=argv[3];
    // An actual supervisor binds the owner before starting this process.
    // A NUL-bearing string_view is rejected before consuming its greeting.
    Session invalid=Session::open_resident(std::string_view("/bad\0path",9),owner);
    REQUIRE(invalid.open_code()==Code::invalid&&!invalid.has_handle());
    Session original=Session::open_resident(target,owner);
    if(original.open_code()!=Code::ok) return static_cast<int>(original.open_code());

    // Demonstrate same-thread move construction and assignment; the moved
    // from session is inert and cannot consume or send a protocol frame.
    Session moved(std::move(original));
    REQUIRE(!original.has_handle()&&original.state().code==Code::closed);
    Session session;
    session=std::move(moved);
    REQUIRE(!moved.has_handle()&&moved.history().code==Code::closed);
    if(phase=="read") {
        REQUIRE(session.state().ok());
        return 0; // Let the active logical handle close through RAII.
    }
    if(phase=="plan") {
        const Reply initial=session.state();
        REQUIRE(initial.ok());
        const std::string initial_text=initial.text;
        const Reply review=session.review(R"([{"hours":3},{"hours":7},{"hours":13}])","scheduled",Order::max);
        REQUIRE(review.ok()&&review.winner==1&&review.review.size()==64);
        const std::string review_text=review.text;
        const Reply inspected=session.inspect(review.review);
        REQUIRE(inspected.ok()&&inspected.review==review.review);
        const Reply resumed=session.resume();
        REQUIRE(resumed.ok()&&resumed.review==review.review);
        // A C-string wrapper must not silently truncate a key at embedded NUL.
        const Reply rejected=session.approve(review.review,0,std::string_view("adopt-test\0alias",16));
        REQUIRE(rejected.code==Code::invalid&&session.has_handle());
        REQUIRE(save_intent(owner,review.review)); // Before the explicit selected index 0.
        const Reply adopted=session.approve(review.review,0,approval);
        if(adopted.code==Code::unconfirmed) {
            REQUIRE(!session.has_handle()&&session.state().code==Code::closed);
            REQUIRE(review.review==inspected.review&&review.text==review_text&&initial.text==initial_text);
            std::cerr<<"unconfirmed: recover original owner and key separately\n";
            return 7;
        }
        REQUIRE(adopted.ok()&&adopted.review==review.review&&adopted.receipt.size()==32);
        const Reply recovered=session.recover(review.review,Action::adopt,approval);
        REQUIRE(recovered.ok()&&recovered.receipt==adopted.receipt);
        session.close();
        REQUIRE(session.state().code==Code::closed&&review.review==resumed.review
                &&review.text==review_text&&initial.text==initial_text&&adopted.receipt==recovered.receipt);
        std::cerr<<"review="<<review.review<<" adoption="<<adopted.receipt<<"\n";
        return 0;
    }
    std::string id;
    REQUIRE(load_intent(owner,id));
    if(phase=="missing") {
        const Reply missing=session.recover(id,Action::adopt,"unrelated-request");
        REQUIRE(missing.code==Code::no_receipt&&!session.has_handle());
        REQUIRE(session.approve(id,0,approval).code==Code::closed);
        return 0;
    }
    if(phase!="reverse") return 64;
    // Only the explicit separate invocation authorizes this reversal. The
    // same saved owner and approval key are mandatory; no approval replay.
    const Reply adoption=session.recover(id,Action::adopt,approval);
    REQUIRE(adoption.ok()&&adoption.receipt.size()==32);
    const Reply card=session.inspect(id);
    REQUIRE(card.ok()&&card.review==id);
    const Reply undone=session.undo(id,UndoKeys{reversal,approval});
    REQUIRE(undone.ok()&&undone.receipt.size()==32);
    const Reply confirmed=session.recover(id,Action::undo,reversal);
    REQUIRE(confirmed.ok()&&confirmed.receipt==undone.receipt&&confirmed.parent==adoption.receipt);
    const Reply history=session.history();
    REQUIRE(history.ok()&&!history.text.empty());
    session.close();
    REQUIRE(session.resume().code==Code::closed&&confirmed.parent==adoption.receipt);
    std::cerr<<"review="<<id<<" adoption="<<adoption.receipt<<" reversal="<<confirmed.receipt<<"\n";
    return 0;
}
