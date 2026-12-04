async function portal(){
  const response=await fetch("/api/state");
  if(!response.ok)throw Error();
  const {user}=await response.json();
  const id=k=>document.getElementById(k);
  id("identity").textContent=user?user.name+" · "+user.role:"";
  function link(path,title){
    const a=document.createElement("a");a.href=path;a.textContent=title;id("cards").append(a);return a;
  }
  if(location.pathname!=="/"){
    const learning=location.pathname==="/learning";
    id("title").textContent=learning?"学习后台":"当前账号无权进入"+(location.pathname==="/hr"?" HR 管理后台":"产品运营后台");
    id("intro").textContent=learning?"即将开放":"请使用有权限的账号访问。";
    link("/","返回首页");
    if(!learning){const b=document.createElement("button");b.textContent="退出当前账号";b.onclick=async()=>{const r=await fetch("/api/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(r.ok)location.assign("/");};id("cards").append(b);}
    return;
  }
  id("cards").className="workspaceChoices";
  for(const [path,title,description,role] of [
    ["/employee","员工页","咨询制度、查询本人年假，跟进工单与入职任务。"],
    ["/hr","HR 管理后台","维护组织与员工信息，管理制度发布和员工服务。","HR 管理员"],
    ["/operations","产品运营后台","观察产品运行质量，优化知识检索、提示词和评测。","产品运营"],
    ["/learning","学习后台","学习产品设计、PRD 与架构，通过案例和实训理解 AI 助手。"]]){
    const a=link(path,"");
    for(const [tag,value] of [["strong",title],["p",description],["span",user&&role&&![role,"系统管理员"].includes(user.role)?"当前账号无此后台权限":!user&&path!=="/learning"?"登录并进入 →":"进入工作空间 →"]]){
      const part=document.createElement(tag);part.textContent=value;a.append(part);
    }
  }
}
portal().catch(()=>document.getElementById("intro").textContent="工作空间载入失败，请刷新重试。");
