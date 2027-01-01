#include "janus.hpp"
#include <iostream>
#include <string>
#include <charconv>
using namespace janus::local;
int main(int argc,char**argv){
 if(argc<5)return 64;
 auto original=ComposeSession::open(argv[1],argv[2],argv[3]);
 if(original.open_code()!=Code::ok)return (int)original.open_code();
 auto session=std::move(original);if(original.has_handle())return 65;
 std::string op=argv[4];Reply r;
 if(op=="state"&&argc==5)r=session.state();
 else if(op=="inspect"&&argc==6)r=session.inspect(argv[5]);
 else if(op=="evidence"&&argc==6)r=session.evidence(argv[5]);
 else if(op=="approve"&&argc==8){std::string i(argv[6]);int n=-1;auto parsed=std::from_chars(i.data(),i.data()+i.size(),n);if(parsed.ec!=std::errc()||parsed.ptr!=i.data()+i.size()||n<0||n>=256)return 64;r=session.approve(argv[5],n,argv[7]);}
 else if(op=="recover"&&argc==8){std::string action(argv[6]);if(action!="adopt"&&action!="undo")return 64;r=session.recover(argv[5],action=="adopt"?Action::adopt:Action::undo,argv[7]);}
 else if(op=="undo"&&argc==9)r=session.undo(argv[5],{argv[6],argv[7]},argv[8]);
 else return 64;
 if(!r.ok()&&r.code!=Code::invalid&&session.has_handle())return 65;
 session.close();if(r.ok())std::cout<<r.text<<"\n";else std::cerr<<r.text<<"\n";
 return (int)r.code;
}
