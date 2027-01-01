//! Raw JSON transport over caller-owned handles under janus_resident_run.py.
use std::io::{BufRead, Read, Write};
use std::path::{Path, PathBuf};
use super::{Action, Error, Order, LIMIT, approve_args, quote, recover_args, request_text, raw_result, review_args, undo_args};
const READY: &[u8] = b"{\"ready\":true}\n";

fn frame<R: BufRead>(reader: &mut R, limit: usize) -> Result<Vec<u8>, Error> {
    let mut bytes = Vec::new();
    reader.take((limit+1) as u64).read_until(b'\n', &mut bytes).map_err(|_|Error::Unconfirmed("resident read failed"))?;
    if bytes.len()>limit || bytes.last()!=Some(&b'\n') {
        return Err(Error::Unconfirmed("resident incomplete or oversized frame"));
    }
    Ok(bytes)
}

/// Serial raw session. Use the actual supervisor-provided target/owner args;
/// the supervisor (not these labels) authenticates its original owner.
/// The supervisor owns process deadlines, cancellation and strict JSON
/// envelope validation. Returned JSON values are not typed receipts.
pub struct Resident<R: BufRead, W: Write> {
    reader: R, writer: W, target: PathBuf, owner: String, active: bool,
}
impl<R: BufRead, W: Write> Resident<R,W> {
    pub fn open(mut reader: R, writer: W, target: impl AsRef<Path>, owner: &str) -> Result<Self,Error> {
        let target=target.as_ref();
        if !target.is_absolute() || owner.is_empty() || owner.contains('\0') {
            return Err(Error::Invalid("absolute target and original owner required"));
        }
        if frame(&mut reader,READY.len())?.as_slice()!=READY {
            return Err(Error::Unconfirmed("resident ready mismatch"));
        }
        Ok(Self { reader, writer, target: target.to_path_buf(), owner:owner.to_owned(), active:true })
    }
    pub fn target(&self)->&Path { &self.target }
    pub fn owner(&self)->&str { &self.owner }
    pub fn is_active(&self)->bool { self.active }
    /// Consume the logical session and return caller's handles. End the app so
    /// the supervisor observes EOF. No implicit request, retry or shutdown op.
    pub fn close(self)->(R,W) { (self.reader,self.writer) }
    pub fn state(&mut self)->Result<String,Error> { self.call("state","") }
    pub fn history(&mut self)->Result<String,Error> { self.call("history","") }
    pub fn resume(&mut self)->Result<String,Error> { self.call("resume","") }
    pub fn inspect(&mut self,id:&str)->Result<String,Error> { self.call("inspect",&quote(id)) }
    pub fn review(&mut self,choices_json:&str,metric:&str,order:Order)->Result<String,Error> {
        self.call("review",&review_args(choices_json,metric,order)?)
    }
    pub fn approve_keyed(&mut self,id:&str,index:u32,key:&str)->Result<String,Error> {
        self.call("approveKeyed",&approve_args(id,index,key)?)
    }
    pub fn undo_keyed(&mut self,id:&str,key:&str,parent:&str)->Result<String,Error> {
        self.call("undoKeyed",&undo_args(id,key,parent)?)
    }
    pub fn recover(&mut self,id:&str,action:Action,key:&str)->Result<String,Error> {
        self.call("recover",&recover_args(id,action,key)?)
    }
    fn call(&mut self,op:&str,arguments:&str)->Result<String,Error> {
        if !self.active { return Err(Error::Unconfirmed("resident session inactive")); }
        let request=request_text(op,arguments)?;
        // A write can partially dispatch. Poison before the first write;
        // only a confirmed raw result restores the ability to issue another call.
        self.active=false;
        self.writer.write_all(request.as_bytes()).and_then(|_|self.writer.flush()).map_err(|_|Error::Unconfirmed("resident write failed"))?;
        let bytes=frame(&mut self.reader,LIMIT-READY.len())?;
        let text=std::str::from_utf8(&bytes).map_err(|_|Error::Unconfirmed("non-UTF8 reply"))?;
        let reply=text.strip_suffix('\n').filter(|s|!s.contains(['\n','\r'])).ok_or(Error::Unconfirmed("unexpected framing"))?;
        let value=raw_result(reply)?;
        self.active=true;Ok(value)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;
    #[test] fn one_request_after_invalid_or_lost_response() {
        let mut c=Resident::open(Cursor::new(b"{\"ready\":true}\nnot-json\n"),Vec::new(),"/target","owner").unwrap();
        assert!(matches!(c.approve_keyed("id",0,""),Err(Error::Invalid(_))));assert!(c.is_active());
        assert!(matches!(c.state(),Err(Error::Unconfirmed(_))));assert!(!c.is_active());
        assert!(matches!(c.approve_keyed("id",0,"new-key"),Err(Error::Unconfirmed(_))));
        let (_,written)=c.close();assert_eq!(written,b"{\"op\":\"state\",\"args\":[]}\n");
    }
    #[test] fn exact_ready_and_bounded_reply() {
        assert!(Resident::open(Cursor::new(b"{\"ready\":false}\n"),Vec::new(),"/target","owner").is_err());
        let mut input=READY.to_vec();input.extend(std::iter::repeat_n(b'x',LIMIT));
        let mut c=Resident::open(Cursor::new(input),Vec::new(),"/target","owner").unwrap();assert!(c.state().is_err());assert!(!c.is_active());
    }
    #[test] fn success_then_remote_error_stops_session() {
        let mut c=Resident::open(Cursor::new(b"{\"ready\":true}\n{\"result\":{\"revision\":0}}\n{\"error\":\"refused\"}\n"),Vec::new(),"/target","owner").unwrap();
        assert_eq!(c.state().unwrap(),"{\"revision\":0}");assert!(matches!(c.approve_keyed("id",0,"unique"),Err(Error::Remote(_))));assert!(!c.is_active());
    }
}
