const {spawn}=require("node:child_process"),fs=require("node:fs"),os=require("node:os"),path=require("node:path"),assert=require("node:assert/strict");
const base=process.argv[2],sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),"onboard-guide-"));
 const edge=spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",["--headless=new","--disable-gpu","--no-first-run","--remote-debugging-port=0","--user-data-dir="+dir,"about:blank"],{windowsHide:true,stdio:"ignore"});
 let ws;
 try{
 const marker=path.join(dir,"DevToolsActivePort");for(let i=0;i<80&&!fs.existsSync(marker);i++)await sleep(100);
 const port=fs.readFileSync(marker,"utf8").split(/\r?\n/)[0];
 const tabs=await (await fetch("http://127.0.0.1:"+port+"/json/list")).json();ws=new WebSocket(tabs.find(t=>t.type==="page").webSocketDebuggerUrl);
 await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});let id=0;const pending=new Map();
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id);}};
 function send(method,params){return new Promise(r=>{const key=++id;pending.set(key,r);ws.send(JSON.stringify({id:key,method,params}));});}
 async function ev(expression){const r=await send("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true});if(r.result.exceptionDetails)throw Error(r.result.exceptionDetails.exception?.description||expression);return r.result.result.value;}
 async function until(test){for(let i=0;i<120;i++){if(await ev(test))return;await sleep(100);}throw Error("未通过："+test);}
 await send("Page.navigate",{url:base+"/"});await until("location.origin==="+JSON.stringify(base));
 assert.equal(await ev('fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({account:"employee",password:"temporary-stage15",management:false})}).then(r=>r.status)'),200);
 await send("Page.navigate",{url:base+"/guide"});
 await until("document.querySelector('#frame')?.contentDocument?.querySelector('.composer button')!=null");
 const doc="document.querySelector('#frame').contentDocument";
 assert.equal(await ev("document.querySelectorAll('#terms button').length"),15);
 await ev("document.querySelector('#terms button').click()");assert.equal(await ev("document.querySelectorAll('#definition h3').length"),5);
 await ev(doc+".querySelector('textarea').value='我还有几天年假？';"+doc+".querySelector('.composer button').click()");
 assert.equal(await ev('fetch("/api/assistant/recent").then(r=>r.json()).then(r=>r.length)'),0);
 await ev("document.querySelector('#operate').click();"+doc+".querySelector('.composer button').click()");
 await until("document.querySelector('#chainTitle').textContent.includes('真实执行记录')");
 assert.equal(await ev("document.querySelectorAll('#chain details').length"),6);
 await ev("document.querySelector('#chain button').click();document.querySelector('#chain button:nth-child(2)').click()");
 await ev("document.querySelector('#route').value='HR';document.querySelector('#route').dispatchEvent(new Event('change'))");
 await until(doc+".body?.innerText.includes('无权进入')");assert.equal(await ev("document.querySelector('#step').length"),7);
 await ev("document.querySelector('#route').value='运营';document.querySelector('#route').dispatchEvent(new Event('change'))");await until(doc+".body?.innerText.includes('无权进入产品运营后台')");
 await ev("document.querySelector('#free').click()");assert(await ev("document.querySelector('#next').disabled"));
 await ev('fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({account:"admin",password:"temporary-stage15",management:true})})');
 await ev("document.querySelector('#free').click();document.querySelector('#route').value='HR';document.querySelector('#route').dispatchEvent(new Event('change'))");
 await until(doc+".querySelector('#workspace[data-page=library]')!=null");
 await ev("document.querySelector('#route').value='运营';document.querySelector('#route').dispatchEvent(new Event('change'))");
 await until(doc+".querySelector('.devPanel')!=null");
 await ev("document.querySelector('#step').value='2';document.querySelector('#step').dispatchEvent(new Event('change'))");
 await until(doc+".querySelector('.serviceTabs [aria-pressed=true]')?.textContent==='评测集'");
 console.log("PASS four regions and glossary, explain vs operate, actual answer trace, replay, role denial and free exploration");
 }finally{if(ws)ws.close();edge.kill();}
})().catch(e=>{console.error(e);process.exitCode=1});
