"use strict";
const $=id=>document.getElementById(id),main=$("content");
function n(tag,text,cls){const x=document.createElement(tag);if(text!=null)x.textContent=text;if(cls)x.className=cls;return x;}
function button(text,fn){const b=n("button",text);b.onclick=fn;return b;}
function link(text,href){const a=n("a",text);a.href=href;return a;}
function storeRead(key,fallback){try{return JSON.parse(localStorage.getItem("academy."+(viewer?.id??"guest")+"."+key))??fallback;}catch{return fallback;}}
function save(key,value){localStorage.setItem("academy."+(viewer?.id??"guest")+"."+key,JSON.stringify(value));}
function table(head,rows){const t=n("table"),tr=t.createTHead().insertRow();head.forEach(h=>tr.append(n("th",h)));const body=t.createTBody();rows.forEach(r=>{const row=body.insertRow();r.forEach(v=>row.insertCell().textContent=v);});return t;}
const tabs=["设计理念","业务流程","功能架构","PRD 详解","设计要点","踩坑指南","亮点与复用"];
const sections=["模块学习","产品全景","专业 PRD","实训","面试作品","我的笔记"];
let modules=[],page,unit,tab,viewer=null,timers=[];
function url(p,m,t){return "#"+new URLSearchParams({p,...(m?{m}:{}),...(t?{t}:{})});}
function section(title,...items){const box=n("article");box.append(n("h2",title),...items);main.append(box);return box;}
function menu(){
 const nav=$("menu");nav.replaceChildren();
 for(const s of sections){const a=link(s,url(s));a.setAttribute("aria-current",page===s);nav.append(a);}
 for(const g of new Set(modules.map(m=>m[0]))){const d=n("details");d.open=page===sections[0]&&unit[0]===g;d.append(n("summary",g));
 for(const m of modules.filter(x=>x[0]===g)){const a=link((storeRead("read",[]).includes(m[1])?"✓ ":"")+m[1],url(sections[0],m[1]));a.setAttribute("aria-current",page===sections[0]&&m===unit);d.append(a);}nav.append(d);}
}
function lesson(){
 const m=unit;main.append(n("small",m[0]),n("h1",m[1]),n("p",m[2]));const bar=n("nav",null,"tabs");
 tabs.forEach(t=>{const a=link(t,url(page,m[1],t));a.className="pill";a.setAttribute("aria-current",tab===t);bar.append(a);});main.append(bar);
 const bodies=[m[2]+"。设计时首先问："+m[7]+"，这会如何影响用户？",m[3],m[4],prdModule(m),m[6],m[7]+"。验收时应检查："+m[5],m[8]+"。可用下述场景验证："+m[5]];
 section(tab,n("pre",bodies[tabs.indexOf(tab)]));main.append(n("p","当前局限 · "+m[9],"muted"));
 const seen=storeRead("read",[]);main.append(button(seen.includes(m[1])?"✓ 已读（撤销）":"标记为已读",()=>{save("read",seen.includes(m[1])?seen.filter(x=>x!==m[1]):[...seen,m[1]]);render();}));
}
function prdModule(m){
 const actor={"员工体验":"员工","服务闭环":"服务参与者","管理运营":"业务管理者","开发与质量":"质量维护人员","平台基础":"平台使用者"}[m[0]];
 return ["用户故事 · 作为"+actor+"，我希望"+m[2]+"。","功能描述 · "+m[3],"规则与约束 · "+m[6],"异常情况 · "+m[7]+"。当前局限："+m[9],"验收标准 · "+m[5]].join("\n");
}
const audiences=[["员工与新员工","制度散落、入职步骤不清","小初给出依据，任务清单可查看进度"],["HR、行政与财务经办人","重复答疑、责任交接难追踪","通过工单分派，按制度版本签收"],["产品运营与开发人员","很难复现回答质量波动","用评测记录和版本对比定位问题"]];
const layers=[["服务入口","门户按角色进入工作空间，小初承接咨询。"],["身份与访问边界","会话识别账号，接口检查角色、本人和部门范围。"],["员工服务与运营","工单、年假、签收各有独立的业务状态。"],["智能问答与质量控制","按意图查制度或台账，再核验回答与证据。"],["运行与数据底座","本机服务和 SQLite 保存状态，WeKnora 提供知识检索。"]];
function panorama(){
 main.append(n("h1","初见 · 产品全景"),n("p","以有依据的自助问答为入口，把制度、个人数据与人工服务连成可追溯的员工服务闭环。"),n("small","当前 · 本机试点版　定位 · 内部员工服务　目标 · 受控试点"));
 const nav=n("div",null,"tabs");main.append(nav);
 function block(title,...items){const dest=section(title,...items);nav.append(button(title,()=>dest.scrollIntoView({block:"center"})));}
 block("给谁用，解决什么问题",table(["用户","痛点","解法"],audiences),n("small","目标客群为假设，尚未经过客户访谈验证。"));
 const map=n("div");layers.forEach(([title,text])=>{const d=n("details");d.append(n("summary",title),n("p",text));map.append(d);});block("整体框架",map);
 block("竞品与优势",table(["替代方案","比较维度","初见的实现"],[["通用聊天机器人","事实依据","核验制度引用，单独查本人余额"],["企业聊天 FAQ 机器人","后续办理","回答可关联工单并查看处理事件"],["传统 HR 自助查询","解释与办理","同一入口支持制度解释及人工跟进"],["纯人工答疑","可追溯性","回答、反馈和发布版本有记录"]]));
 block("周期与里程碑",n("p","以下为假设的 16 周计划，工期尚待试点验证。"),table(["周次与里程碑","负责方","验收标准","依赖"],[
 ["1–2 范围与数据准备","HR、产品","确定示例账号、角色与数据范围","试点负责人"],["3–5 可信问答主链路","研发、HR","答案有依据，余额按本人查询","可用制度与模型"],["6–8 人工服务闭环","HR、研发","转人工后可分派、回复、关闭","咨询主链路"],["9–11 质量治理与运营","运营、研发","失败案例可复现并阻止发布","回归样本"],["12–14 受控试点","业务负责人","验证角色边界和办理记录","试点账号"],["15–16 发布准备与移交","运维、产品","演练回退并交付验收清单","试点反馈"]]));
}
const flows=[
 ["提问与回答","小林询问差旅住宿上限",["提问","检索","核验","回答"],["新增一条模拟咨询。","仅在小林可见的制度里找到住宿条款。","将上限与城市条件逐项对照原文。","展示带出处的结论，咨询标记为已答。"]],
 ["人工工单","小林认为报销材料说明不全",["评价","转人工","分派","关单"],["记录负面反馈和缺失材料。","创建待处理工单并关联原问题。","HR 分派给财务经办人，状态转为处理中。","补充材料说明并记录回复，关闭工单。"]],
 ["制度发布与签收","HR 更新差旅制度",["上传","复核","发布","签收"],["草稿解析出新条款。","对照旧版适用范围，保存复核理由。","发布通过门禁，产生版本快照。","按范围发起活动，模拟接收人完成签收。"]],
 ["提示词发布","运营缩短回答并保留引用",["草稿","评测","确认","上线"],["保存新的提示词草稿。","在相同题集上核对回归结果。","全部通过后记录人工确认与理由。","新版本成为在线配置，保留发布线索。"]]
];
function demo(flow){
 let i=0,timer;const box=n("div"),steps=n("div"),detail=n("p"),controls=n("div",null,"tabs");
 function stop(){clearInterval(timer);timer=null;}
 function paint(){steps.replaceChildren(...flow[2].map((s,k)=>n("span",s,k===i?"step now":"step")));detail.textContent=flow[3][i];}
 controls.append(button("播放",()=>{stop();if(i===3)i=0;paint();timer=setInterval(()=>{i++;paint();if(i===3)stop();},1200);timers.push(timer);}),button("暂停",stop),button("上一步",()=>{stop();i=Math.max(0,i-1);paint();}),button("下一步",()=>{stop();i=Math.min(3,i+1);paint();}));
 box.append(n("h3",flow[1]),steps,detail,controls);paint();return box;
}
const journeys=[["员工","提问 → 核对引用 → 申请协助","疑惑 → 放心或犹豫","回答缺少个案条件","就地转人工并保留上下文"],["HR","接单 → 分派 → 回复 → 关单","紧迫 → 明确","重复追问原始情况","关联回答与处理时间线"],["产品运营","观察 → 复现 → 评测 → 发布","不确定 → 可核对","指标变化原因混杂","比较同题结果并保留依据"]];
function prd(){
 main.append(n("h1","专业 PRD"),n("p","适用范围：初见本机试点。"));
 section("背景与目标",n("p","把员工的制度疑问和需要办理的事项分开处理。员工能核对答案来源，经办人能追溯办理进展。"));
 section("用户与场景",table(["角色","问题","工作方式"],audiences));
 section("功能范围",n("p","覆盖制度咨询、本人台账、人工服务、质量运营及学习演示。外部业务审批、自动扣假和生产级飞书通知在本期范围之外。"));
 section("业务体验（UE）",table(["角色","步骤","情绪","痛点","机会点"],journeys));
 section("核心业务流程",n("p","以下为预设虚构案例，播放与单步仅改变演示进度，不调用业务接口。"),...flows.map(demo));
 const box=section("各模块需求");modules.forEach(m=>{const d=n("details");d.append(n("summary",m[1]),n("pre",prdModule(m)));box.append(d);});
 section("数据与权限要求",n("p","部门范围约束制度访问，个人余额按会话账号查询。学习演示只使用教材和虚构案例。"));
 section("指标与口径",n("p","转人工比例按咨询关联工单统计；签收进度以活动接收人为分母。评测通过按题判断，发布前需逐题核对。"));
 section("风险与待确认事项",n("p","制度冲突可能漏检，低样本指标容易波动。真实访谈、试点收益及跨部门权限抽查结果待补充。"));
 main.append(button("下载 PRD（TXT）",()=>{const docs=[...main.querySelectorAll("article")].map(article=>{
   if(article.querySelector(".step"))return "核心业务流程（虚构模拟）\n"+flows.map(f=>f[0]+" · "+f[1]+"\n"+f[2].map((v,i)=>v+"："+f[3][i]).join("\n")).join("\n\n");
   const copy=article.cloneNode(true);
   copy.querySelectorAll("tr").forEach(row=>row.replaceWith(document.createTextNode([...row.cells].map(cell=>cell.textContent).join(" | ")+"\n")));
   copy.querySelectorAll("h2,h3,p,summary,pre").forEach(el=>el.append("\n"));
   return copy.textContent;
 });const blob=URL.createObjectURL(new Blob(["初见产品需求文档\n\n"+docs.join("\n\n")],{type:"text/plain;charset=utf-8"}));const a=link("",blob);a.download="初见产品需求文档.txt";a.click();setTimeout(()=>URL.revokeObjectURL(blob),1000);}));
}
function render(){
 timers.forEach(clearInterval);timers=[];const q=new URLSearchParams(location.hash.slice(1));page=sections.includes(q.get("p"))?q.get("p"):sections[0];unit=modules.find(m=>m[1]===q.get("m"))||modules[0];tab=tabs.includes(q.get("t"))?q.get("t"):tabs[0];menu();main.replaceChildren();[lesson,panorama,prd,practice,portfolio,notes][sections.indexOf(page)]();window.scrollTo(0,0);
}
window.addEventListener("DOMContentLoaded",async()=>{try{const r=await fetch("/assets/academy-catalog.txt");if(!r.ok)throw Error();modules=(await r.text()).trim().split(/\r?\n/).map(s=>s.split("|"));viewer=(await (await fetch("/api/state")).json()).user;render();window.addEventListener("hashchange",render);}catch{main.textContent="教材加载失败，请刷新重试。";}});
