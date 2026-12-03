const isConcierge=location.pathname.replace(/\/$/,"")==="/assistant";
if(isConcierge){
  document.documentElement.classList.add("concierge");
  document.title="小初 · 员工服务助手";
}
function robotIcon(){
  const robot=node("img",undefined,"robotIcon");
  robot.alt="";robot.src="/assets/xiaochu.svg";
  return robot;
}
function conciergeSignature(){
  const signature=node("div",undefined,"botSignature");
  signature.append(robotIcon(),node("strong","小初"),node("small","基于公司已发布制度与个人记录"));
  return signature;
}
function conciergeLink(text,href){
  const link=node("a",text);link.href=href;return link;
}
function buildConcierge(listing,pane,ask){
  const bar=node("nav",undefined,"conciergeBar");
  const identity=node("span",directoryUser.name,"conciergeIdentity");
  identity.prepend(node("i",Array.from(directoryUser.name)[0]));
  const guide=node("dialog");
  const close=action("返回咨询",()=>guide.close());
  guide.append(node("h2","产品学习"),node("p","查询制度后，展开「回答依据」可查看原文和版本。"),node("p","查询年假时可查看本人的余额与变动记录。需要 HR 跟进时，可在回答下方转人工，并在「我的工单与入职」查看进展。"),close);
  bar.append(node("b","初见"),node("span","员工服务中心","deskLabel"),action("产品学习",()=>guide.showModal()),conciergeLink("工作台","/"),identity,action("退出",()=>el("exit").click()));
  const grid=node("div",undefined,"conciergeGrid"),profile=node("section",undefined,"conciergeProfile");
  const portrait=node("div",undefined,"robotPortrait"),robot=robotIcon(),status=node("span","等待提问");
  status.setAttribute("role","status");
  portrait.append(robot,node("h2","小初"),status);
  const topics=node("div",undefined,"topicList");
  topics.append(node("h3","快捷服务"));
  for(const [label,q] of [["我的年假","我今年还剩多少年假？"],["报销怎么办","公司的报销需要哪些材料，流程是什么？"],["新人入职指南","新员工入职首日要办理哪些手续？"],["请假与考勤","请假与考勤有哪些规定？"]]){
    topics.append(action(label,()=>ask(q)));
  }
  topics.append(conciergeLink("查看工单","/?page=mywork"));profile.append(portrait,topics);
  const heading=node("div",undefined,"conciergeHeading"),title=node("div"),tools=node("div",undefined,"conciergeTools"),history=node("select");
  title.append(node("h1","和小初聊聊"),node("p","公司制度 · 入职指引 · 员工服务"));
  history.setAttribute("aria-label","历史咨询");
  history.onchange=()=>{if(history.value){currentChat=history.value;showPage("chat");}};
  tools.append(history,action("新咨询",()=>{currentChat=null;showPage("chat");}));
  heading.append(title,tools);pane.prepend(heading);
  grid.append(profile,pane);listing.append(bar,grid,guide);
  return {
    setHistory(threads){
      history.replaceChildren(new Option("历史咨询",""),...threads.map(t=>new Option(t.title,t.id)));
      history.value=currentChat||"";
    },
    setThinking(on){
      robot.src="/assets/xiaochu.svg"+(on?"#thinking":"");
      status.textContent=on?"正在思考…":"等待提问";
      topics.querySelectorAll("button").forEach(button=>button.disabled=on);
    }
  };
}
