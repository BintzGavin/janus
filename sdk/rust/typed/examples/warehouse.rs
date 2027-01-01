//! Disposable warehouse: same application for one-shot and resident transport.
use janus_local_typed::{Action,Error,Order,Status,Transport,Typed,Value};
use serde_json::json;
fn workflow<T:Transport>(c:&mut Typed<T>)->Result<Value,Error>{
    let initial=c.state()?;if initial!=json!({"revision":0,"stock":12,"shipped":0}){return Err(Error::Unconfirmed("bad initial fixture"));}
    let r=c.review(&[json!({"units":3}),json!({"units":7}),json!({"units":13})],"fulfill",Order::Max)?;
    if r.status!=Status::Prepared||r.winner!=Some(1)||r.selected.is_some()||r.quote_count!=3||r.quote_value(1,"fulfill")?!=7||!r.quote_flag(0,"ok")?||r.quote_flag(2,"ok")?{return Err(Error::Unconfirmed("bad fixture quote"));}
    if c.inspect(&r.id)?.id!=r.id||c.resume()?.id!=r.id||c.state()?!=initial{return Err(Error::Unconfirmed("review changed fixture"));}
    let adopted=c.approve_keyed(&r.id,0,"approved")?;
    let receipt=c.recover(&r.id,Action::Adopt,"approved")?;
    if adopted.receipt_id.as_deref()!=Some(receipt.id.as_str())||receipt.state!=json!({"revision":1,"stock":9,"shipped":3}){return Err(Error::Unconfirmed("bad fixture adoption"));}
    let undone=c.undo_keyed(&r.id,"reversed","approved")?;
    let undo=c.recover(&r.id,Action::Undo,"reversed")?;
    if undone.receipt_id.as_deref()!=Some(undo.id.as_str())||undo.parent.as_deref()!=Some(receipt.id.as_str()){return Err(Error::Unconfirmed("bad fixture reversal"));}
    let end=c.state()?;if end!=json!({"revision":2,"stock":12,"shipped":0})||end!=undo.state{return Err(Error::Unconfirmed("bad final fixture"));}
    Ok(json!({"review":r.id,"adoption":receipt.raw_json,"reversal":undo.raw_json,"final":end}))
}
fn exercise<T:Transport>(c:&mut Typed<T>)->Result<Value,Error>{
    let outcome=workflow(c);if outcome.is_err()&&!c.is_active(){assert!(matches!(c.state(),Err(Error::Unconfirmed("typed session inactive"))));}outcome
}
fn run()->Result<Value,Error>{
    let a:Vec<String>=std::env::args().collect();
    if a.len()==3{let stdin=std::io::stdin();let stdout=std::io::stdout();let mut c=Typed::resident(stdin.lock(),stdout.lock(),&a[1],&a[2])?;let result=exercise(&mut c);let _=c.close();result}
    else if a.len()==4{let mut c=Typed::one_shot(&a[3],&a[1],&a[2])?;exercise(&mut c)}
    else{Err(Error::Invalid("expected target owner [one-shot launcher]"))}
}
fn main(){match run(){Ok(v)=>eprintln!("{v}"),Err(e)=>{eprintln!("{e}");std::process::exit(2)}}}
