//! Optional typed decision/receipt client on trusted local Janus transports.
use std::fmt;
use std::io::{BufRead, Write};
use std::path::Path;
use janus_local::{Client, Resident};
pub use janus_local::{Action, Error, Order};
pub use serde_json::Value;
use serde_json::{Map, Number};
use serde::{Deserialize, Deserializer, de::{self, Visitor, MapAccess, SeqAccess}};

pub mod storage;

const SAFE: i64 = 9_007_199_254_740_991;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status { Prepared, Adopted, Reversed }
#[derive(Debug, Clone)]
pub struct Review {
    pub id: String,
    pub revision: u64,
    pub status: Status,
    pub winner: Option<u64>,
    pub selected: Option<u64>,
    pub metric: String,
    pub order: String,
    pub receipt_id: Option<String>,
    pub quote_count: usize,
    pub raw_json: String,
    quotes: Vec<Value>,
}
#[derive(Debug, Clone)]
pub struct Receipt {
    pub id: String,
    pub key: String,
    pub base: u64,
    pub parent: Option<String>,
    pub state: Value,
    pub input: Value,
    pub quote: Value,
    pub raw_json: String,
}
fn malformed() -> Error { Error::Unconfirmed("malformed typed response") }
// Let Serde parse JSON; refuse duplicate object keys instead of silently
// accepting the last of two contradictory decision or receipt fields.
struct Strict(Value);
struct StrictVisitor;
impl<'de> Deserialize<'de> for Strict {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        d.deserialize_any(StrictVisitor)
    }
}
impl<'de> Visitor<'de> for StrictVisitor {
    type Value = Strict;
    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("JSON without duplicate object keys")
    }
    fn visit_bool<E: de::Error>(self,v: bool)->Result<Strict,E>{Ok(Strict(Value::Bool(v)))}
    fn visit_i64<E: de::Error>(self,v:i64)->Result<Strict,E>{Ok(Strict(Value::Number(Number::from(v))))}
    fn visit_u64<E: de::Error>(self,v:u64)->Result<Strict,E>{Ok(Strict(Value::Number(Number::from(v))))}
    fn visit_f64<E: de::Error>(self,v:f64)->Result<Strict,E>{
        Number::from_f64(v).map(|n|Strict(Value::Number(n))).ok_or_else(||E::custom("nonfinite JSON number"))
    }
    fn visit_str<E: de::Error>(self,v:&str)->Result<Strict,E>{Ok(Strict(Value::String(v.to_owned())))}
    fn visit_string<E: de::Error>(self,v:String)->Result<Strict,E>{Ok(Strict(Value::String(v)))}
    fn visit_unit<E: de::Error>(self)->Result<Strict,E>{Ok(Strict(Value::Null))}
    fn visit_none<E: de::Error>(self)->Result<Strict,E>{Ok(Strict(Value::Null))}
    fn visit_seq<A: SeqAccess<'de>>(self,mut seq:A)->Result<Strict,A::Error>{
        let mut out=Vec::new();
        while let Some(v)=seq.next_element::<Strict>()? { out.push(v.0); }
        Ok(Strict(Value::Array(out)))
    }
    fn visit_map<A: MapAccess<'de>>(self,mut map:A)->Result<Strict,A::Error>{
        let mut out=Map::new();
        while let Some((k,v))=map.next_entry::<String,Strict>()? {
            if out.insert(k,v.0).is_some(){return Err(de::Error::custom("duplicate JSON key"));}
        }
        Ok(Strict(Value::Object(out)))
    }
}
fn value(raw:&str)->Result<Value,Error>{serde_json::from_str::<Strict>(raw).map(|v|v.0).map_err(|_|malformed())}
fn obj(v:&Value)->Result<&Map<String,Value>,Error>{v.as_object().ok_or_else(malformed)}
fn field<'a>(o:&'a Map<String,Value>,k:&str)->Result<&'a Value,Error>{o.get(k).ok_or_else(malformed)}
fn text(v:&Value)->Result<&str,Error>{v.as_str().ok_or_else(malformed)}
fn nonempty(v:&Value)->Result<String,Error>{let s=text(v)?;if s.is_empty(){Err(malformed())}else{Ok(s.to_owned())}}
fn integer(v:&Value)->Result<i64,Error>{v.as_i64().filter(|n|(-SAFE..=SAFE).contains(n)).ok_or_else(malformed)}
fn natural(v:&Value)->Result<u64,Error>{u64::try_from(integer(v)?).map_err(|_|malformed())}
fn optional_index(v:&Value)->Result<Option<u64>,Error>{if v.is_null(){Ok(None)}else{Ok(Some(natural(v)?))}}
fn optional_id(v:&Value)->Result<Option<String>,Error>{if v.is_null(){Ok(None)}else{Ok(Some(nonempty(v)?))}}
fn decode_review(raw_json:String)->Result<Review,Error>{
    let v=value(&raw_json)?;let o=obj(&v)?;
    let id=nonempty(field(o,"id")?)?;let revision=natural(field(o,"revision")?)?;
    let winner=optional_index(field(o,"winner")?)?;let selected=optional_index(field(o,"index")?)?;
    let metric=nonempty(field(o,"metric")?)?;let order=text(field(o,"order")?)?.to_owned();
    if !matches!(order.as_str(),"min"|"max"){return Err(malformed());}
    let status=match text(field(o,"status")?)?{"prepared"=>Status::Prepared,"adopted"=>Status::Adopted,"reversed"=>Status::Reversed,_=>return Err(malformed())};
    let receipt_id=optional_id(field(o,"receipt")?)?;
    let quotes=field(o,"quotes")?.as_array().ok_or_else(malformed)?.clone();let quote_count=quotes.len();
    if quote_count==0||winner.is_some_and(|n|n>=quote_count as u64)||selected.is_some_and(|n|n>=quote_count as u64){return Err(malformed());}
    if (status==Status::Prepared&&(selected.is_some()||receipt_id.is_some()))||
       (status!=Status::Prepared&&(selected.is_none()||receipt_id.is_none())){return Err(malformed());}
    Ok(Review{id,revision,status,winner,selected,metric,order,receipt_id,quote_count,raw_json,quotes})
}
impl Review {
    pub fn quotes(&self)->&[Value]{&self.quotes}
    pub fn quote_value(&self,index:usize,name:&str)->Result<i64,Error>{
        let q=self.quotes.get(index).and_then(Value::as_object).and_then(|o|o.get(name)).ok_or(Error::Invalid("unknown quote field or index"))?;
        integer(q).map_err(|_|Error::Invalid("expected safe integer quote field"))
    }
    pub fn quote_flag(&self,index:usize,name:&str)->Result<bool,Error>{
        self.quotes.get(index).and_then(Value::as_object).and_then(|o|o.get(name)).and_then(Value::as_bool).ok_or(Error::Invalid("expected boolean quote field"))
    }
}
fn checked_receipt(raw_json:String,review_id:&str,adopt:bool)->Result<Receipt,Error>{
    let v=value(&raw_json)?;let o=obj(&v)?;
    let id=nonempty(field(o,"id")?)?;let key=nonempty(field(o,"key")?)?;let base=natural(field(o,"base")?)?;
    let parent=optional_id(field(o,"parent")?)?;let state=field(o,"state")?.clone();let input=field(o,"input")?.clone();let quote=field(o,"quote")?.clone();
    if !state.is_object()||(parent.is_none()&&(!input.is_object()||!quote.is_object()))||
       (parent.is_some()&&(!input.is_null()||!quote.is_null())){return Err(malformed());}
    if adopt!=parent.is_none(){return Err(Error::Unconfirmed("receipt action mismatch"));}
    if review_id.len()!=64{return Err(Error::Unconfirmed("receipt identity mismatch"));}
    let prefix=review_id.get(..30).ok_or(Error::Unconfirmed("receipt identity mismatch"))?;
    if key!=format!("{}{prefix}",if adopt{"ha"}else{"hu"}){return Err(Error::Unconfirmed("receipt identity mismatch"));}
    Ok(Receipt{id,key,base,parent,state,input,quote,raw_json})
}
// Sealed adapter trait: only existing raw Client and Resident can back Typed.
mod private {pub trait Sealed{}}
pub trait Transport:private::Sealed {
    fn state(&mut self)->Result<String,Error>;fn history(&mut self)->Result<String,Error>;
    fn resume(&mut self)->Result<String,Error>;fn inspect(&mut self,id:&str)->Result<String,Error>;
    fn review(&mut self,choices:&str,metric:&str,order:Order)->Result<String,Error>;
    fn approve_keyed(&mut self,id:&str,index:u32,key:&str)->Result<String,Error>;
    fn undo_keyed(&mut self,id:&str,key:&str,parent:&str)->Result<String,Error>;
    fn recover(&mut self,id:&str,action:Action,key:&str)->Result<String,Error>;
}
macro_rules! raw_methods {($kind:ident)=>{
    fn state(&mut self)->Result<String,Error>{$kind::state(self)}
    fn history(&mut self)->Result<String,Error>{$kind::history(self)}
    fn resume(&mut self)->Result<String,Error>{$kind::resume(self)}
    fn inspect(&mut self,id:&str)->Result<String,Error>{$kind::inspect(self,id)}
    fn review(&mut self,c:&str,m:&str,o:Order)->Result<String,Error>{$kind::review(self,c,m,o)}
    fn approve_keyed(&mut self,id:&str,i:u32,k:&str)->Result<String,Error>{$kind::approve_keyed(self,id,i,k)}
    fn undo_keyed(&mut self,id:&str,k:&str,p:&str)->Result<String,Error>{$kind::undo_keyed(self,id,k,p)}
    fn recover(&mut self,id:&str,a:Action,k:&str)->Result<String,Error>{$kind::recover(self,id,a,k)}
};}
impl private::Sealed for Client {}
impl Transport for Client {raw_methods!(Client);}
impl<R:BufRead,W:Write> private::Sealed for Resident<R,W> {}
impl<R:BufRead,W:Write> Transport for Resident<R,W> {raw_methods!(Resident);}

/// Typed checked session. A dispatched error or response mismatch is terminal
/// for this logical session, even when the raw stream remains open.
pub struct Typed<T:Transport> {raw:T,active:bool}
impl Typed<Client> {
    pub fn one_shot(launcher:impl AsRef<Path>,target:impl AsRef<Path>,owner:&str)->Result<Self,Error>{
        Ok(Self{raw:Client::new(launcher,target,owner)?,active:true})
    }
}
impl<R:BufRead,W:Write> Typed<Resident<R,W>> {
    pub fn resident(reader:R,writer:W,target:impl AsRef<Path>,owner:&str)->Result<Self,Error>{
        Ok(Self{raw:Resident::open(reader,writer,target,owner)?,active:true})
    }
    pub fn target(&self)->&Path{self.raw.target()}
    pub fn owner(&self)->&str{self.raw.owner()}
    /// Consume the typed/raw session. Exit the app so the supervisor sees EOF.
    pub fn close(self)->(R,W){self.raw.close()}
}
impl<T:Transport> Typed<T> {
    pub fn is_active(&self)->bool{self.active}
    fn ready(&self)->Result<(),Error>{if self.active{Ok(())}else{Err(Error::Unconfirmed("typed session inactive"))}}
    fn exchange<U>(&mut self, send:impl FnOnce(&mut T)->Result<String,Error>, decode:impl FnOnce(String)->Result<U,Error>)->Result<U,Error>{
        self.ready()?;self.active=false;
        let raw=match send(&mut self.raw){Ok(r)=>r,Err(e@Error::Invalid(_))=>{self.active=true;return Err(e)},Err(e)=>return Err(e)};
        let result=decode(raw);if result.is_ok(){self.active=true;}result
    }
    pub fn state(&mut self)->Result<Value,Error>{self.exchange(|c|c.state(),|r|value(&r))}
    pub fn history(&mut self)->Result<Value,Error>{self.exchange(|c|c.history(),|r|value(&r))}
    pub fn resume(&mut self)->Result<Review,Error>{self.exchange(|c|c.resume(),decode_review)}
    pub fn inspect(&mut self,id:&str)->Result<Review,Error>{self.exchange(|c|c.inspect(id),|raw|{
        let r=decode_review(raw)?;if r.id!=id{return Err(Error::Unconfirmed("mismatched decision response"));}Ok(r)
    })}
    /// Alternatives are application-owned JSON; metric and order are explicit.
    pub fn review(&mut self,choices:&[Value],metric:&str,order:Order)->Result<Review,Error>{
        self.ready()?;if metric.is_empty(){return Err(Error::Invalid("empty metric"));}
        let expected=match &order{Order::Min=>"min",Order::Max=>"max"};
        let choices=serde_json::to_string(choices).map_err(|_|Error::Invalid("invalid alternatives"))?;
        self.exchange(|c|c.review(&choices,metric,order),|raw|{let r=decode_review(raw)?;
            if r.metric!=metric||r.order!=expected||r.status!=Status::Prepared{return Err(Error::Unconfirmed("mismatched review response"));}Ok(r)})
    }
    pub fn approve_keyed(&mut self,id:&str,index:u32,key:&str)->Result<Review,Error>{
        self.ready()?;if id.is_empty()||key.is_empty(){return Err(Error::Invalid("missing review or approval key"));}
        self.exchange(|c|c.approve_keyed(id,index,key),|raw|{let r=decode_review(raw)?;
            if r.id!=id||r.selected!=Some(u64::from(index))||!matches!(r.status,Status::Adopted|Status::Reversed){return Err(Error::Unconfirmed("mismatched decision response"));}Ok(r)})
    }
    pub fn undo_keyed(&mut self,id:&str,key:&str,parent:&str)->Result<Review,Error>{
        self.ready()?;if id.is_empty()||key.is_empty()||parent.is_empty(){return Err(Error::Invalid("missing review or reversal keys"));}
        self.exchange(|c|c.undo_keyed(id,key,parent),|raw|{let r=decode_review(raw)?;
            if r.id!=id||r.status!=Status::Reversed{return Err(Error::Unconfirmed("mismatched decision response"));}Ok(r)})
    }
    pub fn recover(&mut self,id:&str,action:Action,key:&str)->Result<Receipt,Error>{
        self.ready()?;if id.is_empty()||key.is_empty(){return Err(Error::Invalid("invalid receipt lookup"));}
        let adopt=matches!(&action,Action::Adopt);
        self.exchange(|c|c.recover(id,action,key),|raw|checked_receipt(raw,id,adopt))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::io::Cursor;
    fn prepared()->Value{json!({"id":"a".repeat(64),"revision":0,"status":"prepared","winner":1,"index":null,"metric":"score","order":"max","receipt":null,"quotes":[{"ok":true,"score":3},{"ok":true,"score":7}]})}
    fn stream(values:&[String])->Vec<u8>{let mut out=b"{\"ready\":true}\n".to_vec();for v in values{out.extend(format!("{{\"result\":{v}}}\n").as_bytes());}out}
    #[test] fn checked_shapes_and_safe_numbers(){
        let r=decode_review(prepared().to_string()).unwrap();assert_eq!(r.winner,Some(1));assert_eq!(r.selected,None);assert_eq!(r.quote_value(1,"score").unwrap(),7);assert!(r.quote_flag(0,"ok").unwrap());
        for (k,bad)in [("revision",json!(9_007_199_254_740_992u64)),("revision",json!(1.5)),("selected",json!(0)),("winner",json!(2)),("receipt",json!("bad")),("order",json!("other")),("status",json!("adopted"))]{
            let mut v=prepared();if k=="selected"{v["index"]=bad}else{v[k]=bad};assert!(decode_review(v.to_string()).is_err());
        }
        assert!(value(r#"{"a":{"x":1,"x":2}}"#).is_err());
        let raw=prepared().to_string();let dup=format!("{},\"winner\":0}}",&raw[..raw.len()-1]);assert!(decode_review(dup).is_err());
    }
    #[test] fn wrong_decision_poisoned_no_extra_dispatch(){
        let mut wrong=prepared();wrong["status"]=json!("adopted");wrong["index"]=json!(1);wrong["receipt"]=json!("actual-receipt");
        let input=stream(&[prepared().to_string(),wrong.to_string()]);let mut c=Typed::resident(Cursor::new(input),Vec::new(),"/target","owner").unwrap();
        assert!(matches!(c.review(&[],"",Order::Max),Err(Error::Invalid(_))));assert!(c.is_active());
        let r=c.review(&[json!({"units":3}),json!({"units":7})],"score",Order::Max).unwrap();
        assert!(matches!(c.approve_keyed(&r.id,0,"application-key"),Err(Error::Unconfirmed("mismatched decision response"))));assert!(!c.is_active());
        assert!(matches!(c.state(),Err(Error::Unconfirmed("typed session inactive"))));assert!(matches!(c.approve_keyed(&r.id,1,"different-key"),Err(Error::Unconfirmed("typed session inactive"))));
        let(_,written)=c.close();let lines:Vec<_>=std::str::from_utf8(&written).unwrap().lines().collect();assert_eq!(lines.len(),2);assert_eq!(value(lines[1]).unwrap()["op"],"approveKeyed");
    }
    #[test] fn receipt_key_action_and_shape(){
        let rid="a".repeat(64);let expected=format!("ha{}",&rid[..30]);let adopt=json!({"id":"receipt","key":expected,"base":0,"parent":null,"state":{"revision":1},"input":{},"quote":{}});
        assert!(checked_receipt(adopt.to_string(),&rid,true).is_ok());assert!(checked_receipt(adopt.to_string(),&rid,false).is_err());
        let mut wrong=adopt.clone();wrong["key"]=json!("wrong-but-nonempty");
        let mut c=Typed::resident(Cursor::new(stream(&[wrong.to_string()])),Vec::new(),"/target","owner").unwrap();assert!(matches!(c.recover(&rid,Action::Adopt,"application-key"),Err(Error::Unconfirmed("receipt identity mismatch"))));assert!(!c.is_active());assert!(c.state().is_err());let(_,out)=c.close();assert_eq!(out.iter().filter(|&&b|b==b'\n').count(),1);
        let undo=json!({"id":"undo","key":format!("hu{}",&rid[..30]),"base":1,"parent":"receipt","state":{"revision":2},"input":null,"quote":null});assert!(checked_receipt(undo.to_string(),&rid,false).is_ok());
    }
}
