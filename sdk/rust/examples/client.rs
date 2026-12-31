use janus_local as janus;
use janus::{Action,Client,Order};
fn run(args:&[String]) -> Result<String,Box<dyn std::error::Error>> {
    if args.len()<5{return Err("usage: janus-rust LAUNCHER TARGET OWNER OP [ARGS]".into())}
    let c=Client::new(&args[1],&args[2],&args[3])?;
    let a=&args[5..];
    let result=match(args[4].as_str(),a){
        ("state",[])=>c.state(),("history",[])=>c.history(),("resume",[])=>c.resume(),
        ("inspect",[id])=>c.inspect(id),
        ("review",[choices,metric,order])=>c.review(choices,metric,match order.as_str(){"min"=>Order::Min,"max"=>Order::Max,_=>return Err("unknown order".into())}),
        ("approve",[id,index,key])=>c.approve_keyed(id,index.parse()?,key),
        ("undo",[id,key,parent])=>c.undo_keyed(id,key,parent),
        ("recover",[id,action,key])=>c.recover(id,match action.as_str(){"adopt"=>Action::Adopt,"undo"=>Action::Undo,_=>return Err("unknown action".into())},key),
        _=>return Err("unsupported operation or arity".into())
    }?;
    Ok(result)
}
fn main(){
    let args:Vec<_>=std::env::args().collect();
    match run(&args){Ok(value)=>println!("{value}"),Err(e)=>{eprintln!("{e}");std::process::exit(2)}}
}
