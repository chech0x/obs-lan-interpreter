use obs_lan_interpreter_core::pilot::{PhraseInput,wav_16k};
use std::{env,io::{self,BufRead,BufReader,Read,Write},net::{SocketAddr,TcpListener,TcpStream},process::{Command,Stdio},sync::{Arc,Mutex,mpsc,atomic::{AtomicBool,Ordering}},thread,time::{Duration,Instant,SystemTime,UNIX_EPOCH}};
#[cfg(windows)]
use std::os::windows::process::CommandExt;

const PAGE: &str=include_str!("../../pilot/index.html");
struct Last{seq:u64,data:String}
type Broadcast=Arc<Mutex<Last>>;
type ModelStatus=Arc<Mutex<String>>;
const MAX_WORKER_LINE: usize = 700_000;

fn verify_audio_marker(line: &str) -> bool {
    line.contains("\"mp3\":") ||
        (line.contains("\"codec\": \"pcm-wav\"") && line.contains("\"audio\":"))
}

fn read_worker_line(from:&mut impl BufRead,status:&ModelStatus)->io::Result<String>{
    loop {
        let mut line=String::new();
        if from.take(MAX_WORKER_LINE as u64).read_line(&mut line)?==0 {return Err(io::Error::other("local worker disconnected"))}
        if !line.ends_with('\n'){return Err(io::Error::other("incomplete audio frame or worker response exceeds byte budget"))}
        let Some(event)=line.trim().strip_prefix("MODEL ") else{return Ok(line)};
        let Some((state,name))=event.split_once(' ') else{continue};
        if matches!(state,"loading"|"ready"|"error") &&
            matches!(name,"tiny"|"base"|"small"|"medium"|"large-v3"|"small-q5_1"|"medium-q5_0"|"large-v3-q5_0"){
            *status.lock().unwrap()=format!("{{\"state\":\"{state}\",\"model\":\"{name}\"}}");
            eprintln!("pilot: Whisper model {state}: {name}");
        }
    }
}

fn end_audio(blocks:&mpsc::SyncSender<Vec<i16>>,phrases:Vec<Vec<i16>>) {
    for phrase in phrases {
        if blocks.try_send(phrase).is_err(){eprintln!("pilot: dropped backlog");}
    }
}
fn read_audio(mut stream:TcpStream,blocks:&mpsc::SyncSender<Vec<i16>>)->io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(8)))?;
    let mut input=PhraseInput::new(600,7_000,90);
    loop{
        let mut raw=[0u8;960*4];
        if let Err(e)=stream.read_exact(&mut raw){
            end_audio(blocks,input.finish());
            if matches!(e.kind(),io::ErrorKind::UnexpectedEof|io::ErrorKind::TimedOut|io::ErrorKind::WouldBlock){return Ok(());}
            return Err(e)
        }
        let mut samples=[0.;960];
        for (a,b) in samples.iter_mut().zip(raw.chunks_exact(4)) { *a=f32::from_le_bytes(b.try_into().unwrap()); }
        end_audio(blocks,input.push(&samples));
    }
}
fn worker(rx:mpsc::Receiver<Vec<i16>>,pubsub:Broadcast,commands:Vec<String>,ready_flag:Arc<AtomicBool>,model_status:ModelStatus)->io::Result<()>{
    let mut command=Command::new(&commands[0]);
    #[cfg(windows)]
    command.creation_flags(0x08000000); // CREATE_NO_WINDOW for the private pilot adapter.
    let mut child=command.args(&commands[1..]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
    let result=(||{
        let mut to=child.stdin.take().unwrap();
        let mut from=BufReader::new(child.stdout.take().unwrap());
        let ready=read_worker_line(&mut from,&model_status)?;
        if ready.trim()!="READY" {return Err(io::Error::other("local worker unavailable"))}
        eprintln!("pilot: Whisper/Piper ready");
        ready_flag.store(true,Ordering::Release);
        for phrase in rx{
            let started=Instant::now();
            let wav=wav_16k(&phrase);
            to.write_all(&(wav.len() as u32).to_le_bytes())?;
            to.write_all(&wav)?;to.flush()?;
            let data=read_worker_line(&mut from,&model_status)?;
            if !verify_audio_marker(&data){continue}
            let mut last=pubsub.lock().unwrap();last.seq+=1;last.data=data.trim().to_string();
            eprintln!("pilot: published segment {}, worker {:.2}s", last.seq,started.elapsed().as_secs_f64());
        }
        Ok::<(),io::Error>(())
    })();
    ready_flag.store(false,Ordering::Release);
    let _=child.kill();let _=child.wait();result
}
fn handle(mut c:TcpStream,state:Broadcast,key:Option<Arc<str>>,model_status:ModelStatus)->io::Result<()>{
    c.set_read_timeout(Some(Duration::from_secs(4)))?;c.set_write_timeout(Some(Duration::from_secs(4)))?;
    let mut reader=BufReader::new(c.try_clone()?).take(8192);
    let mut line=String::new();reader.read_line(&mut line)?;
    let Some(path)=line.strip_prefix("GET ").and_then(|x|x.split_whitespace().next()) else {return Ok(())};
    let (path,qs)=path.split_once('?').unwrap_or((path,""));
    let valid=key.as_ref().is_none_or(|k| qs.strip_prefix("key=")==Some(k.as_ref()));
    if !valid {return c.write_all(b"HTTP/1.0 403 Forbidden\r\nContent-Length: 0\r\n\r\n");}
    if path=="/_interpreter/health" && key.is_some() {
        // This is an authenticated, generation-specific transport probe, not
        // the Whisper/Piper ready check. It never waits on model or SSE state.
        if let Some(token) = env::var("OBS_LAN_PILOT_HEALTH").ok()
            .filter(|s| s.len()==32 && s.bytes().all(|b| b.is_ascii_hexdigit())) {
            write!(c,"HTTP/1.0 200 OK\r\nCache-Control: no-store\r\nContent-Length: {}\r\n\r\n{}", token.len(), token)?;
            return Ok(());
        }
        return c.write_all(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n");
    }
    if path=="/model" {
        let payload=env::var_os("OBS_LAN_PILOT_MODEL_STATE")
            .and_then(|path| std::fs::read_to_string(path).ok())
            .unwrap_or_else(|| model_status.lock().unwrap().clone());
        write!(c,"HTTP/1.0 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nCache-Control: no-store\r\nContent-Length: {}\r\n\r\n{}",payload.len(),payload)?;
        return Ok(())
    }
    if path=="/" {
        write!(c,"HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nReferrer-Policy: no-referrer\r\nCache-Control: no-store\r\nContent-Length: {}\r\n\r\n{}", PAGE.len(),PAGE)?;
        return Ok(())
    }
    if path!="/stream" {return c.write_all(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n");}
    // Read through the headers before beginning the long response.
    loop{let mut h=String::new();if reader.read_line(&mut h)?==0||h=="\r\n"{break;}}
    let mut cursor=state.lock().unwrap().seq;
    c.write_all(b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\n\r\nretry: 1000\n: connected\n\n")?;
    let mut beat=Instant::now();
    loop{
        let next={let last=state.lock().unwrap();if last.seq>cursor{Some((last.seq,last.data.clone()))}else{None}};
        if let Some((seq,data))=next {
            write!(c,"id: {seq}\nevent: audio\ndata: {data}\n\n")?;
            cursor=seq;beat=Instant::now();
        }else if beat.elapsed()>Duration::from_secs(3){c.write_all(b": waiting\n\n")?;beat=Instant::now();}
        thread::sleep(Duration::from_millis(50));
    }
}
fn main()->io::Result<()>{
    #[cfg(windows)]
    if env::var_os("OBS_LAN_PILOT_WINDOWS_GATE").is_some() {
        let mut gate = [0; 1];
        io::stdin().lock().read_exact(&mut gate)?;
        if gate != [b'!'] { return Err(io::Error::other("invalid private owner gate")); }
        thread::spawn(|| {
            let _ = io::copy(&mut io::stdin().lock(), &mut io::sink());
            std::process::exit(0);
        });
    }
    let args:Vec<String>=env::args().skip(1).collect();
    if args.len()<2{return Err(io::Error::other("usage: pilot HTTP_ADDR WORKER [ARGS...]"))}
    let addr:SocketAddr=args[0].parse().map_err(io::Error::other)?;
    let key=env::var("OBS_LAN_PILOT_KEY").ok().map(Arc::<str>::from);
    if !addr.ip().is_loopback()&&!key.as_ref().is_some_and(|s|s.len()==32&&s.bytes().all(|b|b.is_ascii_hexdigit())) {
        return Err(io::Error::other("LAN pilot requires OBS_LAN_PILOT_KEY with 32 random hexadecimal characters"));
    }
    let pcm_port:u16=env::var("OBS_LAN_PILOT_PCM_PORT").unwrap_or_else(|_|"8766".to_string()).parse().map_err(io::Error::other)?;
    let ingress=TcpListener::bind(("127.0.0.1",pcm_port))?;
    let http=TcpListener::bind(addr)?;
    let seq=SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis() as u64;
    let state=Arc::new(Mutex::new(Last{seq,data:String::new()}));
    let (tx,rx)=mpsc::sync_channel(2);
    let render=state.clone();let command=args[1..].to_vec();
    let ready=Arc::new(AtomicBool::new(false));
    let model_status=Arc::new(Mutex::new(String::from("{\"state\":\"starting\",\"model\":null}")));
    let worker_status=model_status.clone();
    if let Some(path)=env::var_os("OBS_LAN_PILOT_READY") {
        let flag=ready.clone();
        thread::spawn(move||loop{
            if flag.load(Ordering::Acquire) {
                let stamp=SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs();
                let _=std::fs::write(&path,stamp.to_string());
            }
            thread::sleep(Duration::from_millis(500));
        });
    }
    thread::spawn(move||{if let Err(e)=worker(rx,render,command,ready,worker_status){eprintln!("pilot worker: {e}");std::process::exit(2);}});
    thread::spawn(move||{for stream in ingress.incoming().flatten(){if let Err(e)=read_audio(stream,&tx){eprintln!("pilot input: {e}");}}});
    eprintln!("pilot: local ingress 127.0.0.1:{pcm_port}, listeners {addr}");
    let permits=Arc::new(std::sync::atomic::AtomicUsize::new(0));
    use std::sync::atomic::Ordering::Relaxed;
    for c in http.incoming().flatten(){
        if permits.fetch_add(1,Relaxed)>=12{permits.fetch_sub(1,Relaxed);continue;}
        let (s,k,n,m)=(state.clone(),key.clone(),permits.clone(),model_status.clone());
        thread::spawn(move||{let _=handle(c,s,k,m);n.fetch_sub(1,Relaxed);});
    }
    Ok(())
}

#[cfg(test)]
mod model_protocol {
    use super::*;
    #[test]
    fn handles_wav_and_legacy_mp3_but_caps_worker_frames() {
        assert!(verify_audio_marker(r#"{"mp3":"AQID"}"#));
        assert!(verify_audio_marker(r#"{"codec": "pcm-wav", "audio": "AQID"}"#));
        assert!(!verify_audio_marker(r#"{"codec": "unknown", "audio": "AQID"}"#));
        let status = Arc::new(Mutex::new(String::new()));
        let mut frame = vec![b'X'; MAX_WORKER_LINE + 10];
        frame.push(b'\n');
        let mut wire = io::Cursor::new(frame);
        assert!(read_worker_line(&mut wire, &status).is_err());
        assert_eq!(wire.position(), MAX_WORKER_LINE as u64);
    }
    #[test]
    fn reports_whisper_confirmation_not_just_selection() {
        let state=Arc::new(Mutex::new(String::new()));
        let mut wire=io::Cursor::new(b"MODEL loading medium\nREADY\nMODEL ready medium\nRESULT\nMODEL error large-v3\nERROR\n");
        assert_eq!(read_worker_line(&mut wire,&state).unwrap().trim(),"READY");
        assert_eq!(*state.lock().unwrap(),r#"{"state":"loading","model":"medium"}"#);
        assert_eq!(read_worker_line(&mut wire,&state).unwrap().trim(),"RESULT");
        assert_eq!(*state.lock().unwrap(),r#"{"state":"ready","model":"medium"}"#);
        assert_eq!(read_worker_line(&mut wire,&state).unwrap().trim(),"ERROR");
        assert_eq!(*state.lock().unwrap(),r#"{"state":"error","model":"large-v3"}"#);
    }
}
