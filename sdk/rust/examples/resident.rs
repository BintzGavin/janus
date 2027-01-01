//! Native qualification fixture using the same caller for both transports.
use janus_local::{Action, Client, Error, Order, Resident};
use std::{fs, io, path::Path, thread, time::{Duration,Instant}};
macro_rules! dispatch {($c:expr,$op:expr,$args:expr)=>{{match($op,$args){
    ("state",[])=>($c).state(), ("history",[])=>($c).history(), ("resume",[])=>($c).resume(),
    ("inspect",[id])=>($c).inspect(id),
    ("review",[choices,metric,order])=>($c).review(choices,metric,match *order{"min"=>Order::Min,"max"=>Order::Max,_=>return Err(Error::Invalid("unknown order"))}),
    ("approve",[id,index,key])=>($c).approve_keyed(id,index.parse().map_err(|_|Error::Invalid("bad index"))?,key),
    ("undo",[id,key,parent])=>($c).undo_keyed(id,key,parent),
    ("recover",[id,action,key])=>($c).recover(id,match *action{"adopt"=>Action::Adopt,"undo"=>Action::Undo,_=>return Err(Error::Invalid("unknown action"))},key),
    _=>Err(Error::Invalid("invalid fixture operation"))
}}};}
fn drive<F>(dir:&Path,mut call:F)->Result<(),Box<dyn std::error::Error>>where F:FnMut(&str,&[&str])->Result<String,Error>{
    for i in 0..=10 {
        let input=dir.join(format!("call-{i}"));let until=Instant::now()+Duration::from_secs(12);
        while !input.exists(){if Instant::now()>=until{return Err("fixture command deadline".into());}thread::sleep(Duration::from_millis(2));}
        if fs::metadata(&input)?.len()>1024*1024{return Err("fixture command too large".into());}
        let text=fs::read_to_string(&input)?;let text=text.strip_suffix('\n').ok_or("fixture command incomplete")?;
        if text=="stop"{return Ok(());}
        let parts:Vec<_>=text.split('\t').collect();let result=call(parts[0],&parts[1..]);
        let reply=match &result{Ok(v)=>format!("ok\t{v}\n"),Err(e)=>format!("error\t{e}\n")};
        let tmp=dir.join(format!("reply-{i}.tmp"));fs::write(&tmp,reply)?;fs::rename(tmp,dir.join(format!("reply-{i}")))?;
        result?;
    }
    Err("fixture operation cap reached".into())
}
fn run()->Result<(),Box<dyn std::error::Error>>{
    let args:Vec<String>=std::env::args().collect();
    if args.len()==4{
        let stdin=io::stdin();let stdout=io::stdout();
        let mut c=Resident::open(stdin.lock(),stdout.lock(),&args[1],&args[2])?;
        let outcome=drive(Path::new(&args[3]),|op,a|dispatch!(c,op,a));let _=c.close();outcome
    }else if args.len()==5{
        let c=Client::new(&args[4],&args[1],&args[2])?;
        drive(Path::new(&args[3]),|op,a|dispatch!(c,op,a))
    }else{Err("expected target owner fixture-directory [one-shot-launcher]".into())}
}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(2)}}
