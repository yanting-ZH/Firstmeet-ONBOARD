const el = id => document.getElementById(id);
let setup = false, management = ["/hr","/operations"].includes(location.pathname);
async function api(path, data) {
  const options = data === undefined ? {} : {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)};
  const tracked=window!==top && (data!==undefined || document.documentElement.dataset.guideInteraction);
  const signal=status=>{
    if(!tracked)return;
    if(status==="处理中")document.documentElement.dataset.guideRequest="1";
    else delete document.documentElement.dataset.guideRequest;
    document.dispatchEvent(new CustomEvent("guide-request",{detail:status}));
  };
  signal("处理中");
  try{
    const res = await fetch("/api/" + path, options);
    const isJson=(res.headers.get("Content-Type")||"").includes("application/json");
    const body=isJson ? await res.json() : null;
    if (!res.ok) {
      const message=res.status>=500?"服务端处理失败，请查看后端日志。":"请求未成功，请刷新后重试。";
      const error=Error(typeof body?.detail==="string" ? body.detail : message+"（HTTP "+res.status+"）");
      error.policyAction=res.headers.get("X-Policy-Action");
      throw error;
    }
    if(!isJson)throw Error("服务端返回了异常格式，请刷新后重试。");
    signal(path==="logout"?"退出账号":"已完成");
    return body;
  }catch(err){signal("失败 · "+err.message);throw err;}
}
function tab(admin) {
  management = admin;
  el("accountLabel").textContent = admin || setup ? "管理账号" : "员工编号 / 员工账号";
  el("manager").setAttribute("aria-pressed", String(admin));
  el("employee").setAttribute("aria-pressed", String(!admin));
  el("message").textContent = "";
}
async function render() {
  const state = await api("state");
  setup = state.setup;
  el("auth").hidden = !!state.user;
  el("workspace").hidden = !state.user;
  if (state.user) {
    const overview = await api("overview?management=" + (state.user.role !== "员工"));
    el("welcome").textContent = overview.welcome;
    el("identity").textContent = state.user.name;
    el("role").textContent = state.user.department + " · " + state.user.role;
    initDirectory(state.user);
    return;
  }
  ++pageVersion;
  clearTimeout(chatTimer);
  currentChat=null;
  el("listing").replaceChildren();
  el("entry").reset();
  el("entry").elements.password.type = "password";
  el("entry").elements.password.autocomplete = setup ? "new-password" : "current-password";
  el("title").textContent = setup ? "创建你的工作空间" : ({"/hr":"登录 HR 管理后台","/operations":"登录产品运营后台"}[location.pathname]||"登录初见");
  el("submit").textContent = setup ? "创建并进入工作空间" : "登录";
  el("tabs").hidden = el("foot").hidden = el("forgot").hidden = setup;
  el("nameLabel").hidden = !setup;
  el("entry").elements.name.required = setup;
  document.getElementById("demoEntry")?.remove();
  if(state.demo){
    const entry=node("div",undefined,"devActions");entry.id="demoEntry";
    entry.append(node("small","独立演示 · 虚构数据 · 重启演示可重置"));
    for(const [space,label,path] of [["employee","体验员工","/assistant"],["hr","体验 HR","/hr"],["operations","体验运营","/operations"]]){
      const b=action(label,async()=>{try{await api("demo/enter",{space});location.assign(path);}catch(e){el("message").textContent=e.message;}});
      b.type="button";entry.append(b);
    }
    el("entry").prepend(entry);
  }else if(!setup && location.pathname==="/operations" && location.hostname==="127.0.0.1"){
    const entry=node("div");entry.id="demoEntry";
    const link=node("a","打开独立演示工作台");link.href="http://127.0.0.1:8779/operations";
    entry.append(link,node("small","　需先运行 demo.py"));el("entry").prepend(entry);
  }
  tab(management);
}
el("employee").onclick = () => tab(false);
el("manager").onclick = () => tab(true);
el("show").onchange = e => el("entry").elements.password.type = e.target.checked ? "text" : "password";
el("forgot").onclick = () => el("message").textContent = "请联系公司 HR 或系统管理员重置密码";
el("entry").onsubmit = async e => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target));
  try {
    await api(setup ? "setup" : "login", {...data, management});
    e.target.reset();
    const {user}=await api("state");
    const home={"HR 管理员":"/hr","产品运营":"/operations","系统管理员":"/operations"}[user.role];
    location.assign(management||setup?(user.role==="系统管理员" && location.pathname==="/hr"?"/hr":home||"/employee"):isConcierge?"/assistant":"/employee");
  } catch (err) {el("message").textContent = err.message;}
};
el("exit").onclick = async () => {await api("logout", {}); await render();};
el("change").onclick = () => {el("passwordForm").reset(); el("changeError").textContent=""; el("dialog").showModal();};
el("cancel").onclick = () => el("dialog").close();
el("passwordForm").onsubmit = async e => {
  e.preventDefault();
  try {
    await api("password", Object.fromEntries(new FormData(e.target)));
    el("dialog").close();
  } catch(err) {el("changeError").textContent = err.message;}
};
render().catch(() => {el("auth").hidden=false; el("message").textContent="工作空间连接失败，请刷新重试";});
