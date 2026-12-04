const spaceConfig={
  employee:{name:"员工服务空间",label:"EMPLOYEE WORKSPACE",entry:"mywork",pages:["mywork","inbox","receipts","traces","center","org","mine"]},
  hr:{name:"HR 管理后台",label:"HR WORKSPACE",entry:"home",pages:["home","library","staff","ledger","inquiries","services","campaigns","conflicts"]},
  operations:{name:"产品运营后台",label:"PRODUCT OPERATIONS",entry:"analytics",pages:["analytics","gaps","developer","releases"]}
};
function activeSpace(){
  const space=spaceConfig[location.pathname.slice(1)]||spaceConfig.employee;
  if(space===spaceConfig.operations && directoryUser.role==="系统管理员")return {...space,pages:[...space.pages,"model","feishu","audit"]};
  return space;
}
function workspaceShell(page){
  const space=activeSpace();

  el("workspace").dataset.page=page;
  el("spaceName").textContent=space.name;
  el("sectionName").textContent=space.label;
  el("crumbPage").textContent=el("pageTitle").textContent;
  el("refreshPage").onclick=()=>showPage(page);
  document.querySelectorAll("#menu > button[data-page]").forEach(b=>{
    b.hidden=!space.pages.includes(b.dataset.page);
  });
  document.querySelectorAll("#menu > .navGroup").forEach(g=>g.hidden=true);
  el("workspace").querySelector(".content").scrollTop=0;
}
async function workspaceHome(listing,version){
  const [tickets,library,campaigns]=await Promise.all([
    api("service/tickets?manage=true"),api("policies?manage=true"),api("service/campaigns")
  ]);
  if(version!==pageVersion)return;
  const waiting=tickets.filter(t=>t.state==="待处理").sort((a,b)=>a.id-b.id);
  const active=tickets.filter(t=>t.state==="处理中");
  const drafts=library.items.filter(p=>p.status==="待发布");
  const unsigned=campaigns.reduce((sum,c)=>sum+c.total-c.signed,0);
  const metrics=node("div",undefined,"hrMetrics");
  for(const [title,count,page] of [["待处理工单",waiting.length,"services"],["处理中工单",active.length,"services"],["待发布制度",drafts.length,"library"],["待签收人次",unsigned,"campaigns"]]){
    const button=action("",()=>showPage(page));
    button.append(node("span",title),node("strong",String(count)));metrics.append(button);
  }
  const panels=node("div",undefined,"hrQueues");
  function queue(title,page,rows,empty){
    const panel=node("section"),head=node("div",undefined,"hrQueueHead");
    head.append(node("h2",title),action("查看全部",()=>showPage(page)));panel.append(head);
    if(!rows.length)panel.append(node("p",empty,"serviceEmpty"));
    for(const [label,detail,run] of rows){
      const button=svcAction("",run);button.className="hrQueueItem";
      button.append(node("strong",label),node("small",detail));panel.append(button);
    }
    panels.append(panel);
  }
  queue("待受理工单","services",waiting.slice(0,5).map(t=>[
    t.summary,"#"+t.id+" · "+t.employee+" · "+leaveTime(t.stamp),
    ()=>openTicket(t.id,true,()=>showPage("home"))
  ]),"当前没有待受理工单");
  queue("待发布制度","library",drafts.slice(0,5).map(p=>[
    p.title,p.scope+" · 版本 "+p.version+" · "+p.effective+" 生效",
    ()=>showPage("conflicts","",p.id)
  ]),"当前没有待发布制度");
  listing.append(metrics,panels);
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
async function auditPage(listing,version){
  const rows=await api("audit");
  if(version!==pageVersion)return;
  const kinds=[...new Set(rows.map(row=>row.action))];
  const type=dropdown([["全部操作",""],...kinds]),start=node("input"),end=node("input");
  start.type=end.type="date";
  const filters=node("div",undefined,"tools"),results=node("div");
  filters.append(labeled("操作类型",type),labeled("开始日期",start),labeled("结束日期",end));
  listing.append(node("p","这是事实线索，不等于完整的合规认证。"),filters,results);
  function paint(){
    const selected=rows.filter(row=>{
      const stamp=new Date(row.stamp);
      return (!type.value||row.action===type.value) && (!start.value||stamp>=new Date(start.value+"T00:00:00")) &&
        (!end.value||stamp<=new Date(end.value+"T23:59:59.999"));
    });
    results.replaceChildren(serviceTable(["操作","操作者","目标标识","时间"],selected.map(r=>[r.action,r.actor,r.target,new Date(r.stamp).toLocaleString()]),"当前条件下没有操作记录"));
  }
  type.onchange=start.onchange=end.onchange=paint;paint();
}
