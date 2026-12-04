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
  const mark=node("i",undefined,"deskMark");mark.append(deskIcon("leaf"));
  bar.append(mark,node("b","初见"),node("span","ONBOARD","deskWordmark"),node("span","员工服务中心","deskLabel"),action("产品学习",()=>guide.showModal()),conciergeLink("工作台","/employee"),identity,action("退出",()=>el("exit").click()));
  const grid=node("div",undefined,"conciergeGrid"),profile=node("section",undefined,"conciergeProfile");
  const portrait=node("div",undefined,"robotPortrait"),robot=robotIcon(),status=node("span","等待提问");
  status.setAttribute("role","status");
  const eyebrow=node("span","YOUR WORK COMPANION","profileLabel");eyebrow.prepend(deskIcon("phones"));
  const stage=node("div",undefined,"robotStage");stage.append(robot);
  status.textContent="小初在这里，随时为你解答";portrait.append(stage,status);
  const intro=node("div",undefined,"profileIntro");
  const assurances=node("div",undefined,"profileAssurances");
  for(const [icon,label] of [["book","制度有据可查"],["shield","个人数据按权限查询"]]){
    const item=node("span",label);item.prepend(deskIcon(icon));assurances.append(item);
  }
  intro.append(node("small","很高兴见到你","profileHello"),node("h2","我是小初，\n你的工作好帮手。"),node("p","从入职第一天，到工作中的每一天，\n有不清楚的事，都可以问我。"),assurances);
  const topics=node("div",undefined,"topicList"),leave=action("查年假余额",()=>ask(deskTopics[0][3])),work=conciergeLink("入职清单与工单","/employee?page=mywork");
  leave.prepend(deskIcon("calendar"));work.prepend(deskIcon("task"));
  topics.append(node("small","常用服务"),leave,work);profile.append(eyebrow,portrait,intro,topics);
  const heading=node("div",undefined,"conciergeHeading"),title=node("div"),tools=node("div",undefined,"conciergeTools"),history=node("select");
  title.append(node("h1","和小初聊聊"),node("p","公司制度 · 入职指引 · 员工服务"));
  history.setAttribute("aria-label","历史咨询");
  history.onchange=()=>{if(history.value){currentChat=history.value;showPage("chat");}};
  tools.append(history,action("新咨询",()=>{currentChat=null;showPage("chat");}));
  heading.append(deskIcon("chat"),title,tools);pane.prepend(heading);
  grid.append(profile,pane);listing.append(bar,grid,guide);
  return {
    setHistory(threads){
      history.replaceChildren(new Option("历史咨询",""),...threads.map(t=>new Option(t.title,t.id)));
      history.value=currentChat||"";
    },
    setThinking(on){
      robot.src="/assets/xiaochu.svg"+(on?"#thinking":"");
      status.textContent=on?"正在思考…":"小初在这里，随时为你解答";
      grid.querySelectorAll(".topicList button,.deskTopics button").forEach(button=>button.disabled=on);
    }
  };
}
const deskPaths={
  leaf:"M20 3C10 3 3 7 4 14c1 7 12 8 15 0 1-3 1-7 1-11ZM3 21c2-6 6-9 12-12",
  calendar:"M4 6h16v15H4zM4 10h16M8 3v5m8-5v5M8 14h2m4 0h2",
  book:"M12 6c-3-2-6-2-9-1v14c4-1 6-1 9 1 3-2 5-2 9-1V5c-3-1-6-1-9 1Zm0 0v14",
  people:"M14 11a4 4 0 1 0-8 0 4 4 0 0 0 8 0ZM2 21c0-7 15-7 15 0m0-14c4 0 5 6 1 7m1 2c2 1 3 3 3 5",
  task:"M8 5H5v16h14V5h-3M9 3h6v4H9zM8 11h2m3 0h3m-8 5h2m3 0h3",
  chat:"M4 4h16v13H9l-5 4V4Z",
  shield:"M12 2l8 4v6c0 5-4 8-8 10-4-2-8-5-8-10V6l8-4Zm-4 10 3 3 5-6",
  phones:"M3 14v-2a9 9 0 0 1 18 0v2M3 13h4v7H3zm14 0h4v7h-4z",
  arrow:"M6 18 18 6M8 6h10v10"
};
function deskIcon(name){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
  const path=document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",deskPaths[name]);svg.append(path);svg.classList.add("deskIcon");return svg;
}
const deskTopics=[
  ["calendar","我的年假","看看还有多少天假期","我今年还剩多少年假？"],
  ["book","报销怎么办","材料、流程，一次了解","公司的报销需要哪些材料，流程是什么？"],
  ["people","新人入职指南","准备好你的第一天","新员工入职首日要办理哪些手续？"],
  ["task","请假与考勤","了解适用的公司制度","请假与考勤有哪些规定？"]
];
function conciergeWelcome(ask){
  const greeting=node("section",undefined,"conciergeGreeting"),cards=node("div",undefined,"deskTopics");
  for(const [icon,label,description,question] of deskTopics){
    const button=action("",()=>ask(question));
    button.append(deskIcon(icon),node("strong",label),node("small",description),deskIcon("arrow"));cards.append(button);
  }
  const hint=node("small","回答会附上制度依据。需要人工协助时，可在回答下方转工单。","deskHint");hint.prepend(deskIcon("shield"));
  greeting.append(node("span","小初 · 员工服务助手","deskChip"),node("h2",directoryUser.name+"，你好 👋"),node("p","今天有什么可以帮你？\n可以直接问我，也可以从下面的话题开始。"),cards,hint);
  return greeting;
}
