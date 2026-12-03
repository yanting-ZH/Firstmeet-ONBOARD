let currentChat=null,chatTimer;
const statuses=["依据充分","部分有依据","依据不足","存在冲突"];

function fold(label) {
  const details=node("details");
  details.append(node("summary",label));
  return details;
}

function drawAnswer(turn, interactive=true) {
  const box=node("article",undefined,"reply");
  if (interactive && isConcierge) box.append(conciergeSignature());
  if (!turn.result) {
    box.append(node("p",turn.error||"正在查询并核对依据，请稍候…"));
    if(interactive && turn.error)answerActions(box,turn);
    return box;
  }
  const r=turn.result,refs=r.claims||[];
  box.append(node("span",r.status,"answerState state"+statuses.indexOf(r.status)));
  if(r.note)box.append(node("p",r.note));
  if(r.leave){
    const l=r.leave,card=node("section",undefined,"leaveCard");
    card.append(node("small",l.year+" 年度 · 我的年假"),node("strong",l.units===null?"尚未录入":daysText(l.units)+" 天"));
    if(l.history.length){
      card.append(node("p","截至 "+leaveTime(l.history[0].stamp)));
      if(l.history.some(h=>h.reason.includes("示例")))card.append(node("small","示例数据，非真实年假"));
      const history=fold("最近余额变动");
      l.history.slice(0,5).forEach(h=>history.append(node("p",leaveTime(h.stamp)+" · "+h.reason+" · "+daysText(h.units)+" 天")));
      card.append(history);
    }else card.append(node("p","请联系 HR 录入你的年假数据；没有记录不代表余额为零。"));
    box.append(card);
  }
  if(refs.length){
    const evidence=fold("回答依据 · "+refs.length+" 处引用");
    refs.forEach((r,i)=>{
      const line=node("p",r.quote),source=fold((i+1)+". "+r.title+" · "+r.version+" · "+r.position);
      const number=action(String(i+1),()=>{evidence.open=source.open=true;source.scrollIntoView({block:"nearest"});});
      number.className="citeNumber";line.append(number);box.append(line);
      const link=node("a","下载原始文档");link.href="/api/policies/"+r.policy+"/download"+(interactive?"":"?manage=true");
      source.append(node("blockquote",r.text),link);evidence.append(source);
    });
    box.append(evidence);
    if(refs.some(r=>r.title.includes("示例")))box.append(node("small","当前引用示例制度，仅用于体验，不代表真实公司政策。"));
  }
  if(r.checks?.length){
    const checks=fold("查看验证过程");
    r.checks.forEach(c=>checks.append(node("p",c.join(" · "))));box.append(checks);
  }
  if(r.model)box.append(node("small",r.model+" · "+r.milliseconds+" 毫秒"));
  if(interactive)answerActions(box,turn);
  return box;
}

async function chatPage(version){
  const listing=el("listing"),pane=node("div",undefined,"conversation");
  const feed=node("section",undefined,"chatFeed"),form=node("form",undefined,"composer");
  const input=node("textarea"),send=node("button","↑","primary");
  input.placeholder="输入你的问题，例如：我还有几天年假？";input.maxLength=2000;
  input.setAttribute("aria-label","你的问题");send.setAttribute("aria-label","发送");
  form.append(input,send,node("small","回答前核对制度与数据"),node("small","制度解释附原文依据；个人信息仅查询本人记录。依据不足时会明确说明。"));
  pane.append(feed,form);
  const concierge=isConcierge ? buildConcierge(listing,pane,ask) : null;
  if(concierge){
    form.querySelectorAll("small").forEach(item=>item.remove());
    form.append(node("small","回答会附上制度依据。需要人工协助时，可在回答下方转工单。"));
  }else listing.append(pane);
  let busy=false;
  function waiting(on){concierge?.setThinking(on);busy=on;send.disabled=on;send.textContent=on?"⟳":"↑";send.classList.toggle("waiting",on);send.setAttribute("aria-busy",String(on));send.setAttribute("aria-label",on?"正在等待回答":"发送");}
  async function recent(){
    const threads=await api("assistant/recent");if(version!==pageVersion)return;
    concierge?.setHistory(threads);
    el("recentChats").replaceChildren(...threads.map(t=>action(t.title,()=>{currentChat=t.id;showPage("chat");})));
  }
  async function read(){
    const rows=await api("assistant/thread/"+currentChat);if(version!==pageVersion)return;
    feed.replaceChildren();
    rows.forEach(t=>feed.append(node("p",t.question,"question"),drawAnswer(t)));
    const pending=rows.some(t=>t.state==="等待中");waiting(pending);
    if(concierge)feed.scrollTop=feed.scrollHeight;
    if(pending)chatTimer=setTimeout(()=>read().catch(fail),1000);
  }
  function fail(err){if(version===pageVersion){waiting(false);el("notice").textContent=err.message;}}
  async function ask(q){
    if(!q.trim()||busy)return;
    waiting(true);
    try{
      const data=await api("assistant/ask",{thread:currentChat,question:q.trim()});
      if(version!==pageVersion)return;
      currentChat=data.thread;input.value="";
      await recent();await read();
    }catch(err){fail(err);}
  }
  form.onsubmit=e=>{e.preventDefault();ask(input.value);};
  input.onkeydown=e=>{
    if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
      e.preventDefault();ask(input.value);
    }
  };
  el("freshChat").onclick=()=>{currentChat=null;showPage("chat");};
  await recent();if(version!==pageVersion)return;
  if(currentChat){await read();return;}
  if(concierge){
    const greeting=node("section",undefined,"conciergeGreeting");
    greeting.append(robotIcon(),node("h2",directoryUser.name+"，你好 👋"),node("p","今天有什么可以帮你？可以直接问我，也可以从下面的话题开始。"));
    feed.append(greeting);
    return;
  }
  feed.append(node("h2","工作中的疑问，从这里开始。"));
  const quick=node("div",undefined,"quickCards");
  for(const [label,q] of [["了解公司制度","公司的报销需要哪些材料，流程是什么？"],["查查我的年假","我今年还剩多少年假？"],["找到办事方法","新员工入职首日要办理哪些手续？"]])quick.append(action(label,()=>ask(q)));
  feed.append(quick,node("small","试着问问"));
  for(const q of ["年假可以结转到明年吗？","试用期有哪些规定？"])feed.append(action(q,()=>ask(q)));
}

async function searchPage(version){
  const employees=await api("employees");if(version!==pageVersion)return;
  const form=node("form",undefined,"modelForm"),select=node("select"),input=node("input"),results=node("section");
  select.append(...employees.people.filter(p=>p.enabled).map(p=>new Option(p.name+" · "+p.department,p.id)));
  input.required=true;input.maxLength=2000;input.placeholder="输入要查找的问题";
  const who=node("label","按员工权限查找");who.append(select);
  const submit=node("button","查找原文","primary");
  form.append(who,input,submit);
  el("actions").append(action("同步已发布制度到 WeKnora",async()=>{
    try{const r=await api("assistant/sync",{});el("notice").textContent="已同步 "+r.count+" 份新制度";}
    catch(err){el("notice").textContent=err.message;}
  }));
  const grid=node("div",undefined,"debugGrid"),resultCard=node("section",undefined,"debugCard");
  form.prepend(node("h3","检索条件"));resultCard.append(node("h3","原文命中"),results);
  results.append(node("p","选择员工并输入问题后，可查看该员工有权检索的原文。"));
  grid.append(form,resultCard);
  el("listing").append(workspaceBanner("DEVELOPER WORKBENCH","制度原文检索测试","按员工身份核对检索范围与引用来源"),grid);
  form.onsubmit=async e=>{
    e.preventDefault();submit.disabled=true;
    try{
      const hits=await api("assistant/search?employee="+select.value,{question:input.value});
      results.replaceChildren(...hits.map(h=>{const d=fold(h.title+" · "+h.version+" · "+h.position);d.append(node("p",h.text));return d;}));
      if(!hits.length)results.append(node("p","没找到适用的原文。"));
    }catch(err){el("notice").textContent=err.message;}finally{submit.disabled=false;}
  };
}
