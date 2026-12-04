let directoryUser, staffData, editing, pendingImport;
function node(tag, text, cls) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}
function action(label, run) {
  const button = node("button",label);
  button.onclick = run;
  return button;
}
function initDirectory(user) {
  directoryUser = user;
  currentChat=null;
  el("searchNav").hidden=user.role!=="系统管理员";
  el("modelNav").hidden=user.role!=="系统管理员";
  el("manageNav").hidden = !["HR 管理员","系统管理员"].includes(user.role);
  el("manageGroup").hidden=el("inquiryNav").hidden=el("serviceNav").hidden=el("manageNav").hidden;
  el("leaveNav").hidden=el("manageNav").hidden;
  el("policyNav").hidden=el("manageNav").hidden;
  const target=new URLSearchParams(location.search).get("page");
  showPage(isConcierge ? "chat" : activeSpace().pages.includes(target) ? target : activeSpace().entry);
}
function personLabel(person) {
  const box = node("span", undefined, "person");
  box.append(node("i",Array.from(person.name)[0]), node("span",person.name));
  if (person.sample) box.append(node("small","示例"));
  return box;
}
let pageVersion = 0;
async function showPage(page, notice="", policyId=null) {
  const nested={allTraces:"inquiries",search:"model"};
  if(!(isConcierge && page==="chat") && !activeSpace().pages.includes(nested[page]||page))return;
  clearTimeout(policyTimer);
  clearTimeout(chatTimer);
  const version = ++pageVersion;
  el("directory").hidden = false;
  el("welcome").hidden = page !== "home";
  el("pageTitle").textContent = {...governanceTitles,...workflowPages,feishu:"飞书接入",audit:"操作审计",developer:"开发者后台",mywork:"我的工单与入职",inquiries:"员工问询",services:"服务管理",chat:"员工服务助手",search:"查找测试",model:"模型配置",home:"工作概览",org:"组织架构",staff:"员工管理",library:"制度知识库",ledger:"年假管理",mine:"我的年假",center:"制度中心"}[page];
  workspaceShell(page);
  el("menu").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed",String(b.dataset.page===page)));
  const listing=el("listing"), actions=el("actions");
  listing.replaceChildren(); actions.replaceChildren(); el("notice").textContent=notice;
  try {
    if(page==="releases") await releasePage(version);

    if(page==="model")actions.append(action("查找测试",()=>showPage("search")));
    if(page==="staff")actions.append(action("新增部门",()=>openForm("deptDialog")));
    if(page==="feishu") await feishuPage(listing,version);
    if(page==="audit") await auditPage(listing,version);
    if(page==="analytics") await analyticsPage(version);
    if(page==="conflicts") await conflictPage(version,policyId);
    if(page==="developer") await developerPage(version);
    if(Object.hasOwn(workflowPages,page)) await workflowPage(page,version);
    if(page==="home") await workspaceHome(listing,version);
    if (["mywork","inquiries","services"].includes(page)) await servicePage(page,version);
    if (page==="chat") await chatPage(version);
    if (page==="search") await searchPage(version);
    if (page==="model") await modelPage(version);
    if (page==="ledger" || page==="mine") await leavePage(page,version);
    if (page==="library" || page==="center") await policyPage(page,version);
    if (page==="org") {
      const groups=await api("organization");
      if (version!==pageVersion) return;

      listing.append(node("h2","公司组织架构"));
      const cards=node("div",undefined,"groups");
      for (const [dept,members] of Object.entries(groups)) {
        const card=node("section",undefined,"group");
        card.append(node("h3",dept+" · "+members.length+" 人"));
        members.forEach(m=>card.append(personLabel(m)));
        if (!members.length) card.append(node("small","暂无启用成员"));
        cards.append(card);
      }
      listing.append(cards);
    }
    if (page==="staff") {
      const data=await api("employees");
      if (version!==pageVersion) return;
      staffData=data;
      actions.append(action("新增员工",()=>openStaff()),action("批量导入",()=>{
        openForm("importDialog"); resetPreview();
      }));
      const table=node("table"), header=table.createTHead().insertRow();
      ["员工","员工编号","部门","角色","状态","操作"].forEach(h=>header.append(node("th",h)));
      const body=table.createTBody();
      for (const p of data.people) {
        const row=body.insertRow();
        row.insertCell().append(personLabel(p));
        [p.account,p.department,p.role,p.enabled?"启用":"停用"].forEach(v=>row.insertCell().textContent=v);
        const cell=row.insertCell();
        if (data.roles.includes(p.role)) cell.append(action("编辑",()=>openStaff(p)));
      }
      listing.append(table);
    }
  } catch(err) {el("notice").textContent=err.message;}
}
function openForm(id) {
  const dialog=el(id), form=dialog.querySelector("form");
  form.reset(); form.querySelector("[role=alert]").textContent="";
  dialog.showModal();
}
function openStaff(person=null) {
  editing=person;
  openForm("staffDialog");
  const f=el("staffForm").elements;
  el("formTitle").textContent=person?"编辑员工":"新增员工";
  el("pwLabel").textContent=person?"重置密码（留空保留原密码）":"初始密码（至少 10 位）";
  el("deptList").replaceChildren(...staffData.departments.map(d=>new Option(d,d)));
  f.role.replaceChildren(...staffData.roles.map(r=>new Option(r,r)));
  f.account.disabled=f.role.disabled=!!person;
  f.password.required=!person;
  if (person) {
    for (const k of ["name","account","department","role"]) f[k].value=person[k];
    f.enabled.checked=!!person.enabled;
  }
}
document.querySelectorAll("[data-page]").forEach(b=>b.onclick=()=>showPage(b.dataset.page));
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>b.closest("dialog").close());
function onSave(id,handler) {
  document.getElementById(id).onsubmit=async e=>{
    e.preventDefault();
    const form=e.currentTarget, submit=form.querySelector(".primary");
    submit.disabled=true;
    try {await handler(form);}
    catch(err){form.querySelector("[role=alert]").textContent=err.message;}
    finally{submit.disabled=false;}
  };
}
onSave("staffForm",async form=>{
  const f=form.elements, values={};
  for(const k of ["name","account","department","role","password"]) values[k]=f[k].value;
  await api(editing?"employees/"+editing.id:"employees",{...values,enabled:f.enabled.checked});
  form.reset(); el("staffDialog").close();
  await showPage("staff","员工信息已保存");
});
onSave("deptForm",async form=>{
  await api("departments",{name:form.elements.name.value});
  el("deptDialog").close(); await showPage("staff","部门已添加");
});
function resetPreview(){
  pendingImport=null; el("preview").replaceChildren(); el("importBtn").textContent="预览与校验";
}
document.getElementById("importForm").oninput=resetPreview;
document.getElementById("importDialog").onclose=()=>{resetPreview();el("importForm").reset();};
onSave("importForm",async form=>{
  if (pendingImport) {
    const result=await api("employees/import/confirm",pendingImport);
    el("importDialog").close();
    await showPage("staff","已导入 "+result.passed+" 行，跳过 "+result.skipped+" 行");
    return;
  }
  const file=form.elements.file.files[0];
  if (file.size>2000000) throw Error("文件过大，请拆分后导入");
  const bytes=await file.arrayBuffer();
  let csv_text;
  try {csv_text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);}
  catch {csv_text=new TextDecoder("gb18030").decode(bytes);}
  const payload={csv_text,password:form.elements.password.value};
  const result=await api("employees/import/preview",payload);
  const preview=el("preview");
  preview.replaceChildren(node("strong","可导入 "+result.passed+" 行，跳过 "+result.skipped+" 行"));
  result.rows.forEach(r=>preview.append(node("div","第 "+r.number+" 行 · "+r.account+" "+r.name+" · "+(r.error||"通过"),r.error?"invalid":"")));
  if(result.passed) {pendingImport=payload;el("importBtn").textContent="确认导入";}
});
