const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const raw = fs.readFileSync(__dirname+'/index.html','utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
const el = new Map(), started = [], stopped = [];
const get = id => {
  if (!el.has(id)) el.set(id,{style:{setProperty(){}},classList:{toggle(){}},append(){},addEventListener(k,v){this[k]=v;}});
  return el.get(id);
};
let stream;
const streams=[], timers=new Map(), win={}, doc={};
let now=1000, timerId=0, newestAudio;
function tick(ms){now+=ms;for(const [id,fn] of [...timers]){timers.delete(id);fn();}}
class Stream {
  constructor(url){stream=this;this.url=url;streams.push(this);}
  close(){this.closed=true;}
  addEventListener(k,v){this[k]=v;}
}
class Audio {
  constructor(){this.created=now;this.frozen=false;newestAudio=this;}
  get currentTime(){return this.frozen?0:(now-this.created)/1000;}
  createBuffer(){return {id:'unlock'};}
  createBufferSource(){return {connect(){},start(){started.push(this);},stop(){stopped.push(this);}};}
  resume(){this.state="running";return Promise.resolve();}
  close(){this.closed=true;return Promise.resolve();}
  decodeAudioData(buf){return Promise.resolve({id:new Uint8Array(buf)[0],duration:1});}
}
vm.runInNewContext(raw,{
  document:{getElementById:get,createElement:()=>get(Symbol()),addEventListener:(k,v)=>doc[k]=v},
  window:{AudioContext:Audio,EventSource:Stream,addEventListener:(k,v)=>win[k]=v},EventSource:Stream,location:{search:'?key=fixture'},
  localStorage:{getItem(){return null;},setItem(){}},fetch:()=>new Promise(()=>{}),AbortSignal,
  setTimeout:fn=>{timers.set(++timerId,fn);return timerId;},clearTimeout:id=>timers.delete(id),Date:{now:()=>now},atob,Uint8Array,
});
const flush = () => new Promise(resolve=>setImmediate(resolve));
const packet = (i, text) => ({lastEventId:String(i),data:JSON.stringify({mp3:Buffer.from([i]).toString('base64'),en:text,es:'original '+i})});
(async()=>{
  await get('play').click();
  assert.equal(get('state').textContent,'Conectando…');
  stream.heartbeat();
  assert.match(get('state').textContent,/En vivo/);
  stream.audio(packet(1,'First complete sentence'));
  stream.audio({lastEventId:'96',data:JSON.stringify({codec:'pcm-wav',audio:'A'.repeat(640064),en:'too large',es:'too large'})});
  stream.audio({lastEventId:'97',data:JSON.stringify({codec:'unknown',audio:'AAAA',en:'unknown',es:'unknown'})});
  stream.audio({lastEventId:'2',data:JSON.stringify({codec:'pcm-wav',audio:'Ag==',en:'Second complete sentence',es:'original 2'})});
  stream.audio(packet(2,'Duplicate'));
  await flush();
  assert.deepEqual(started.map(x=>x.buffer.id),['unlock',1]);
  assert.equal(stopped.length,0);
  assert.equal(get('en').textContent,'First complete sentence');
  started[1].onended();
  await flush();
  assert.deepEqual(started.map(x=>x.buffer.id),['unlock',1,2]);
  assert.equal(get('en').textContent,'Second complete sentence');
  started[2].onended();
  const original=stream;
  for(let i=0;i<6;i++){tick(3000);original.heartbeat();}
  doc.visibilitychange();win.focus();win.pageshow();
  assert.equal(streams.length,1,'Silence with heartbeats is healthy');
  tick(11000);
  assert.equal(streams.length,2);
  assert.ok(original.closed);
  assert.equal(stream.url,'./stream?key=fixture');
  assert.equal(get('state').textContent,'Reconectando…');
  original.heartbeat();original.audio(packet(4,'Obsolete'));
  stream.audio(packet(2,'Replay'));
  assert.equal(get('state').textContent,'Reconectando…');
  doc.visibilitychange();win.focus();win.pageshow();
  assert.equal(streams.length,2,'simultaneous resume events open one replacement only');
  stream.heartbeat();
  stream.audio(packet(3,'New after reconnection'));
  await flush();
  assert.deepEqual(started.map(x=>x.buffer.id),['unlock',1,2,3]);
  stream.audio(packet(4,'Queued before pause'));
  get('play').click();
  started[3].onended();
  tick(11000);doc.visibilitychange();win.focus();win.pageshow();
  await flush();
  assert.deepEqual(started.map(x=>x.buffer.id),['unlock',1,2,3]);
  assert.equal(stopped.length,1);
  assert.equal(streams.length,2);
  assert.equal(get('state').textContent,'En pausa');
  await get('play').click();
  const healthy=stream,frozen=newestAudio;
  healthy.heartbeat();
  frozen.frozen=true;
  tick(1900);healthy.heartbeat();win.focus();
  assert.equal(newestAudio,frozen,'Brief backgrounding is not an audio failure');
  tick(1100);healthy.heartbeat();win.focus();
  assert.notEqual(newestAudio,frozen,'The player replaces a stalled audio clock');
  assert.ok(frozen.closed);
  assert.equal(stream,healthy,'A healthy connection stays open during audio recovery');
  assert.ok(!healthy.closed);
  await flush();
  healthy.audio(packet(5,'Audio after the clock recovered'));
  await flush();
  assert.equal(started.at(-1).buffer.id,5);
  tick(2200);healthy.heartbeat();
  assert.equal(stopped.at(-1).buffer.id,5,'Missing ended event does not trap the queue');
  healthy.audio(packet(6,'Audio after lost ended event'));
  await flush();
  assert.equal(started.at(-1).buffer.id,6);
  const interrupted=newestAudio;
  interrupted.state='interrupted';
  interrupted.resume=()=>new Promise(()=>{});
  win.pageshow();win.focus();
  assert.ok(!get('resumeAudio').hidden,'A stuck Safari resume promise still shows a gesture');
  get('resumeAudio').click();
  await flush();
  assert.ok(interrupted.closed,'The click recreates a stuck interrupted context without reload');
  assert.equal(newestAudio.state,'running');
  assert.ok(get('resumeAudio').hidden);
  assert.equal(stream,healthy);
  healthy.audio(packet(7,'Audio after a Safari gesture'));
  await flush();
  assert.equal(started.at(-1).buffer.id,7);
  console.log('Verified stale stream, pause, deduplication, frozen audio clock, lost ended event and pending Safari resume.');
})().catch(error=>{console.error(error);process.exitCode=1;});
