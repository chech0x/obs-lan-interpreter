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
class Stream {
  constructor(){stream=this;}
  close(){}
  addEventListener(k,v){this[k]=v;}
}
class Audio {
  createBuffer(){return {id:'unlock'};}
  createBufferSource(){return {connect(){},start(){started.push(this);},stop(){stopped.push(this);}};}
  resume(){return Promise.resolve();}
  close(){return Promise.resolve();}
  decodeAudioData(buf){return Promise.resolve({id:new Uint8Array(buf)[0]});}
}
vm.runInNewContext(raw,{
  document:{getElementById:get,createElement:()=>get(Symbol())},
  window:{AudioContext:Audio,EventSource:Stream},EventSource:Stream,location:{search:''},
  localStorage:{getItem(){return null;},setItem(){}},fetch:()=>new Promise(()=>{}),AbortSignal,
  setTimeout(){},atob,Uint8Array,
});
const flush = () => new Promise(resolve=>setImmediate(resolve));
const packet = (i, text) => ({lastEventId:String(i),data:JSON.stringify({mp3:Buffer.from([i]).toString('base64'),en:text,es:'original '+i})});
(async()=>{
  await get('play').click();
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
  stream.audio(packet(3,'Queued before pause'));
  get('stop').click();
  started[2].onended();
  await flush();
  assert.deepEqual(started.map(x=>x.buffer.id),['unlock',1,2]);
  assert.equal(stopped.length,1);
  console.log('Audio packets remain FIFO without interrupting the current sentence; pause clears stale packets.');
})().catch(error=>{console.error(error);process.exitCode=1;});
