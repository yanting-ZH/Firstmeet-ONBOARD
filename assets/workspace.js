const spaces=[
  {name:"员工服务空间",label:"EMPLOYEE WORKSPACE",pages:["chat","mywork","inbox","receipts","traces","center","org","mine"],entry:"mywork",description:"查询制度与年假，查看工单和入职任务。"},
  {name:"HR 管理工作台",label:"HR WORKSPACE",pages:["services","inquiries","campaigns","conflicts","allTraces","library","staff","ledger"],entry:"services",description:"处理员工工单、跟进反馈，维护人员与制度。"},
  {name:"产品运营后台",label:"PRODUCT OPERATIONS",pages:["gaps","analytics","developer","releases"],entry:"gaps",description:"诊断知识缺口，跟进改进事项与评测题。"},
  {name:"系统管理工作台",label:"SYSTEM WORKSPACE",pages:["model","search"],entry:"search",description:"测试制度检索，管理模型连接。"}
];
function availableSpaces(){
  return spaces.map(s=>directoryUser.role==="HR 管理员" ? {...s,pages:s.pages.filter(p=>!["developer","releases","analytics"].includes(p))} : s).filter((_,i)=>i===0 || directoryUser.role==="系统管理员" || (i===1 && directoryUser.role==="HR 管理员") || (i===2 && ["HR 管理员","产品运营"].includes(directoryUser.role)));
}
function workspaceShell(page){
  const space=availableSpaces().find(s=>s.pages.includes(page));
  const home=page==="home";
  el("workspace").dataset.page=page;
  el("spaceName").textContent=space?.name||"工作空间门户";
  el("sectionName").textContent=space?.label||"WORKSPACE";
  el("crumbPage").textContent=el("pageTitle").textContent;
  el("refreshPage").onclick=()=>showPage(page);
  document.querySelectorAll("#menu > button[data-page]").forEach(b=>{
    b.hidden=b.dataset.page!=="home" && (!space || !space.pages.includes(b.dataset.page));
    if(b.dataset.page==="home")b.textContent=home?"工作空间门户":"← 返回工作空间";
  });
  document.querySelectorAll("#menu > .navGroup").forEach(g=>g.hidden=true);
  el("workspace").querySelector(".content").scrollTop=0;
}
function workspaceHome(listing){
  const cards=node("div",undefined,"portalCards");
  for(const space of availableSpaces()){
    const button=action("",()=>showPage(space.entry));button.className="portalCard";
    button.append(node("small",space.label),node("h2",space.name),node("p",space.description),node("span","进入工作空间　→"));
    cards.append(button);
  }
  listing.append(cards);
}
function workspaceBanner(kicker,title,sub){
  const banner=node("section",undefined,"workspaceBanner");
  banner.append(node("small",kicker),node("h2",title),node("p",sub));return banner;
}
function drawMetrics(container,values){
  container.replaceChildren(...values.map(([label,value])=>{
    const card=node("div");card.append(node("small",label),node("strong",String(value)));return card;
  }));
}
