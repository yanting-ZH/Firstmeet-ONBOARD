const spaceConfig={
  employee:{name:"员工服务空间",label:"EMPLOYEE WORKSPACE",entry:"chat",pages:["chat","mywork","inbox","receipts","traces","center","org","mine"]},
  hr:{name:"HR 管理后台",label:"HR WORKSPACE",entry:"home",pages:["home","library","staff","ledger","inquiries","services","campaigns","conflicts"]},
  operations:{name:"产品运营后台",label:"PRODUCT OPERATIONS",entry:"analytics",pages:["analytics","gaps","developer","releases"]}
};
function activeSpace(){
  const space=spaceConfig[location.pathname.slice(1)]||spaceConfig.employee;
  if(space===spaceConfig.operations && directoryUser.role==="系统管理员")return {...space,pages:[...space.pages,"model","audit"]};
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
function workspaceHome(listing){
  const cards=node("div",undefined,"portalCards");
  for(const page of activeSpace().pages.filter(p=>p!=="home")){
    const title=document.querySelector('#menu [data-page="'+page+'"]').textContent;
    const button=action(title,()=>showPage(page));button.className="portalCard";cards.append(button);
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
