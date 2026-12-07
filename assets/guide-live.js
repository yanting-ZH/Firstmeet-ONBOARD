const points=[
 [".composer textarea","输入问题","0","编辑问题，文字只保留在当前输入框。","上下文"],
 [".composer button,.deskTopics button,.topicList button","发送咨询","01234","读取当前问题，提交回答任务；页面轮询直到完成或失败。","检索增强回答"],
 [".citeNumber,.reply details details","核对单条引用","023","沿引用定位制度版本及原文位置，再检查原文是否支持这一结论。","证据约束"],
 [".reply details","查看回答依据与核验","023","展开保存在本次回答里的依据或验证记录。","证据约束"],
 [".replyActions","反馈与转人工","013","反馈关联本次回答；转人工后在工单中继续办理。","人工介入"],
 [".workMetrics>*,.hrMetrics>*,.govMetrics>button,.metricCard","统计指标","013","按当前筛选条件聚合业务记录，核对统计口径和时间范围。","评测"],
 [".debugCard,.devPanel","检索与评测","0123","在开发者后台查看候选切片、调整草稿并比较运行结果。","返回条数"],
 [".modelForm","连接设置","0134","保存模型参数并通过测试连接核实服务可达。","业务接口"],
 [".leaveCard,[data-page=mine]","本人年假","013","按登录账号读取对应年度的余额和流水。","工具调用"]
];
const targetSelector="a,button,summary,input,textarea,select,label,td,article,[data-page],.workMetrics>*,.hrMetrics>*,.debugCard";
function docPage(target,path){
 const menuPage=target.closest("button[data-page]")?.dataset.page;
 const workPage=target.ownerDocument.getElementById("workspace")?.dataset.page;
 const page=menuPage||workPage;
 return page && !path.startsWith("/assistant") ? path.split("?")[0]+"?page="+page : path;
}
function point(target){
 const path=frame.contentWindow.location.pathname+frame.contentWindow.location.search;
 const currentPage=docPage(target, path);
 const s=Object.values(routes).flat().find(x=>x[1]===currentPage)||selected;
 const entry=points.find(p=>target.closest(p[0]));
 if(entry)return [entry[1],path,...entry.slice(2)];
 const hit=target.closest(targetSelector);
 return hit?[((hit.innerText||hit.getAttribute("aria-label")||hit.placeholder||s[0]).trim().slice(0,44)),path,s[2],s[3],s[4]]:s;
}
let generation=0;
frame.addEventListener("load",()=>{
 const doc=frame.contentDocument;if(!doc)return;
 generation++;const path=frame.contentWindow.location.pathname+frame.contentWindow.location.search;frame.dataset.path=path;$("external").href=path;
 if([...$("page").options].some(o=>o.value===path))$("page").value=path;
 const css=doc.createElement("style");css.textContent=".guideExplain,.guideExplain *{cursor:help!important}.guideExplain :is("+targetSelector+"):hover{outline:2px solid #3894ac!important;outline-offset:-2px}";
 doc.head.append(css);mode(operating);
 if(doc.getElementById("auth") && !doc.getElementById("auth").hidden)$("status").textContent="请在操作状态登录后查看此页面。";
 function intercept(e){
   if(!(e.target instanceof doc.defaultView.Element))return;
   if(e.type==="keydown"&&e.key==="Escape"){exitGuide();return;}
   if(!operating){
     if(e.type==="keydown"&&["Tab","ArrowDown","ArrowUp","PageDown","PageUp"].includes(e.key))return;
     if(e.type==="click"||(e.type==="keydown"&&["Enter"," "].includes(e.key))){pause();describe(point(e.target));$("status").textContent="讲解状态 · 操作未提交";}
     e.preventDefault();e.stopImmediatePropagation();
   }else if(e.type==="click"&&e.target.closest(targetSelector)){pause();describe(point(e.target));$("status").textContent="真实操作 · 处理中";
     doc.documentElement.dataset.guideInteraction="1";
     setTimeout(()=>{delete doc.documentElement.dataset.guideInteraction;if($("status").textContent==="真实操作 · 处理中" && !doc.documentElement.dataset.guideRequest)$("status").textContent="真实操作 · 界面交互已完成";},0);}
 }
 for(const name of ["pointerdown","mousedown","click","auxclick","keydown","submit","beforeinput","drop"])doc.addEventListener(name,intercept,true);
 doc.addEventListener("guide-request",e=>{if(e.detail==="退出账号"){lastTrace=null;describe(selected);toolsPanel();return;}if(operating)$("status").textContent="真实操作 · "+e.detail;});
 doc.addEventListener("guide-answer",e=>{if(operating)loadTrace(e.detail.id,generation,e.detail.state);});
});
const stageHelp=[
 ["识别本次问题的办理路径","员工问题","判断制度、余额或其他意图","办理路径"],
 ["找到可见制度中的候选原文","问题与可见范围","检索并记录片段出处","候选片段"],
 ["形成候选回答","问题和候选片段","在证据范围内组织结论","候选结论与引文"],
 ["验证引用是否逐字存在","候选结论及原文","核对原文、位置和版本","保留下来的引用"],
 ["判断证据支持程度","通过规则检查的候选","复核对象、条件与冲突","支持情况"],
 ["整理本次回答状态","前序步骤结果","汇总依据与核验状态","最终状态"]
];
async function request(path,data){const r=await fetch("/api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});const v=await r.json();if(!r.ok)throw Error(typeof v.detail==="string"?v.detail:"请求未成功");return v;}
function stageNode(s,i,open=false){
 const d=el("details"),h=stageHelp[i]||stageHelp[5];d.open=open;d.append(el("summary",s.label+" · "+s.status+" · "+(s.ms==null?"未记录耗时":s.ms+" ms")));
 const body=el("div");fields(body,["逻辑","输入类型","处理步骤","输出类型","本次记录"],[h[0],h[1],h[2],h[3],[s.note,...(s.refs||[]).map(r=>r.title+" · "+r.position)].filter(Boolean).join("\n")||s.status]);d.append(body);return d;
}
let lastTrace;
async function loadTrace(id,gen,state){
 try{const trace=await request("service/traces/"+id);if(gen!==generation||!operating)return;lastTrace={id,trace,state};displayTrace();}
 catch(e){$("status").textContent=e.message;}
}
function displayTrace(){
 if(!lastTrace)return;pause();const {id,trace}=lastTrace;
 $("chainTitle").textContent="真实执行记录 · 回答 #"+id;$("chain").className="real";
 const nodes=trace.steps.map((s,i)=>stageNode(s,i));let pos=0;
 function cursor(i){pos=Math.min(Math.max(i,0),nodes.length-1);nodes.forEach((n,k)=>n.open=k===pos);}
 const controls=el("p");controls.append(btn("回放",()=>{pause();cursor(0);timer=setInterval(()=>{if(pos+1>=nodes.length)pause();else cursor(pos+1);},1600);}),btn("暂停",pause),btn("前一阶段",()=>{pause();cursor(pos-1);}),btn("后一阶段",()=>{pause();cursor(pos+1);}));
 $("chain").replaceChildren(controls,...nodes);$("status").textContent="真实操作 · "+(lastTrace.state==="失败"?"失败，请查看本次记录":trace.steps.some(s=>s.label==="最终状态"&&s.status==="未通过")?"已结束，请查看核验记录":"已完成");
}
function toolsPanel(){
 const box=$("experiments");box.replaceChildren();
 if(lastTrace)box.append(btn("查看上次真实轨迹",displayTrace));
 const d=el("details");d.append(el("summary","分支对比实验"));const q=el("textarea");q.value="差旅报销需要哪些材料？";q.setAttribute("aria-label","同一实验问题");
 const out=el("div"),run=btn("运行两组实验",async()=>{run.disabled=true;out.textContent="正在运行…";try{
 const rows=await request("guide/compare",{question:q.value});const grid=el("div");grid.className="branches";
 for(const r of rows){const col=el("div");col.append(el("h3","返回 "+r.limit+" 条"),el("p",r.status),el("p",r.answer),...r.steps.map((s,i)=>stageNode(s,i)));grid.append(col);}
 out.replaceChildren(el("p","候选 "+rows[0].count+" → "+rows[1].count+"；回答"+(rows[0].answer===rows[1].answer?"一致":"发生变化")+"；核验状态 "+rows[0].status+" → "+rows[1].status),grid);
 }catch(e){out.textContent=e.message;}finally{run.disabled=false;}});
 d.append(el("p","使用虚构差旅条款。只改变返回条数，问题与证据会交给已配置模型生成和核验。"),q,run,out);box.append(d);
}
const agent=btn("问问 Agent",async()=>{
 const quote=String(getSelection()).trim()||agent.dataset.quote;if(!quote)return;
 const d=el("dialog"),log=el("pre"),input=el("textarea");input.setAttribute("aria-label","继续追问");let history=[];
 const context=$("chainTitle").textContent+" / "+$("feature").textContent;
 async function ask(mode,question){follow.disabled=true;try{const r=await request("academy/coach",{mode,material:[context,quote,...history,question].join("\n").slice(-17500)});history.push(question,r.text);log.textContent=history.join("\n\n");input.value="";}catch(e){log.textContent=e.message;}finally{follow.disabled=false;}}
 const follow=btn("继续追问",()=>{if(input.value.trim())ask("追问",input.value.trim());});d.append(btn("关闭",()=>d.close()),el("blockquote",quote),log,input,follow,btn("保存学习笔记",async()=>{try{const {user}=await request("state");if(!user||!history.length)return;const key="academy."+user.id+".notes."+user.id;const notes=JSON.parse(localStorage.getItem(key)||"[]");notes.push({id:crypto.randomUUID(),group:"导航学习 · "+context,selected:quote,text:history.join("\n\n")});localStorage.setItem(key,JSON.stringify(notes));log.append("\n已保存到学习后台。");}catch(e){log.textContent=e.message;}}));document.body.append(d);d.onclose=()=>d.remove();d.showModal();await ask("解释","");
});agent.onpointerdown=e=>e.preventDefault();agent.hidden=true;document.body.append(agent);
document.addEventListener("selectionchange",()=>{const s=getSelection();agent.hidden=!(s.rangeCount&&$("chain").contains(s.anchorNode)&&s.toString().trim());if(!agent.hidden){agent.dataset.quote=s.toString().trim();agent.style.cssText="position:fixed;bottom:15px;right:15px;z-index:5";}});
routes.HR=[
 ["上传制度","/hr?page=library","013","选择原件、分类和部门范围；保存后异步解析，HR 查看解析结果。","业务接口","生成待发布制度或解析失败说明"],
 ["发布制度","/hr?page=conflicts","013","选中待发布版本，核对两侧原文并记录理由，发布时重新检查门禁。","版本发布与回滚","发布记录及制度状态"],
 ["员工管理","/hr?page=staff","013","核对员工编号、部门与角色，校验后保存账号或预览批量导入。","业务接口","更新员工资料或逐行导入结果"],
 ["年假调整","/hr?page=ledger","013","选择员工和年度，记录调整天数与原因，计算更新后的余额。","工具调用","带原因的台账流水"],
 ["工单处理","/hr?page=services","013","查看提交人与处理记录，分派经办人，回复后更新状态。","人工介入","经办人与工单时间线"],
 ["员工问询","/hr?page=inquiries","0123","核对回答内容、员工反馈和引用，必要时关联工单。","证据约束","问询记录与反馈跟进状态"],
 ["制度签收","/hr?page=campaigns","013","确认版本和范围，发起活动，再查看每位接收人的签收情况。","业务接口","固定版本快照与签收明细"]
];
routes.运营=[
 ["检索调试","/operations?page=developer&tab=检索调试","0123","选择模拟部门和问题，运行检索并核对候选原文。","返回条数","候选片段、位置及匹配情况"],
 ["切片管理","/operations?page=developer&tab=切片管理","013","检查片段边界，保留条款条件和原文位置。","文档切片","可复核的切片配置"],
 ["离线评测","/operations?page=developer&tab=评测集","01234","在固定问题上运行配置对比，检查失败项及覆盖范围。","评测","逐题结果与运行记录"],
 ["提示词发布","/operations?page=releases","0123","把草稿与回归结果关联，核实门禁，再由有权限的账号确认发布。","提示词对比","发布版本与审核记录"],
 ["运营分析","/operations?page=analytics","013","选择时间范围，从指标下钻来源记录并核对分母。","评测","运营指标及来源明细"],
 ["冲突检查（HR 权限）","/hr?page=conflicts","013","对照生效范围与冲突条款。此跨角色环节由 HR 或系统管理员办理。","证据约束","复核结论和理由"],
 ["知识缺口","/operations?page=gaps","013","按相关问询和反馈核实缺口，分派负责人并决定是否纳入评测。","人工介入","改进记录及评测线索"]
];
initialize();mode(false);
