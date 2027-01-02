//! Trusted Linux disposable dispatch application using the producer API.
//! Not a general-purpose secure file store; Janus never owns its files.
#[cfg(not(target_os="linux"))]
compile_error!("This disposable fixture requires Linux flock and directory sync.");
use janus_local_typed::{storage::{Storage,serve_executable_storage,STORAGE_LIMIT},Value};
use serde_json::json;
use std::{fs::{self,File,OpenOptions},io::{self,Read,Write},os::{fd::AsRawFd,unix::fs::OpenOptionsExt},path::{Path,PathBuf}};
extern "C" { fn flock(fd:i32,op:i32)->i32; }
fn err()->io::Error{io::Error::new(io::ErrorKind::InvalidData,"dispatch state invalid")}
fn lock(path:&Path)->io::Result<File>{
    let file=OpenOptions::new().create(true).truncate(false).read(true).write(true).mode(0o600).open(path.with_extension("lock"))?;
    loop {if unsafe{flock(file.as_raw_fd(),2)}==0{return Ok(file);}let e=io::Error::last_os_error();if e.kind()!=io::ErrorKind::Interrupted{return Err(e);}}
}
fn load(path:&Path)->io::Result<Value>{
    let mut bytes=Vec::new();
    File::open(path)?.take((STORAGE_LIMIT+1)as u64).read_to_end(&mut bytes)?;
    if bytes.len()>STORAGE_LIMIT{return Err(err());}
    serde_json::from_slice(&bytes).map_err(|_|err())
}
fn publish(path:&Path,data:&Value,mode:&str)->io::Result<()>{
    let bytes=serde_json::to_vec(data).map_err(|_|err())?;
    if bytes.len()>STORAGE_LIMIT{return Err(err());}
    let parent=path.parent().ok_or_else(err)?;
    let temp=parent.join(format!(".dispatch-{}.tmp",std::process::id()));
    let mut f=OpenOptions::new().create_new(true).write(true).mode(0o600).open(&temp)?;
    let result=(||{
        f.write_all(&bytes)?;f.sync_all()?;drop(f);
        if mode=="before"{std::process::exit(90);}
        fs::rename(&temp,path)?;
        File::open(parent)?.sync_all()?;
        if mode=="after"{std::process::exit(91);}
        Ok(())
    })();
    if result.is_err(){let _=fs::remove_file(&temp);}
    result
}
fn natural(v:&Value)->io::Result<u64>{v.as_u64().filter(|n|*n<=9_007_199_254_740_991).ok_or_else(err)}
fn business(old:&Value,next:&Value)->io::Result<()>{
    if old.as_object().map(|o|o.len())!=Some(2)||next.as_object().map(|o|o.len())!=Some(2){return Err(err());}
    let r=natural(&old["revision"])?;let n=natural(&next["revision"])?;
    if old!=next&&r.checked_add(1)!=Some(n){return Err(err());}
    let a=old["jobs"].as_array().ok_or_else(err)?;let b=next["jobs"].as_array().ok_or_else(err)?;
    if a.len()!=b.len(){return Err(err());}
    for (x,y) in a.iter().zip(b) {
        if x.as_object().map(|o|o.len())!=Some(3)||y.as_object().map(|o|o.len())!=Some(3)
            ||x["id"]!=y["id"]||x["priority"]!=y["priority"]
            ||!y["id"].as_str().is_some_and(|s|!s.is_empty())||y["assigned"].as_bool().is_none(){
            return Err(err());
        }
        natural(&y["priority"])?;
    }
    Ok(())
}
struct Dispatch{path:PathBuf,mode:String}
impl Storage for Dispatch{
    type Error=io::Error;
    fn read(&mut self)->Result<Value,Self::Error>{let _guard=lock(&self.path)?;let data=load(&self.path)?;data.get("west").cloned().ok_or_else(err)}
    fn commit(&mut self,prior:&Value,next:&Value)->Result<bool,Self::Error>{
        let _guard=lock(&self.path)?;let mut data=load(&self.path)?;
        let now=data.get("west").ok_or_else(err)?;
        if now!=prior{return Ok(false);}
        business(&now["state"],&next["state"])?;
        let stamp=now["stamp"].as_str().ok_or_else(err)?.parse::<u64>().map_err(|_|err())?;
        let advance=stamp.checked_add(1).filter(|n|*n<=9_007_199_254_740_991).ok_or_else(err)?;
        let mut west=next.clone();west["stamp"]=json!(advance.to_string());data["west"]=west;
        publish(&self.path,&data,&self.mode)?;Ok(true)
    }
}
fn run()->Result<(),Box<dyn std::error::Error>>{
    let mut args=std::env::args_os();let _=args.next();
    let path=PathBuf::from(args.next().ok_or_else(err)?);
    let mode=args.next().ok_or_else(err)?.into_string().map_err(|_|err())?;
    if !path.is_absolute()||args.next().is_some(){return Err(err().into());}
    if mode=="peer" {
        let _guard=lock(&path)?;let mut data=load(&path)?;
        let job=data.get_mut("west").and_then(|w|w.get_mut("state")).and_then(|s|s.get_mut("jobs")).and_then(|j|j.get_mut(0)).ok_or_else(err)?;
        job["priority"]=json!(7);publish(&path,&data,"normal")?;return Ok(());
    }
    if !matches!(mode.as_str(),"normal"|"before"|"after"){return Err(err().into());}
    let mut app=Dispatch{path,mode};
    serve_executable_storage(std::io::stdin().lock(),std::io::stdout().lock(),&mut app)?;Ok(())
}
fn main(){if run().is_err(){eprintln!("native dispatch storage failure");std::process::exit(1);}}
