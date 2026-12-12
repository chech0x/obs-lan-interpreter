/* Chromium compositor smoke; never uses the user's profile, OBS, or the LAN. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const http = require("node:http");
const { spawn } = require("node:child_process");

const page = fs.readFileSync(path.join(__dirname, "captions.html"));
const roles = ["original", "translated"];
const wait = ms => new Promise(r => setTimeout(r, ms));
async function until(test, label, ms = 8000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const result = await test();
    if (result) return result;
    await wait(30);
  }
  throw new Error("Timed out: " + label);
}

let server, port, child, closing;
const feeds = new Map();
async function start() {
  server = http.createServer((req, res) => {
    const match = req.url.match(/^\/captions\/(original|translated)(\/stream)?$/);
    if (!match) { res.writeHead(404).end(); return; }
    if (!match[2]) {
      res.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"
      }).end(page);
      return;
    }
    res.writeHead(200, {"Content-Type": "text/event-stream", "Cache-Control": "no-store"});
    res.write("retry: 300\n: connected\n\n");
    feeds.set(match[1], res);
    res.once("close", () => { if (feeds.get(match[1]) === res) feeds.delete(match[1]); });
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port || 0, "127.0.0.1", resolve);
  });
  port = server.address().port;
}
async function stop() {
  if (!server) return;
  for (const feed of feeds.values()) feed.end();
  feeds.clear();
  const closed = new Promise(r => server.close(r));
  server.closeAllConnections();
  await closed;
  server = undefined;
}
function say(role, text) {
  assert.ok(feeds.has(role), "role subscribed: " + role);
  feeds.get(role).write("event: caption\ndata: " + JSON.stringify({text}) + "\n\n");
}

function cdp(url) {
  let i = 0;
  const pending = new Map(), ws = new WebSocket(url);
  const ready = new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, {once: true});
    ws.addEventListener("error", reject, {once: true});
  });
  ws.addEventListener("message", event => {
    const m = JSON.parse(event.data), callback = pending.get(m.id);
    if (!callback) return;
    pending.delete(m.id);
    clearTimeout(callback.timeout);
    m.error ? callback.reject(new Error(m.error.message)) : callback.resolve(m.result);
  });
  ws.addEventListener("close", () => {
    for (const p of pending.values()) { clearTimeout(p.timeout); p.reject(new Error("CDP connection closed")); }
    pending.clear();
  });
  return {
    async send(method, params = {}) {
      await ready;
      return new Promise((resolve, reject) => {
        const id = ++i;
        const timeout = setTimeout(() => { pending.delete(id); reject(new Error("CDP timeout: " + method)); }, 8000);
        pending.set(id, {resolve, reject, timeout});
        ws.send(JSON.stringify({id, method, params}));
      });
    },
    close() { ws.close(); }
  };
}

async function evaluate(tab, expression) {
  const r = await tab.send("Runtime.evaluate", {expression, returnByValue:true, awaitPromise:true});
  assert.ok(!r.exceptionDetails, r.exceptionDetails?.exception?.description || "browser evaluation failed");
  return r.result.value;
}
const displayed = tab => evaluate(tab, "document.querySelector('#caption')?.textContent ?? null");
async function pixels(tab) {
  const {data} = await tab.send("Page.captureScreenshot", {format:"png", fromSurface:true});
  return evaluate(tab, `(async()=>{
    const blob=new Blob([Uint8Array.from(atob("${data}"),c=>c.charCodeAt(0))],{type:"image/png"});
    const bitmap=await createImageBitmap(blob);
    const canvas=new OffscreenCanvas(bitmap.width, bitmap.height);
    const ctx=canvas.getContext("2d");ctx.drawImage(bitmap,0,0);
    const p=ctx.getImageData(0,0,bitmap.width,bitmap.height).data;
    let all=0, whiteLower=0, top=0;
    for(let i=0;i<p.length;i+=4) if(p[i+3]) {
      const y=Math.floor(i/4/bitmap.width);
      ++all;
      if(y<bitmap.height/2) ++top;
      if(y>=bitmap.height/2 && p[i]>210 && p[i+1]>210 && p[i+2]>210 && p[i+3]>220) ++whiteLower;
    }
    return {all,whiteLower,top};
  })()`);
}

async function main() {
  const browser = process.argv[2] || process.env.CHROMIUM_BIN;
  assert.ok(browser && fs.existsSync(browser), "Pass the path to a real Chrome/Chromium executable");
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "obs-caption-headless-"));
  const tabs = [];
  let controller;
  try {
    await start();
    child=spawn(browser, ["--headless=new", "--no-first-run", "--no-default-browser-check",
      "--disable-background-networking", "--remote-debugging-address=127.0.0.1","--remote-debugging-port=0",
      "--user-data-dir="+profile, "about:blank"], {windowsHide:true,stdio:"ignore"});
    closing = new Promise(resolve => child.once("exit",resolve));
    child.once("error",err=>{ child.launchError=err; });
    const marker=path.join(profile,"DevToolsActivePort");
    const [debugPort, webSocketPath] = await until(() => {
      if(child.launchError) throw child.launchError;
      if(child.exitCode!==null) throw new Error("Headless Chromium exited before startup");
      try {
        const lines=fs.readFileSync(marker,"utf8").trim().split(/\r?\n/);
        return lines.length===2 ? lines : null;
      }catch{return null}
    }, "ephemeral Chrome DevTools");
    controller=cdp("ws://127.0.0.1:"+debugPort+webSocketPath);
    for (const role of roles){
      const {targetId}=await controller.send("Target.createTarget",{url:"about:blank",newWindow:false});
      const tab=cdp("ws://127.0.0.1:"+debugPort+"/devtools/page/"+targetId);
      tabs.push(tab);
      await tab.send("Emulation.setDeviceMetricsOverride",{width:640,height:360,deviceScaleFactor:1,mobile:false});
      await tab.send("Emulation.setDefaultBackgroundColorOverride",{color:{r:0,g:0,b:0,a:0}});
      await tab.send("Page.navigate",{url:"http://127.0.0.1:"+port+"/captions/"+role});
    }
    await until(()=>feeds.size===2,"separate SSE connections");
    for(const tab of tabs) {
      assert.equal(await displayed(tab),"");
      assert.equal((await pixels(tab)).all,0,"blank canvas with true alpha");
    }
    const [spanish, english]=tabs;
    say("original","Texto original en español");
    say("translated","Translated text in English");
    await until(async()=>await displayed(spanish)==="Texto original en español" &&
      await displayed(english)==="Translated text in English","distinct language captions");
    for(const tab of tabs){
      await tab.send("Page.bringToFront");
      let scan;
      await until(async()=>{ scan=await pixels(tab); return scan.whiteLower>100; },"caption composited");
      assert.equal(scan.top,0,"transparent overlay above caption");
      assert.ok(scan.whiteLower>100 && scan.all < 640*360/4,"only white bottom text paints");
    }
    say("original","<img src=x onerror=alert(1)>");
    await until(async()=>await displayed(spanish)==="<img src=x onerror=alert(1)>","markup displayed literally");
    assert.equal(await evaluate(spanish,"document.querySelector('#caption').childElementCount"),0);
    await stop();
    await until(async()=>await displayed(spanish)==="" && await displayed(english)==="","both blank after service stop");
    for(const tab of tabs) {
      await tab.send("Page.bringToFront");
      await until(async()=>(await pixels(tab)).all===0,"transparent again after stop");
    }
    await start(); // Same origin and port, no page reload or new URLs.
    await until(()=>feeds.size===2,"automatic reconnect to same port");
    assert.equal(await displayed(spanish),""); assert.equal(await displayed(english),"");
    say("original","Nueva frase"); say("translated","New phrase");
    await until(async()=>await displayed(spanish)==="Nueva frase" && await displayed(english)==="New phrase","fresh captions after reconnect");
    await until(async()=>await displayed(spanish)==="" && await displayed(english)==="","stale text expiry",7500);
    console.log("Headless Chromium: separate Spanish/English, true transparent pixels, safe text, stop, same-port reconnect, stale expiry.");
  }finally{
    for(const tab of tabs)tab.close();
    if(controller){
      try{await controller.send("Browser.close");}catch{}
      controller.close();
    }
    if(child){
      await Promise.race([closing,wait(2000)]);
      if(child.exitCode===null && !child.launchError)child.kill();
      await Promise.race([closing,wait(1000)]);
    }
    await stop();
    try{fs.rmSync(profile,{recursive:true,force:true,maxRetries:3,retryDelay:100});}catch{}
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
