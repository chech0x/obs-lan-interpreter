use obs_lan_interpreter_core::pilot::{PhraseInput,wav_16k};
use std::{env,io::{self,BufRead,BufReader,Read,Write},net::{SocketAddr,TcpListener,TcpStream},process::{Command,Stdio},sync::{Arc,Mutex,mpsc,atomic::{AtomicBool,Ordering}},thread,time::{Duration,Instant,SystemTime,UNIX_EPOCH}};
#[cfg(windows)]
use std::os::windows::process::CommandExt;

const PAGE: &str=include_str!("../../pilot/index.html");
struct Last{seq:u64,data:String,captions:Option<(Caption,Instant)>}
const CAPTION_PAGE:&str=include_str!("../../pilot/captions.html");
const CAPTION_LIFETIME:Duration=Duration::from_secs(5);
type Caption=(String,String);
#[derive(Clone,Copy)]
enum Access{Key,Overlays,RadioAndOverlays}
fn overlay(path:&str)->Option<(usize,bool)>{
    match path{
        "/captions/original"=>Some((0,false)),
        "/captions/translated"=>Some((1,false)),
        "/captions/original/stream"=>Some((0,true)),
        "/captions/translated/stream"=>Some((1,true)),
        _=>None,
    }
}
fn read_access()->Access{
    let Some(path)=env::var_os("OBS_LAN_PILOT_SETTINGS") else{return Access::Key};
    let f=match std::fs::File::open(path){
        Ok(file)=>file,
        Err(_)=>return Access::Key,
    };
    let val=(|| -> Option<serde_json::Value>{
        let mut bytes=vec![];
        f.take(8193).read_to_end(&mut bytes).ok()?;
        if bytes.len()>8192{return None}
        serde_json::from_slice(&bytes).ok()
    })();
    let Some(serde_json::Value::Object(settings))=val else{return Access::Key};
    let Some(mode)=settings.get("fixed_lan_access") else{return Access::RadioAndOverlays};
    match mode.as_str(){
        Some("overlays")=>Access::Overlays,
        Some("radio-overlays")=>Access::RadioAndOverlays,
        _=>Access::Key,
    }
}
fn key_matches(query:&str,key:Option<&str>)->bool{
    key.is_none_or(|expected|query.strip_prefix("key=").is_some_and(|provided|
        provided.len()==expected.len() && provided.bytes().zip(expected.bytes()).fold(0,|acc,(a,b)|acc|a^b)==0
    ))
}
fn permit(path:&str,query:&str,key:Option<&str>,access:Access)->bool{
    key_matches(query,key) || (query.is_empty() && match access{
        Access::Key=>false,
        Access::Overlays=>overlay(path).is_some(),
        Access::RadioAndOverlays=>overlay(path).is_some()||matches!(path,"/"|"/stream"),
    })
}
fn caption_pair(data:&str)->Option<Caption>{
    let packet:serde_json::Value=serde_json::from_str(data).ok()?;
    let text=|key:&str|packet[key].as_str().map(|s|s.trim().chars().take(1500).collect::<String>());
    let (original,translated)=(text("es")?,text("en")?);
    (!original.is_empty()&&!translated.is_empty()).then_some((original,translated))
}
fn caption_payload(text:&str)->String{serde_json::json!({"text":text}).to_string()}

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
    let trace=env::var("OBS_LAN_PILOT_TRACE").as_deref()==Ok("1");
    let mut blocks_read=0u64;
    let mut phrases_cut=0usize;
    if trace { eprintln!("speech-trace stage=ingress-connected"); }
    loop{
        let mut raw=[0u8;960*4];
        if let Err(e)=stream.read_exact(&mut raw){
            let final_phrases=input.finish();
            phrases_cut+=final_phrases.len();
            if trace { eprintln!("speech-trace stage=ingress-ended blocks={blocks_read} phrases={phrases_cut}"); }
            end_audio(blocks,final_phrases);
            if matches!(e.kind(),io::ErrorKind::UnexpectedEof|io::ErrorKind::TimedOut|io::ErrorKind::WouldBlock){return Ok(());}
            return Err(e)
        }
        let mut samples=[0.;960];
        for (a,b) in samples.iter_mut().zip(raw.chunks_exact(4)) { *a=f32::from_le_bytes(b.try_into().unwrap()); }
        blocks_read+=1;
        let ready=input.push(&samples);
        phrases_cut+=ready.len();
        if trace && (blocks_read==1 || !ready.is_empty()) {
            eprintln!("speech-trace stage=ingress-block blocks={blocks_read} phrases={phrases_cut}");
        }
        end_audio(blocks,ready);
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
            let captions=caption_pair(&data).map(|text|(text,Instant::now()));
            let mut last=pubsub.lock().unwrap();last.seq+=1;last.data=data.trim().to_string();last.captions=captions;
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
    let scope=read_access();
    let authorized=key_matches(qs,key.as_deref());
    let valid=permit(path,qs,key.as_deref(),scope);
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
    let caption=overlay(path);
    if let Some((_,false))=caption{
        write!(c,"HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nReferrer-Policy: no-referrer\r\nX-Content-Type-Options: nosniff\r\nContent-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'\r\nCache-Control: no-store\r\nContent-Length: {}\r\n\r\n{}",CAPTION_PAGE.len(),CAPTION_PAGE)?;
        return Ok(())
    }
    if path=="/" {
        write!(c,"HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nReferrer-Policy: no-referrer\r\nCache-Control: no-store\r\nContent-Length: {}\r\n\r\n{}", PAGE.len(),PAGE)?;
        return Ok(())
    }
    if path!="/stream" && caption.is_none() {return c.write_all(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n");}
    // Read through the headers before beginning the long response.
    loop{let mut h=String::new();if reader.read_line(&mut h)?==0||h=="\r\n"{break;}}
    let mut cursor={
        let last=state.lock().unwrap();
        if caption.is_some() && last.captions.as_ref().is_some_and(|(_,at)|at.elapsed()<Duration::from_secs(3)){
            last.seq.saturating_sub(1)
        }else{last.seq}
    };
    c.write_all(b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\n\r\nretry: 1000\n: connected\n\n")?;
    if caption.is_none(){c.write_all(b"event: heartbeat\ndata:{}\n\n")?;}
    let mut beat=Instant::now();
    let mut access_tick=Instant::now();
    let mut showing:Option<Instant>=None;
    loop{
        if !authorized && access_tick.elapsed()>=Duration::from_secs(1){
            if !permit(path,qs,key.as_deref(),read_access()){return Ok(())}
            access_tick=Instant::now();
        }
        let next={
            let last=state.lock().unwrap();
            if last.seq<=cursor{None}else{
                let item=match caption{
                    Some((role,_))=>last.captions.as_ref().and_then(|(texts,at)|(at.elapsed()<CAPTION_LIFETIME).then(||
                        (caption_payload(if role==0{&texts.0}else{&texts.1}),Some(*at)))),
                    None=>Some((last.data.clone(),None)),
                };
                Some((last.seq,item))
            }
        };
        if let Some((seq,item))=next{
            cursor=seq;
            if let Some((data,at))=item{
                let event=if caption.is_some(){"caption"}else{"audio"};
                write!(c,"id: {seq}\nevent: {event}\ndata: {data}\n\n")?;
                beat=Instant::now();showing=at;
            }
        }
        if showing.is_some_and(|at|at.elapsed()>=CAPTION_LIFETIME){
            c.write_all(b"event: clear\ndata: {}\n\n")?;showing=None;beat=Instant::now();
        }else if beat.elapsed()>Duration::from_secs(3){
            if caption.is_none(){c.write_all(b"event: heartbeat\ndata:{}\n\n")?;}
            else{c.write_all(b": waiting\n\n")?;}
            beat=Instant::now();
        }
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
    let state=Arc::new(Mutex::new(Last{seq,data:String::new(),captions:None}));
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

#[cfg(test)]
mod overlay_contract {
    use super::*;
    #[test]
    fn keyless_policy_does_not_expose_admin_or_allow_bad_keys(){
        for private in ["/model","/_interpreter/health","/admin","/ingress"] {
            assert!(!permit(private,"",Some("secret"),Access::RadioAndOverlays));
        }
        assert!(!permit("/captions/original","",Some("secret"),Access::Key));
        assert!(permit("/captions/original","key=secret",Some("secret"),Access::Key));
        assert!(permit("/captions/translated/stream","",Some("secret"),Access::Overlays));
        assert!(!permit("/stream","",Some("secret"),Access::Overlays));
        assert!(permit("/","",Some("secret"),Access::RadioAndOverlays));
        assert!(permit("/stream","",Some("secret"),Access::RadioAndOverlays));
        assert!(!permit("/captions/translated/stream","key=wrong",Some("secret"),Access::Overlays));
    }
    #[test]
    fn caption_payload_exposes_only_one_text_and_never_audio_or_other_language(){
        let data=r#"{"es":"<img src=x onerror=alert(1)>","en":"translated phrase","audio":"private_audio","codec": "pcm-wav"}"#;
        let texts=caption_pair(data).unwrap();
        let original=caption_payload(&texts.0);
        let translated=caption_payload(&texts.1);
        assert!(!original.contains("translated phrase") && !translated.contains("<img"));
        assert!(!original.contains("private_audio") && !translated.contains("private_audio"));
        assert_eq!(serde_json::from_str::<serde_json::Value>(&original).unwrap()["text"], "<img src=x onerror=alert(1)>");
    }
}
