//! Dependency-free one-shot and supervised resident clients for a trusted local Janus source SDK.
use std::fmt;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::thread;
use std::time::{Duration, Instant};

const LIMIT: usize = 1024 * 1024;
const DEADLINE: Duration = Duration::from_secs(5);

#[derive(Debug)]
pub enum Error {
    Invalid(&'static str),
    Unconfirmed(&'static str),
    Remote(String),
}
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(s) => write!(f, "not dispatched: {s}"),
            Self::Unconfirmed(s) => write!(f, "unconfirmed: {s}; recover on original owner, do not retry a mutation"),
            Self::Remote(s) => write!(f, "Janus returned {s}; reconcile an uncertain mutation"),
        }
    }
}
impl std::error::Error for Error {}

pub enum Order { Min, Max }
impl Order {
    fn name(&self) -> &'static str { match self { Self::Min => "min", Self::Max => "max" } }
}
pub enum Action { Adopt, Undo }
impl Action {
    fn name(&self) -> &'static str { match self { Self::Adopt => "adopt", Self::Undo => "undo" } }
}
fn quote(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""), '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"), '\r' => out.push_str("\\r"), '\t' => out.push_str("\\t"),
            c if c < '\u{20}' => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"'); out
}
fn read_cap<R: Read + Send + 'static>(reader: R) -> Receiver<std::io::Result<Vec<u8>>> {
    let (send, receive) = mpsc::channel();
    thread::spawn(move || {
        let mut bytes = Vec::new();
        let r = reader.take((LIMIT + 1) as u64).read_to_end(&mut bytes).map(|_| bytes);
        let _ = send.send(r);
    });
    receive
}
fn receive<R>(rx: Receiver<std::io::Result<R>>, until: Instant) -> Result<R, Error> {
    rx.recv_timeout(until.saturating_duration_since(Instant::now()))
        .map_err(|_| Error::Unconfirmed("child stream did not finish"))?
        .map_err(|_| Error::Unconfirmed("child stream failed"))
}

fn review_args(choices_json: &str, metric: &str, order: Order) -> Result<String, Error> {
    let c = choices_json.trim();
    if !c.starts_with('[') || !c.ends_with(']') || c.contains(['\n','\r']) {
        return Err(Error::Invalid("expected one-line JSON alternatives array"));
    }
    Ok(format!("{c},{},{}",quote(metric),quote(order.name())))
}
fn approve_args(id: &str, index: u32, key: &str) -> Result<String, Error> {
    if key.is_empty() { return Err(Error::Invalid("empty approval key")); }
    Ok(format!("{},{index},{}",quote(id),quote(key)))
}
fn undo_args(id: &str, key: &str, parent: &str) -> Result<String, Error> {
    if key.is_empty() || parent.is_empty() { return Err(Error::Invalid("missing reversal or approval key")); }
    Ok(format!("{},{},{}",quote(id),quote(key),quote(parent)))
}
fn recover_args(id: &str, action: Action, key: &str) -> Result<String, Error> {
    if key.is_empty() { return Err(Error::Invalid("empty recovery key")); }
    Ok(format!("{},{},{}",quote(id),quote(action.name()),quote(key)))
}
fn request_text(op:&str,arguments:&str)->Result<String,Error>{
    let request = format!("{{\"op\":{},\"args\":[{arguments}]}}\n", quote(op));
    if request.len() > LIMIT { return Err(Error::Invalid("request exceeds 1 MiB")); }
    Ok(request)
}
fn raw_result(rest:&str)->Result<String,Error>{
        if let Some(value)=rest.strip_prefix("{\"result\":").and_then(|s|s.strip_suffix('}')){
            if !value.is_empty(){return Ok(value.to_owned());}
        }
        if rest.starts_with("{\"error\":") && rest.ends_with('}') {return Err(Error::Remote(rest.to_owned()));}
        Err(Error::Unconfirmed("unexpected response"))
}
mod resident;
pub use resident::Resident;

pub struct Client { launcher: PathBuf, target: PathBuf, owner: String }
impl Client {
    pub fn new(launcher: impl AsRef<Path>, target: impl AsRef<Path>, owner: &str) -> Result<Self, Error> {
        let launcher = launcher.as_ref(); let target = target.as_ref();
        if !launcher.is_absolute() || !target.is_absolute() || owner.is_empty() || owner.contains('\0') {
            return Err(Error::Invalid("absolute launcher/target and original owner required"));
        }
        Ok(Self { launcher: launcher.to_path_buf(), target: target.to_path_buf(), owner: owner.to_owned() })
    }
    pub fn state(&self) -> Result<String, Error> { self.call("state", "") }
    pub fn history(&self) -> Result<String, Error> { self.call("history", "") }
    pub fn resume(&self) -> Result<String, Error> { self.call("resume", "") }
    pub fn inspect(&self, id: &str) -> Result<String, Error> { self.call("inspect", &quote(id)) }
    /// The alternatives are an application-owned, trusted JSON array.
    /// The source SDK validates the complete JSON envelope and input shape.
    pub fn review(&self, choices_json: &str, metric: &str, order: Order) -> Result<String, Error> {
        self.call("review", &review_args(choices_json,metric,order)?)
    }
    pub fn approve_keyed(&self, id: &str, index: u32, key: &str) -> Result<String, Error> {
        self.call("approveKeyed", &approve_args(id,index,key)?)
    }
    pub fn undo_keyed(&self, id: &str, key: &str, parent: &str) -> Result<String, Error> {
        self.call("undoKeyed", &undo_args(id,key,parent)?)
    }
    pub fn recover(&self, id: &str, action: Action, key: &str) -> Result<String, Error> {
        self.call("recover", &recover_args(id,action,key)?)
    }
    fn call(&self, op: &str, arguments: &str) -> Result<String, Error> {
        let request=request_text(op,arguments)?;
        let until = Instant::now() + DEADLINE;
        let mut child = Command::new(&self.launcher).arg("stream").arg(&self.target).arg(&self.owner)
            .env_clear().env("PATH","/usr/bin:/bin").env("LANG","C.UTF-8")
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped())
            .spawn().map_err(|_| Error::Unconfirmed("SDK launcher did not start"))?;
        // Piped handles are established by Command on successful spawn.
        let output = read_cap(child.stdout.take().ok_or(Error::Unconfirmed("no stdout"))?);
        let errors = read_cap(child.stderr.take().ok_or(Error::Unconfirmed("no stderr"))?);
        let mut input = child.stdin.take().ok_or(Error::Unconfirmed("no stdin"))?;
        let (sent, result) = mpsc::channel();
        thread::spawn(move || { let r=input.write_all(request.as_bytes()); drop(input); let _=sent.send(r); });
        let status=loop{
            match child.try_wait(){
                Ok(Some(s)) => break s,
                Ok(None) if Instant::now() < until => thread::sleep(Duration::from_millis(5)),
                _=>{let _=child.kill();let _=child.wait();return Err(Error::Unconfirmed("SDK deadline or process unavailable"))}
            }
        };
        receive(result,until)?;
        let bytes=receive(output,until)?;
        let stderr=receive(errors,until)?;
        if !status.success() || bytes.len()>LIMIT || stderr.len()>LIMIT {
            return Err(Error::Unconfirmed("SDK process failed or response exceeded limit"));
        }
        let text=String::from_utf8(bytes).map_err(|_|Error::Unconfirmed("non-UTF8 reply"))?;
        let rest=text.strip_prefix("{\"ready\":true}\n").and_then(|s|s.strip_suffix('\n')).filter(|s|!s.contains(['\n','\r']))
            .ok_or(Error::Unconfirmed("unexpected framing"))?;
        raw_result(rest)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn quote_preserves_unicode_and_escapes_json_controls() {
        assert_eq!(quote("a\"\\\n\r\t\0é"), "\"a\\\"\\\\\\n\\r\\t\\u0000é\"");
    }
    #[test]
    fn rejects_unpinned_targets_and_empty_keys_before_dispatch() {
        assert!(matches!(Client::new("relative", "/target", "owner"), Err(Error::Invalid(_))));
        assert!(matches!(Client::new("/launcher", "relative", "owner"), Err(Error::Invalid(_))));
        assert!(matches!(Client::new("/launcher", "/target", ""), Err(Error::Invalid(_))));
        let c=Client::new("/not-an-executable", "/target", "owner").unwrap();
        assert!(matches!(c.approve_keyed("id",0,""),Err(Error::Invalid(_))));
        assert!(matches!(c.undo_keyed("id","key",""),Err(Error::Invalid(_))));
        assert!(matches!(c.recover("id",Action::Adopt,""),Err(Error::Invalid(_))));
        assert!(matches!(c.review("[\n]","score",Order::Max),Err(Error::Invalid(_))));
    }
}
