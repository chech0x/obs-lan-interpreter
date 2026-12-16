use obs_lan_interpreter_core::pilot::{PhraseInput,wav_16k};
use std::{env,io::{self,BufRead,BufReader,Read,Write},net::{SocketAddr,TcpListener,TcpStream},process::{Child,Command,Stdio},sync::{Arc,Condvar,Mutex,mpsc,atomic::{AtomicBool,Ordering}},thread,time::{Duration,Instant,SystemTime,UNIX_EPOCH}};
#[cfg(windows)]
use std::os::windows::process::CommandExt;

const PAGE: &str=include_str!("../../pilot/index.html");
struct Last{seq:u64, audio:std::collections::VecDeque<(u64,Arc<str>)>,captions:[CaptionState;2]}
#[derive(Default)]
struct CaptionState { seq:u64, current:Option<(String,Instant)> }
impl CaptionState {
    fn push(&mut self,text:String,at:Instant) {
        self.seq+=1;
        self.current=Some((text,at));
    }
}
const EVENT_HISTORY:usize=24;
impl Last {
    fn push_audio(&mut self,data:&str,captions:Option<(Caption,Instant)>,refresh_caption:bool)->u64 {
        self.seq+=1;
        if self.audio.len()>=EVENT_HISTORY {self.audio.pop_front();}
        self.audio.push_back((self.seq,Arc::from(data.trim())));
        if let Some(((original,translated),at))=captions.filter(|_|refresh_caption) {
            self.captions[0].push(original,at);
            self.captions[1].push(translated,at);
        }
        self.seq
    }
}
fn stream_part(data:&str)->Option<u64>{
    if !data.contains(r#""stream_part""#){return None;}
    serde_json::from_str::<serde_json::Value>(data).ok()?["stream_part"].as_u64()
}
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

struct Publication {
    last: Mutex<Last>,
    changed: Condvar,
}
type Broadcast=Arc<Publication>;
type ModelStatus=Arc<Mutex<String>>;
const MAX_WORKER_LINE: usize = 700_000;

fn verify_audio_marker(line: &str) -> bool {
    line.contains("\"mp3\":") ||
        (line.contains("\"codec\": \"pcm-wav\"") && line.contains("\"audio\":"))
}

fn known_whisper_model(name: &str) -> bool {
    include_str!("../../obs/whisper-catalog.h").lines().any(|row| {
        row.trim_start()
            .strip_prefix("{\"")
            .and_then(|entry| entry.split_once('"'))
            .is_some_and(|(id, _)| id == name)
    })
}

#[cfg(test)]
#[test]
fn browser_model_status_accepts_expanded_catalog() {
    let status = Arc::new(Mutex::new(String::new()));
    for model in ["tiny.en", "large-v1", "large-v2", "large-v3-turbo", "medium-q5_0"] {
        let event = format!("MODEL loading {model}\nREADY\n");
        assert_eq!(read_worker_line(&mut event.as_bytes(), &status).unwrap().trim(), "READY");
        assert_eq!(*status.lock().unwrap(), format!("{{\"state\":\"loading\",\"model\":\"{model}\"}}"));
    }
    assert!(!known_whisper_model("large-v3-turbo-fake"));
}
fn read_worker_line(from:&mut impl BufRead,status:&ModelStatus)->io::Result<String>{
    loop {
        let mut line=String::new();
        if from.take(MAX_WORKER_LINE as u64).read_line(&mut line)?==0 {return Err(io::Error::other("local worker disconnected"))}
        if !line.ends_with('\n'){return Err(io::Error::other("incomplete audio frame or worker response exceeds byte budget"))}
        let Some(event)=line.trim().strip_prefix("MODEL ") else{return Ok(line)};
        let Some((state,name))=event.split_once(' ') else{continue};
        if matches!(state,"loading"|"ready"|"error") &&
            known_whisper_model(name){
            *status.lock().unwrap()=format!("{{\"state\":\"{state}\",\"model\":\"{name}\"}}");
            eprintln!("pilot: Whisper model {state}: {name}");
        }
    }
}

// Shared wall clock for correlating opt-in events across the local processes.
fn trace_us() -> u128 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_micros()
}

fn preview_enabled()->bool {
    option_env!("OBS_LAN_LOCAL_PREVIEW_TRIAL")==Some("1") ||
        env::var("OBS_LAN_BENCH_SPECULATE").as_deref()==Ok("1")
}
enum PhraseJob { Preview(Vec<i16>), Final(Vec<i16>) }
type Outstanding=Arc<std::sync::atomic::AtomicUsize>;
fn enqueue(blocks:&mpsc::SyncSender<PhraseJob>,count:&Outstanding,job:PhraseJob)->bool {
    count.fetch_add(1,Ordering::AcqRel);
    if blocks.try_send(job).is_ok() {true} else {count.fetch_sub(1,Ordering::AcqRel);false}
}
fn end_audio(blocks:&mpsc::SyncSender<PhraseJob>,count:&Outstanding,phrases:Vec<Vec<i16>>) {
    for phrase in phrases {
        if !enqueue(blocks,count,PhraseJob::Final(phrase)){eprintln!("pilot: dropped backlog");}
    }
}
const SMART_QUIET_MS:u64=300;
const SMART_THRESHOLD:f32=0.90;
struct Smart {
    send:mpsc::SyncSender<(u64,Vec<i16>)>,
    recv:mpsc::Receiver<(u64,f32)>,
    seq:u64,
    busy:bool,
    enabled:Arc<AtomicBool>,
    ready:Arc<AtomicBool>,
}
fn smart_enabled(path:&std::path::Path)->bool {
    (||->Option<bool>{
        let f=std::fs::File::open(path).ok()?;
        let mut raw=Vec::new();
        f.take(8193).read_to_end(&mut raw).ok()?;
        if raw.len()>8192{return Some(false);}
        serde_json::from_slice::<serde_json::Value>(&raw).ok()?["experimental_smart_turn"].as_bool()
    })().unwrap_or(false)
}
impl Smart {
    fn start(worker:&str)->Option<Self> {
        let path=env::current_exe().ok()?.parent()?.join("smart-turn/score_pipe.py");
        if !path.is_file(){return None;}
        let settings=std::path::PathBuf::from(env::var_os("OBS_LAN_PILOT_SETTINGS")?);
        let enabled=Arc::new(AtomicBool::new(smart_enabled(&settings)));
        let flag=enabled.clone();
        let ready=Arc::new(AtomicBool::new(false));
        let warmed=ready.clone();
        let status=settings.with_file_name("smart-turn.json");
        let (send,requests)=mpsc::sync_channel::<(u64,Vec<i16>)>(1);
        let wake=send.clone();
        thread::Builder::new().name("smart-turn-config".into()).spawn(move||{
            let mut requested=false;
            loop {
                let on=smart_enabled(&settings);
                if flag.swap(on,Ordering::AcqRel)!=on {
                    eprintln!("smart-turn mode={}",if on{"on"}else{"off"});
                }
                if on && !requested {requested=wake.try_send((0,Vec::new())).is_ok();}
                thread::sleep(Duration::from_millis(180));
            }
        }).ok()?;
        let (reply,recv)=mpsc::sync_channel(1);
        let worker=worker.to_owned();
        thread::Builder::new().name("smart-turn-ipc".into()).spawn(move ||{
            let mark=|phase:&str|{
                let next=status.with_extension("tmp");
                let value=serde_json::json!({"state":phase,"backend":"cpu"});
                if std::fs::write(&next,value.to_string()).is_ok(){let _=std::fs::rename(next,&status);}
            };
            let Ok((0,_))=requests.recv() else {return;};
            mark("loading");
            let mut command=Command::new(worker);
            #[cfg(windows)]
            command.creation_flags(0x08000000); // CREATE_NO_WINDOW
            let Ok(mut child)=command.arg("-EsB").arg(path).stdin(Stdio::piped())
                .stdout(Stdio::piped()).stderr(Stdio::inherit()).spawn() else {mark("unavailable");return;};
            let mut input=child.stdin.take().unwrap();
            let mut output=child.stdout.take().unwrap();
            let owned=Arc::new(Mutex::new(child));
            let Ok(deadline)=PhraseDeadline::start(owned.clone()) else {
                let mut kid=owned.lock().unwrap();let _=kid.kill();let _=kid.wait();mark("unavailable");return;
            };
            let session=(||->io::Result<()>{
                deadline.set(DeadlineState::Armed(Instant::now()+Duration::from_secs(20)));
                let mut hello=[0u8;4];output.read_exact(&mut hello)?;
                deadline.set(DeadlineState::Idle);
                if &hello!=b"RDY1"{return Err(io::Error::other("bad Smart Turn startup response"));}
                mark("ready");
                warmed.store(true,Ordering::Release);
                eprintln!("smart-turn worker=ready backend=CPU");
                for (id,pcm) in requests {
                    let mut bytes=Vec::with_capacity(pcm.len()*2+4);
                    bytes.extend_from_slice(&((pcm.len()*2) as u32).to_le_bytes());
                    for i in pcm { bytes.extend_from_slice(&i.to_le_bytes()); }
                    let mut out=[0u8;4];
                    deadline.set(DeadlineState::Armed(Instant::now()+Duration::from_secs(3)));
                    input.write_all(&bytes)?;output.read_exact(&mut out)?;
                    deadline.set(DeadlineState::Idle);
                    if reply.send((id,f32::from_le_bytes(out))).is_err(){break;}
                }
                Ok(())
            })();
            let _=deadline.stop();
            warmed.store(false,Ordering::Release);
            let mut child=owned.lock().unwrap();let _=child.kill();let _=child.wait();
            if session.is_err(){mark("unavailable");}
        }).ok()?;
        Some(Self{send,recv,seq:0,busy:false,enabled,ready})
    }
    fn submit(&mut self,pcm:Vec<i16>)->Option<u64>{
        if self.busy{return None;}
        self.seq=self.seq.checked_add(1)?;
        self.send.try_send((self.seq,pcm)).ok()?;
        self.busy=true;
        Some(self.seq)
    }
    fn poll(&mut self)->Option<(u64,f32)>{
        let value=self.recv.try_recv().ok()?;
        self.busy=false;
        Some(value)
    }
}
fn read_audio(mut stream:TcpStream,blocks:&mpsc::SyncSender<PhraseJob>,count:&Outstanding,mut smart:Option<&mut Smart>)->io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(8)))?;
    let mut input=PhraseInput::new(600,7_000,90);
    let trace=env::var("OBS_LAN_PILOT_TRACE").as_deref()==Ok("1");
    let experimental=preview_enabled();
    let mut attempted=None;
    let mut smart_attempted=None;
    let mut smart_request=None;
    let mut blocks_read=0u64;
    let mut phrases_cut=0usize;
    let mut segment_ns=0;
    if trace { eprintln!("speech-trace stage=ingress-connected"); }
    loop{
        let mut raw=[0u8;960*4];
        if let Err(e)=stream.read_exact(&mut raw){
            let final_phrases=input.finish();
            phrases_cut+=final_phrases.len();
            if trace { eprintln!("speech-trace stage=ingress-ended blocks={blocks_read} phrases={phrases_cut}"); }
            end_audio(blocks,count,final_phrases);
            if matches!(e.kind(),io::ErrorKind::UnexpectedEof|io::ErrorKind::TimedOut|io::ErrorKind::WouldBlock){return Ok(());}
            return Err(e)
        }
        let mut samples=[0.;960];
        for (a,b) in samples.iter_mut().zip(raw.chunks_exact(4)) { *a=f32::from_le_bytes(b.try_into().unwrap()); }
        blocks_read+=1;
        let started=trace.then(Instant::now);
        let mut ready=input.push(&samples);
        if let Some(detector)=smart.as_deref_mut() {
            let enabled=detector.enabled.load(Ordering::Acquire);
            if !enabled {smart_request=None; smart_attempted=None;}
            if let Some((id,score))=detector.poll() {
                if let Some((old,seg,sent))=smart_request.take() {
                    let sent:Instant=sent;
                    if id==old && score.is_finite() && score>=SMART_THRESHOLD &&
                        sent.elapsed()<Duration::from_millis(270) &&
                        count.load(Ordering::Acquire)==0 {
                        if let Some(pcm)=input.smart_commit(seg,SMART_QUIET_MS){
                            ready.push(pcm);
                            eprintln!("smart-turn event=cut end_ms={} score={score:.3} at_us={}",seg.end_ms,trace_us());
                        }
                    }
                }
            }
            if enabled && detector.ready.load(Ordering::Acquire) && !detector.busy {
                if let Some(seg)=input.smart_segment(SMART_QUIET_MS) {
                    if smart_attempted!=Some(seg) {
                        smart_attempted=Some(seg);
                        if let Some((_,pcm))=input.smart_snapshot(SMART_QUIET_MS) {
                            if let Some(id)=detector.submit(pcm) {smart_request=Some((id,seg,Instant::now()));}
                        }
                    }
                }
            }
        }
        if let Some(t)=started {segment_ns+=t.elapsed().as_nanos();}
        phrases_cut+=ready.len();
        if trace && (blocks_read==1 || !ready.is_empty()) {
            eprintln!("speech-trace stage=ingress-block blocks={blocks_read} phrases={phrases_cut} at_us={} segment_us={}", trace_us(), segment_ns/1000);
            segment_ns=0;
        }
        if experimental && ready.is_empty() && count.load(Ordering::Acquire)==0 {
            if let Some(preview)=input.preview(180,&mut attempted) {
                let _=enqueue(blocks,count,PhraseJob::Preview(preview));
            }
        }
        end_audio(blocks,count,ready);
    }
}
// The single inference worker is allowed to block on its private pipes.
 // A separate timer kills that exact owned child if an in-flight phrase stalls.
 // The native supervisor can then restart the radio with its existing URL.
struct PhraseDeadline {
    state: Arc<(Mutex<DeadlineState>,Condvar)>,
    handle:thread::JoinHandle<()>,
}
enum DeadlineState { Idle, Armed(Instant), Stopped, Expired }
impl PhraseDeadline {
    fn start(child:Arc<Mutex<Child>>) -> io::Result<Self> {
        let state=Arc::new((Mutex::new(DeadlineState::Idle),Condvar::new()));
        let watch=state.clone();
        let handle=thread::Builder::new().name("phrase-deadline".into()).spawn(move ||{
            let (gate,event)=&*watch;
            let mut x=gate.lock().unwrap();
            loop {
                match *x {
                    DeadlineState::Idle=>x=event.wait(x).unwrap(),
                    DeadlineState::Armed(at)=>{
                        let delay=at.saturating_duration_since(Instant::now());
                        if delay.is_zero() {
                            *x=DeadlineState::Expired;
                            drop(x);
                            let _=child.lock().unwrap().kill();
                            return;
                        }
                        (x,_)=event.wait_timeout(x,delay).unwrap();
                    }
                    DeadlineState::Stopped|DeadlineState::Expired=>return,
                }
            }
        })?;
        Ok(Self{state,handle})
    }
    fn set(&self, next:DeadlineState) {
        let (gate,event)=&*self.state;
        let mut x=gate.lock().unwrap();
        if !matches!(*x, DeadlineState::Expired|DeadlineState::Stopped) { *x=next; }
        event.notify_one();
    }
    fn stop(self)->bool {
        self.set(DeadlineState::Stopped);
        let _=self.handle.join();
        matches!(*self.state.0.lock().unwrap(),DeadlineState::Expired)
    }
}
const PHRASE_WORKER_BUDGET:Duration=Duration::from_secs(30);
fn settings_snapshot(model_status:&ModelStatus)->Option<(Vec<u8>,String)> {
    let status=if let Some(path)=env::var_os("OBS_LAN_PILOT_MODEL_STATE"){
        let file=std::fs::File::open(path).ok()?;
        let mut status=String::new();
        file.take(4097).read_to_string(&mut status).ok()?;
        if status.len()>4096 {return None;}
        status
    }else{
        model_status.lock().ok()?.clone()
    };
    if serde_json::from_str::<serde_json::Value>(&status).ok()?["state"]!="ready" {return None;}
    let file=std::fs::File::open(env::var_os("OBS_LAN_PILOT_SETTINGS")?).ok()?;
    let mut settings=Vec::new();
    file.take(8193).read_to_end(&mut settings).ok()?;
    if settings.len()>8192 || serde_json::from_slice::<serde_json::Value>(&settings).ok()?["translation_engine"]!="argos" {return None;}
    Some((settings,status))
}
struct PendingCount<'a>(&'a Outstanding);
impl Drop for PendingCount<'_> {
    fn drop(&mut self) {self.0.fetch_sub(1,Ordering::AcqRel);}
}
// Distinct overlay streams must not consume radio sequence IDs or refresh
// another language's expiry when Piper publishes the corresponding audio.
fn publish_worker_event(pubsub:&Broadcast,data:&str,trace:bool)->bool {
    if !data.contains(r#""event""#) {return false;}
    let Ok(event)=serde_json::from_str::<serde_json::Value>(data) else{return false};
    let (role,key)=match event["event"].as_str() {
        Some("original")=>(0,"es"),
        Some("translated")=>(1,"en"),
        Some("audio")=>{
            if verify_audio_marker(data) {
                let seq=pubsub.last.lock().unwrap().push_audio(data,None,false);
                if trace {eprintln!("speech-trace stage=published seq={seq} at_us={}",trace_us());}
                pubsub.changed.notify_all();
            }
            return true;
        }
        _=>return false,
    };
    if let Some(text)=event[key].as_str().map(str::trim).filter(|s|!s.is_empty()) {
        let text=text.chars().take(1500).collect::<String>();
        pubsub.last.lock().unwrap().captions[role].push(text,Instant::now());
        if trace {eprintln!("speech-trace stage=caption-published role={role} at_us={}",trace_us());}
        pubsub.changed.notify_all();
    }
    true
}
fn publish(pubsub:&Broadcast,data:&str,trace:bool){
    if !verify_audio_marker(data){return;}
    let refresh=stream_part(data)!=Some(1);
    let captions=refresh.then(||caption_pair(data).map(|text|(text,Instant::now()))).flatten();
    let seq=pubsub.last.lock().unwrap().push_audio(data,captions,refresh);
    if trace {eprintln!("speech-trace stage=published seq={seq} at_us={}",trace_us());}
    pubsub.changed.notify_all();
}
fn worker(rx:mpsc::Receiver<PhraseJob>,count:Outstanding,pubsub:Broadcast,commands:Vec<String>,ready_flag:Arc<AtomicBool>,model_status:ModelStatus)->io::Result<()>{
    let mut command=Command::new(&commands[0]);
    let split_dir=env::var_os("OBS_LAN_PIPER_CHUNKS_DIR").map(std::path::PathBuf::from).or_else(||
        env::current_exe().ok().and_then(|exe|exe.parent().map(|d|d.join("piper-stream")))
           .filter(|d|d.join("en_US-ljspeech-medium.decoder.onnx").is_file()));
    let split=split_dir.is_some();
    if let Some(dir)=split_dir { command.env("OBS_LAN_PIPER_CHUNKS_DIR",dir); }
    #[cfg(windows)]
    command.creation_flags(0x08000000); // CREATE_NO_WINDOW for the private pilot adapter.
    if !split && !preview_enabled() { command.env("OBS_LAN_WORKER_EVENTS","1"); }
    let mut child=command.args(&commands[1..]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
    let mut to=child.stdin.take().unwrap();
    let mut from=BufReader::new(child.stdout.take().unwrap());
    let child=Arc::new(Mutex::new(child));
    let watchdog=match PhraseDeadline::start(child.clone()) {
        Ok(watchdog)=>watchdog,
        Err(e)=>{let mut child=child.lock().unwrap();let _=child.kill();let _=child.wait();return Err(e);}
    };
    let result=(||{
        let ready=read_worker_line(&mut from,&model_status)?;
        if ready.trim()!="READY" {return Err(io::Error::other("local worker unavailable"))}
        eprintln!("pilot: Whisper/Piper ready");
        ready_flag.store(true,Ordering::Release);
        let trace=env::var("OBS_LAN_PILOT_TRACE").as_deref()==Ok("1");
        let trace_fast=preview_enabled();
        let (replies_tx,replies)=mpsc::sync_channel(1);
        let feed=pubsub.clone();
        let status=model_status.clone();
        thread::Builder::new().name("speech-events".into()).spawn(move ||{
            loop {
                match read_worker_line(&mut from,&status) {
                    Ok(data) if publish_worker_event(&feed,&data,trace)=>{},
                    Ok(data)=>{if replies_tx.send(Ok(data)).is_err(){return;}},
                    Err(error)=>{let _=replies_tx.send(Err(error));return;}
                }
            }
        })?;
        let reply=||replies.recv().map_err(|_|io::Error::other("speech worker disconnected"))?;
        let mut cached=None::<(Vec<i16>,(Vec<u8>,String),String)>;
        let mut decode=|phrase:&[i16],preview:bool|->io::Result<String>{
            let wav=wav_16k(phrase);
            watchdog.set(DeadlineState::Armed(Instant::now()+PHRASE_WORKER_BUDGET));
            let len=wav.len() as u32 | if split && preview {1<<31} else {0};
            to.write_all(&len.to_le_bytes())?;
            to.write_all(&wav)?;to.flush()?;
            let mut data=reply()?;
            if split && !preview && stream_part(&data)==Some(0) {
                publish(&pubsub,&data,trace);
                data=reply()?;
                if stream_part(&data)!=Some(1) {data.clear();}
            }
            watchdog.set(DeadlineState::Idle);
            Ok(data)
        };
        for job in rx {
            let _pending=PendingCount(&count);
            let phrase=match job {
                PhraseJob::Final(phrase)=>phrase,
                PhraseJob::Preview(phrase)=>{
                    cached=None;
                    if let Some(stamp)=settings_snapshot(&model_status) {
                        let data=decode(&phrase,true)?;
                        if verify_audio_marker(&data) && serde_json::from_str::<serde_json::Value>(&data).is_ok_and(|v| v["translation_engine"]=="argos") &&
                            settings_snapshot(&model_status).as_ref()==Some(&stamp) {
                            cached=Some((phrase,stamp,data));
                            if trace_fast {eprintln!("speech-trace stage=preview-ready at_us={}",trace_us());}
                        }
                    }
                    continue;
                }
            };
            if trace {eprintln!("speech-trace stage=dequeue at_us={}",trace_us());}
            let started=Instant::now();
            let data=match cached.take(){
                Some((audio,stamp,data)) if audio==phrase && settings_snapshot(&model_status).as_ref()==Some(&stamp)=>{
                    if trace_fast {eprintln!("speech-trace stage=preview-reused at_us={}",trace_us());}
                    data
                },
                Some(_)=>{
                    if trace_fast {eprintln!("speech-trace stage=preview-rejected at_us={}",trace_us());}
                    decode(&phrase,false)?
                },
                None=>decode(&phrase,false)?,
            };
            if !verify_audio_marker(&data){continue}
            if trace {eprintln!("speech-trace stage=worker-read at_us={}",trace_us());}
            publish(&pubsub,&data,trace);
            eprintln!("pilot: published segment, worker {:.2}s",started.elapsed().as_secs_f64());
        }
        Ok::<(),io::Error>(())
    })();
    ready_flag.store(false,Ordering::Release);
    let timed_out=watchdog.stop();
    let mut child=child.lock().unwrap();
    let _=child.kill();let _=child.wait();
    if timed_out {Err(io::Error::new(io::ErrorKind::TimedOut,"local inference phrase exceeded time budget"))} else {result}
}
// Keep waiting for a slow client out of the publication lock and bound it
// across all partial writes of an event. Use readiness, not a retry timer.
#[cfg(unix)]
fn wait_writable(c: &TcpStream, timeout_ms: i32) -> io::Result<bool> {
    use std::os::fd::AsRawFd;
    use std::ffi::{c_int,c_short};
    #[cfg(any(target_os="linux",target_os="android"))]
    type Nfds = std::ffi::c_ulong;
    #[cfg(not(any(target_os="linux",target_os="android")))]
    type Nfds = std::ffi::c_uint;
    #[repr(C)]
    struct PollFd { fd:c_int, events:c_short, revents:c_short }
    extern "C" { fn poll(fds:*mut PollFd,count:Nfds,timeout:c_int)->c_int; }
    let mut fd=PollFd {fd:c.as_raw_fd(),events:0x0004,revents:0};
    // poll only borrows one initialized descriptor during the call.
    let ready=unsafe { poll(&mut fd,1,timeout_ms) };
    match ready { -1=>Err(io::Error::last_os_error()), 0=>Ok(false), _=>Ok(true) }
}
#[cfg(windows)]
fn wait_writable(c: &TcpStream, timeout_ms: i32) -> io::Result<bool> {
    use std::os::windows::io::AsRawSocket;
    #[repr(C)]
    struct PollFd { fd:usize, events:i16, revents:i16 }
    #[link(name="Ws2_32")]
    extern "system" {
        fn WSAPoll(fds:*mut PollFd,count:u32,timeout:i32)->i32;
        fn WSAGetLastError()->i32;
    }
    let mut fd=PollFd {fd:c.as_raw_socket() as usize,events:0x0010,revents:0};
    // The socket stays alive, and WSAPoll returns before this buffer is dropped.
    let ready=unsafe { WSAPoll(&mut fd,1,timeout_ms) };
    match ready { -1=>Err(io::Error::from_raw_os_error(unsafe {WSAGetLastError()})), 0=>Ok(false), _=>Ok(true) }
}
const STREAM_WRITE_BUDGET:Duration=Duration::from_millis(750);
fn write_event(c:&mut TcpStream, data:&[u8], budget:Duration)->io::Result<()> {
    write_event_with(c,data,budget,wait_writable)
}
fn write_event_with<W: Write>(c: &mut W, mut data: &[u8], budget: Duration,
    wait: impl Fn(&W, i32) -> io::Result<bool>) -> io::Result<()> {
    let deadline=Instant::now()+budget;
    while !data.is_empty() {
        let left=deadline.saturating_duration_since(Instant::now());
        if left.is_zero() {return Err(io::ErrorKind::TimedOut.into());}
        match c.write(data) {
            Ok(0)=>return Err(io::ErrorKind::WriteZero.into()),
            Ok(n)=>data=&data[n..],
            Err(e) if e.kind()==io::ErrorKind::Interrupted=>{},
            Err(e) if e.kind()==io::ErrorKind::WouldBlock=>{
                let ms=left.as_millis().max(1).min(i32::MAX as u128) as i32;
                match wait(c,ms) {
                    Ok(true)=>{},
                    Ok(false) if Instant::now()>=deadline=>return Err(io::ErrorKind::TimedOut.into()),
                    Ok(false)=>{},
                    Err(e) if e.kind()==io::ErrorKind::Interrupted=>{},
                    Err(e)=>return Err(e),
                }
            }
            Err(e)=>return Err(e),
        }
    }
    Ok(())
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
        let last=state.last.lock().unwrap();
        if let Some((role,_))=caption {
            let value=&last.captions[role];
            if value.current.as_ref().is_some_and(|(_,at)|at.elapsed()<Duration::from_secs(3)){
                value.seq.saturating_sub(1)
            }else{value.seq}
        }else{last.seq}
    };
    drop(reader);
    c.set_nonblocking(true)?;
    write_event(&mut c,b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\n\r\nretry: 1000\n: connected\n\n",STREAM_WRITE_BUDGET)?;
    if caption.is_none(){write_event(&mut c,b"event: heartbeat\ndata:{}\n\n",STREAM_WRITE_BUDGET)?;}
    let trace=env::var("OBS_LAN_PILOT_TRACE").as_deref()==Ok("1");
    let mut beat=Instant::now();
    let mut access_tick=Instant::now();
    let mut showing:Option<Instant>=None;
    loop{
        if !authorized && access_tick.elapsed()>=Duration::from_secs(1){
            if !permit(path,qs,key.as_deref(),read_access()){return Ok(())}
            access_tick=Instant::now();
        }
        let next={
            let last=state.last.lock().unwrap();
            if let Some((role,_))=caption {
                let value=&last.captions[role];
                if value.seq<=cursor {None}else{
                    let item=value.current.as_ref().and_then(|(text,at)|(at.elapsed()<CAPTION_LIFETIME).then(||
                        (Arc::<str>::from(caption_payload(text)),Some(*at))));
                    Some((value.seq,item))
                }
            }else if last.seq<=cursor {None}else{
                if last.audio.front().is_some_and(|(seq,_)|*seq>cursor.saturating_add(1)){
                    return Err(io::Error::other("radio client exceeded retained event window"));
                }
                last.audio.iter().find(|(seq,_)|*seq>cursor).map(|(seq,data)|(*seq,Some((data.clone(),None))))
            }
        };
        if let Some((seq,item))=next{
            cursor=seq;
            if let Some((data,at))=item{
                let event=if caption.is_some(){"caption"}else{"audio"};
                let frame=format!("id: {seq}\nevent: {event}\ndata: {data}\n\n");
                write_event(&mut c,frame.as_bytes(),STREAM_WRITE_BUDGET)?;
                if trace && caption.is_none() {eprintln!("speech-trace stage=sse-write seq={seq} at_us={}",trace_us());}
                beat=Instant::now();showing=at;
            }
        }
        if showing.is_some_and(|at|at.elapsed()>=CAPTION_LIFETIME){
            write_event(&mut c,b"event: clear\ndata: {}\n\n",STREAM_WRITE_BUDGET)?;showing=None;beat=Instant::now();
        }else if beat.elapsed()>Duration::from_secs(3){
            if caption.is_none(){write_event(&mut c,b"event: heartbeat\ndata:{}\n\n",STREAM_WRITE_BUDGET)?;}
            else{write_event(&mut c,b": waiting\n\n",STREAM_WRITE_BUDGET)?;}
            beat=Instant::now();
        }
        // Wait for a new sequence or the next timed obligation. Recheck the
        // sequence under the same lock so a publish between writes is observed.
        let mut deadline = beat + Duration::from_secs(3);
        if !authorized { deadline = deadline.min(access_tick + Duration::from_secs(1)); }
        if let Some(at) = showing { deadline = deadline.min(at + CAPTION_LIFETIME); }
        let last = state.last.lock().unwrap();
        drop(state.changed.wait_timeout_while(last, deadline.saturating_duration_since(Instant::now()),
                                              |value| caption.map_or(value.seq,|(role,_)|value.captions[role].seq) <= cursor).unwrap());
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
    let state=Arc::new(Publication { last: Mutex::new(Last{seq,audio:std::collections::VecDeque::with_capacity(EVENT_HISTORY),captions:Default::default()}), changed: Condvar::new() });
    let (tx,rx)=mpsc::sync_channel(2);
    let outstanding:Outstanding=Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let worker_count=outstanding.clone();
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
    thread::spawn(move||{if let Err(e)=worker(rx,worker_count,render,command,ready,worker_status){eprintln!("pilot worker: {e}");std::process::exit(2);}});
    let mut smart=Smart::start(&args[1]);
    thread::spawn(move||{for stream in ingress.incoming().flatten(){
        if let Err(e)=read_audio(stream,&tx,&outstanding,smart.as_mut()){eprintln!("pilot input: {e}");}
    }});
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

#[cfg(test)]
mod event_writes {
    use super::*;
    fn pair()->(TcpStream,TcpStream) {
        let listener=TcpListener::bind("127.0.0.1:0").unwrap();
        let peer=TcpStream::connect(listener.local_addr().unwrap()).unwrap();
        let (sender,_)=listener.accept().unwrap();
        sender.set_nonblocking(true).unwrap();
        peer.set_read_timeout(Some(Duration::from_secs(2))).unwrap();
        (sender,peer)
    }
    struct Stalled;
    impl Write for Stalled {
        fn write(&mut self, _: &[u8]) -> io::Result<usize> {
            Err(io::ErrorKind::WouldBlock.into())
        }
        fn flush(&mut self) -> io::Result<()> { Ok(()) }
    }
    #[test]
    fn backpressure_times_out_and_a_fast_socket_receives_the_exact_frame() {
        // Model a socket that stopped accepting bytes instead of betting on
        // loopback buffer sizes, which differ across runners and OSes.
        let (started,ready)=mpsc::sync_channel(1);
        let blocked=thread::spawn(move||{
            write_event_with(&mut Stalled,b"pending",Duration::from_millis(200),|_,ms|{
                let _=started.try_send(());
                thread::sleep(Duration::from_millis(ms as u64));
                Ok(false)
            }).unwrap_err().kind()
        });
        ready.recv_timeout(Duration::from_secs(2)).unwrap();
        let (mut fast,mut read)=pair();
        assert!(wait_writable(&fast, 100).unwrap());
        let frame=b"id: 5\nevent: audio\ndata: packet\n\n";
        write_event(&mut fast,frame,Duration::from_millis(100)).unwrap();
        let mut output=[0;35];
        read.read_exact(&mut output[..frame.len()]).unwrap();
        assert_eq!(&output[..frame.len()],frame);
        assert_eq!(blocked.join().unwrap(),io::ErrorKind::TimedOut);
    }
}

#[cfg(all(test,unix))]
#[test]
fn phrase_watchdog_can_disarm_then_unblock_the_exact_hung_worker() {
    let mut child=Command::new("/bin/sleep").arg("60").stdout(Stdio::piped()).spawn().unwrap();
    let mut stdout=child.stdout.take().unwrap();
    let child=Arc::new(Mutex::new(child));
    let watch=PhraseDeadline::start(child.clone()).unwrap();
    watch.set(DeadlineState::Armed(Instant::now()+Duration::from_secs(10)));
    watch.set(DeadlineState::Idle);
    assert!(child.lock().unwrap().try_wait().unwrap().is_none());
    watch.set(DeadlineState::Armed(Instant::now()+Duration::from_millis(100)));
    assert_eq!(stdout.read(&mut [0;1]).unwrap(),0);
    assert!(watch.stop());
    assert!(!child.lock().unwrap().wait().unwrap().success());
}

#[test]
fn radio_history_retains_both_parts_and_bounds_lag() {
    let mut last=Last{seq:0,audio:Default::default(),captions:Default::default()};
    assert_eq!(last.push_audio("first",None,true),1);
    assert_eq!(last.push_audio("rest",None,false),2);
    assert_eq!(&*last.audio.front().unwrap().1,"first");
    assert_eq!(&*last.audio.back().unwrap().1,"rest");
    for _ in 0..30 {last.push_audio("frame",None,true);}
    assert_eq!(last.audio.len(),EVENT_HISTORY);
    assert_eq!(last.audio.front().unwrap().0,9);
}
