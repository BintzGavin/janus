//! Strict producer framing for an application-owned Janus storage projection.
//! Authentication, durable atomic CAS, timeouts and retries remain application-owned.
use super::Strict;
use serde_json::{Value, json};
use std::{fmt, io::{self, Read, Write}};

pub const STORAGE_LIMIT: usize = 8 * 1024 * 1024;
const SAFE: f64 = 9_007_199_254_740_991.0;
const DEPTH: usize = 128;

/// Only the application owns its database transaction and comparison identity.
/// A successful false return documents a definite stale or refused CAS.
pub trait Storage {
    type Error;
    fn read(&mut self) -> Result<Value, Self::Error>;
    fn commit(&mut self, prior: &Value, next: &Value) -> Result<bool, Self::Error>;
}
#[derive(Debug)]
pub enum StorageError<E> {
    Invalid(&'static str),
    Application(E),
    Io(io::Error),
}
impl<E:fmt::Display> fmt::Display for StorageError<E> {
    fn fmt(&self, f:&mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(s)=>write!(f,"invalid Janus storage frame: {s}"),
            Self::Application(e)=>write!(f,"application storage error: {e}"),
            Self::Io(e)=>write!(f,"storage stream failed: {e}"),
        }
    }
}
impl<E:std::error::Error+'static> std::error::Error for StorageError<E> {}

fn valid_json<E>(v:&Value, depth:usize)->Result<(),StorageError<E>> {
    if depth>DEPTH{return Err(StorageError::Invalid("JSON nesting limit"));}
    match v {
        Value::Number(n)=>{
            let f=n.as_f64().filter(|f|f.is_finite()).ok_or(StorageError::Invalid("JSON number"))?;
            if (f==0.0&&f.is_sign_negative())||(f.fract()==0.0&&f.abs()>SAFE){
                return Err(StorageError::Invalid("unsafe JSON number"));
            }
        }
        Value::Array(xs)=>for x in xs {valid_json(x,depth+1)?;},
        Value::Object(xs)=>for x in xs.values(){valid_json(x,depth+1)?;},
        _=>{}
    }
    Ok(())
}
// After strict parsing, reject negative-zero tokens even if Serde normalizes
// a signed zero integer to unsigned zero. Ignore all escaped string content.
fn number_tokens<E>(s:&[u8])->Result<(),StorageError<E>> {
    let mut i=0;
    while i<s.len(){
        match s[i] {
            b'"'=>{
                i+=1;
                while i<s.len(){let c=s[i];i+=1;if c==b'"'{break;}if c==b'\\'{i+=1;}}
            }
            b'-'|b'0'..=b'9'=>{
                let start=i;i+=1;
                while i<s.len()&&matches!(s[i],b'0'..=b'9'|b'.'|b'e'|b'E'|b'+'|b'-'){i+=1;}
                let text=std::str::from_utf8(&s[start..i]).map_err(|_|StorageError::Invalid("JSON number"))?;
                let f=text.parse::<f64>().map_err(|_|StorageError::Invalid("JSON number"))?;
                if !f.is_finite()||(f==0.0&&f.is_sign_negative())||(f.fract()==0.0&&f.abs()>SAFE){
                    return Err(StorageError::Invalid("unsafe JSON number"));
                }
            }
            _=>i+=1,
        }
    }
    Ok(())
}
fn snapshot<E>(v:&Value, require_meta:bool)->Result<(),StorageError<E>> {
    let m=v.as_object().ok_or(StorageError::Invalid("storage snapshot"))?;
    if !m.get("state").is_some_and(Value::is_object)
        || (require_meta||m.contains_key("meta"))&&!m.get("meta").is_some_and(Value::is_object) {
        return Err(StorageError::Invalid("storage snapshot"));
    }
    Ok(())
}
fn decode<E>(frame:&[u8])->Result<Value,StorageError<E>> {
    if frame.is_empty()||frame.len()>STORAGE_LIMIT||frame.last()!=Some(&b'\n')
        ||frame[..frame.len()-1].contains(&b'\n')||frame.contains(&b'\r'){
        return Err(StorageError::Invalid("expected one bounded LF line"));
    }
    let body=&frame[..frame.len()-1];
    let Strict(v)=serde_json::from_slice::<Strict>(body).map_err(|_|StorageError::Invalid("strict JSON"))?;
    number_tokens(body)?;valid_json(&v,0)?;
    let m=v.as_object().ok_or(StorageError::Invalid("request envelope"))?;
    if m.len()!=2||!m.contains_key("op")||!m.get("args").is_some_and(Value::is_array){
        return Err(StorageError::Invalid("request envelope"));
    }
    Ok(v)
}
/// Handles one fully read request. A commit may have succeeded even if
/// encoding or transport subsequently fails. Do not replay that mutation.
pub fn handle_storage_frame<S:Storage>(frame:&[u8], storage:&mut S)->Result<Vec<u8>,StorageError<S::Error>> {
    let row=decode(frame)?;
    let args=row["args"].as_array().ok_or(StorageError::Invalid("request arguments"))?;
    let result=match row["op"].as_str(){
        Some("read") if args.is_empty()=>{
            let reply=storage.read().map_err(StorageError::Application)?;
            snapshot(&reply,false)?;
            reply
        }
        Some("commit") if args.len()==2=>{
            snapshot(&args[0],false)?;snapshot(&args[1],true)?;
            Value::Bool(storage.commit(&args[0],&args[1]).map_err(StorageError::Application)?)
        }
        _=>return Err(StorageError::Invalid("unknown storage operation")),
    };
    valid_json(&result,0)?;
    let mut bytes=serde_json::to_vec(&json!({"result":result})).map_err(|_|StorageError::Invalid("storage reply JSON"))?;
    if bytes.len()>=STORAGE_LIMIT{return Err(StorageError::Invalid("storage reply exceeds 8 MiB"));}
    bytes.push(b'\n');Ok(bytes)
}
/// Read one complete bounded frame and EOF before invoking application storage.
/// Does not write an error response or retry any callback.
pub fn serve_executable_storage<S:Storage,R:Read,W:Write>(reader:R,mut writer:W,storage:&mut S)->Result<(),StorageError<S::Error>> {
    let mut frame=Vec::new();
    reader.take((STORAGE_LIMIT+1) as u64).read_to_end(&mut frame).map_err(StorageError::Io)?;
    let output=handle_storage_frame(&frame,storage)?;
    writer.write_all(&output).and_then(|_|writer.flush()).map_err(StorageError::Io)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Error as IoError, ErrorKind};
    struct Warehouse { pair:Value,calls:usize }
    impl Storage for Warehouse {
        type Error=IoError;
        fn read(&mut self)->Result<Value,Self::Error>{self.calls+=1;Ok(self.pair.clone())}
        fn commit(&mut self,prior:&Value,next:&Value)->Result<bool,Self::Error>{
            self.calls+=1;
            if prior!=&self.pair{return Ok(false);}
            if prior["state"]!=next["state"]&&next["state"]["revision"].as_u64()!=prior["state"]["revision"].as_u64().and_then(|n|n.checked_add(1)){
                return Err(IoError::new(ErrorKind::InvalidData,"revision mismatch"));
            }
            self.pair=next.clone();Ok(true)
        }
    }
    fn request(op:&str,args:Value)->Vec<u8>{let mut b=serde_json::to_vec(&json!({"op":op,"args":args})).unwrap();b.push(b'\n');b}
    fn new()->Warehouse{Warehouse{pair:json!({"state":{"revision":0,"stock":{"west":20,"east":5}},"opaque":"app"}),calls:0}}
    #[test] fn actual_compare_and_swap_and_stale() {
        let mut w=new();
        let read=handle_storage_frame(&request("read",json!([])),&mut w).unwrap();
        assert_eq!(serde_json::from_slice::<Value>(&read).unwrap()["result"],w.pair);
        let prior=w.pair.clone();
        let next=json!({"state":{"revision":1,"stock":{"west":13,"east":12}},"meta":{"owner":"test"},"opaque":"app"});
        assert_eq!(handle_storage_frame(&request("commit",json!([prior,next])),&mut w).unwrap(),b"{\"result\":true}\n");
        assert_eq!(w.pair,next);
        assert_eq!(handle_storage_frame(&request("commit",json!([prior,next])),&mut w).unwrap(),b"{\"result\":false}\n");
        assert_eq!(w.calls,3);
    }
    #[test] fn no_callback_on_bad_frame() {
        let mut w=new();
        for frame in [
            b"{}".as_slice(),b"{\"op\":\"read\",\"args\":[]}\n\n".as_slice(),
            b"{\"op\":\"read\",\"op\":\"commit\",\"args\":[]}\n".as_slice(),
            b"{\"op\":\"commit\",\"args\":[{\"state\":{}},{\"state\":{}}]}\n".as_slice(),
            b"{\"op\":\"commit\",\"args\":[{\"state\":{\"a\":-0}},{\"state\":{},\"meta\":{}}]}\n".as_slice(),
            b"{\"op\":\"commit\",\"args\":[{\"state\":{\"a\":9007199254740992}},{\"state\":{},\"meta\":{}}]}\n".as_slice(),
            b"{\"op\":\"read\",\"args\":[]}\r\n".as_slice(),
        ] {assert!(handle_storage_frame(frame,&mut w).is_err());}
        assert!(serve_executable_storage(Cursor::new(b"{\"op\":\"read\",\"args\":[]}\nextra"),Vec::new(),&mut w).is_err());
        assert!(serve_executable_storage(Cursor::new(vec![0;STORAGE_LIMIT+1]),Vec::new(),&mut w).is_err());
        assert_eq!(w.calls,0);
    }
    #[test] fn write_failure_does_not_repeat_commit() {
        struct Broken;
        impl Write for Broken {
            fn write(&mut self,_:&[u8])->io::Result<usize>{Err(IoError::new(ErrorKind::BrokenPipe,"withheld"))}
            fn flush(&mut self)->io::Result<()>{Ok(())}
        }
        let mut w=new();let prior=w.pair.clone();
        let next=json!({"state":{"revision":1,"stock":{"west":13,"east":12}},"meta":{"owner":"test"},"opaque":"app"});
        let frame=request("commit",json!([prior,next]));
        assert!(serve_executable_storage(Cursor::new(frame),Broken,&mut w).is_err());
        assert_eq!(w.calls,1);assert_eq!(w.pair,next);
    }
#[test]
fn decimal_wire_value_matches_binary64_peer() {
    struct Probe { bits: Option<u64>, calls: usize }
    impl Storage for Probe {
        type Error = IoError;
        fn read(&mut self) -> Result<Value, Self::Error> {
            self.calls += 1;
            Ok(json!({"state": {}}))
        }
        fn commit(&mut self, prior: &Value, _: &Value) -> Result<bool, Self::Error> {
            self.calls += 1;
            self.bits = prior["state"]["x"].as_f64().map(f64::to_bits);
            Ok(true)
        }
    }
    let mut p = Probe { bits: None, calls: 0 };
    let cases = [
        ("0.12345678901234567", 0x3fbf9add3746f65eu64),
        ("0.68673347309480643", 0x3fe5f9b87a005792u64),
        ("9007199254740991.4", 0x433fffffffffffffu64),
        ("5e-324", 1u64),
        ("1.00000000000000011102230246251565404236316680908203125", 0x3ff0000000000000u64),
    ];
    for (i, (token, want)) in cases.iter().enumerate() {
        assert_eq!(token.parse::<f64>().unwrap().to_bits(), *want);
        let frame = format!("{{\"op\":\"commit\",\"args\":[{{\"state\":{{\"x\":{token}}}}},{{\"state\":{{}},\"meta\":{{}}}}]}}\n");
        assert_eq!(handle_storage_frame(frame.as_bytes(), &mut p).unwrap(), b"{\"result\":true}\n", "{token}");
        assert_eq!(p.bits, Some(*want), "numeric payload changed at {token}");
        assert_eq!(p.calls, i + 1);
    }
    for token in ["-0", "-1e-10000", "9007199254740991.5", "1e309"] {
        let frame = format!("{{\"op\":\"commit\",\"args\":[{{\"state\":{{\"x\":{token}}}}},{{\"state\":{{}},\"meta\":{{}}}}]}}\n");
        assert!(handle_storage_frame(frame.as_bytes(), &mut p).is_err(), "{token}");
        assert_eq!(p.calls, cases.len());
    }
}
}
