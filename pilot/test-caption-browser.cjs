const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const page=fs.readFileSync(require('node:path').join(__dirname,'captions.html'),'utf8');
assert.match(page,/background:transparent/);
assert(!/<audio|<iframe|https?:\/\//i.test(page));
const source=page.match(/<script>([\s\S]*?)<\/script>/)[1];
function browser(role, search){
  const state={textContent:'',set innerHTML(_){throw new Error('must not set HTML');}};
  let clip,timer,hidden;
  class Feed {
    constructor(url){this.url=url;this.handlers={};clip=this;}
    addEventListener(event,fn){this.handlers[event]=fn;}
    fire(event,data){this.handlers[event]?.({data});}
    close(){this.closed=true;}
  }
  vm.runInNewContext(source,{
    document:{getElementById:()=>state}, location:{pathname:'/captions/'+role,search},
    setTimeout:fn=>(timer=fn),clearTimeout:()=>{timer=null;},EventSource:Feed,
    addEventListener:(event,fn)=>{if(event==='pagehide')hidden=fn;},
  });
  assert.equal(clip.url,'/captions/'+role+'/stream'+search);
  const markup='<img src=x onerror=alert(1)>';
  clip.fire('caption',JSON.stringify({text:markup}));assert.equal(state.textContent,markup);
  clip.fire('error');assert.equal(state.textContent,'');
  clip.fire('open');assert.equal(state.textContent,'');
  clip.fire('caption',JSON.stringify({text:'new text'}));assert.equal(state.textContent,'new text');
  timer();assert.equal(state.textContent,'');
  clip.fire('caption',JSON.stringify({text:'clear remotely'}));
  clip.fire('clear');assert.equal(state.textContent,'');
  hidden();assert.equal(clip.closed,true);
}
browser('original','?key=synthetic');
browser('translated','');
console.log('Transparent text-only Browser Sources: path/auth preserved, safe text, reconnect and expiry passed.');
