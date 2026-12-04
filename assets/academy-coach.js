const scenarios=[
 ["冲突条款","小林在两份有效制度中发现同一城市的住宿限额不同。","直接取较高值 / 核对范围并转人工 / 按上传时间选择","范围判断、证据核对、人工交接"],
 ["收到差评","员工评价报销回答缺少附件要求。","立即改正文 / 回查原文并复现 / 忽略单条评价","原因分析、变更控制、验证方法"],
 ["人工接管","咨询涉及特殊病假且现有条款只覆盖计划性请假。","直接套用 / 说明边界并建单 / 等待更多提问","触发条件、交接信息、责任跟进"],
 ["发布门禁","一条回归题仍然失败，业务希望今天切换提示词。","立即发布 / 查明失败后再测 / 删除失败题","质量标准、风险控制、回归计划"],
 ["余额查询","员工问剩余年假，台账未查到该年度记录。","按工龄估算 / 核实本人台账并引导补录 / 引用同事数据","数据来源、身份边界、异常处理"]
];
function field(parent,label,type="textarea",options=[]){
 const box=n("label",label),input=n(type==="number"?"input":type);
 if(type==="number"){input.type="number";input.min=1;input.value=4;}
 if(type==="select")options.forEach(opt=>input.append(new Option(opt,opt)));
 box.append(input);parent.append(box);return input;
}
function feedback(parent){
 const out=n("div");out.setAttribute("aria-live","polite");parent.append(out);return out;
}
function readable(v){
 if(Array.isArray(v))return v.map(readable).join("\n\n");
 if(v&&typeof v==="object")return Object.entries(v).map(([k,x])=>k+" · "+readable(x)).join("\n");
 return String(v);
}
async function coach(mode,data){
 const r=await fetch("/api/academy/coach",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({mode,...data})});const v=await r.json();
 if(!r.ok)throw Error(typeof v.detail==="string"?v.detail:"请检查输入长度和工时");return v.text||readable(v);
}
function submit(parent,label,out,run){
 const b=button(label,async()=>{b.disabled=true;out.textContent="教练正在分析…";try{const value=await run();out.replaceChildren(n("pre",value));}catch(e){out.textContent=e.message;}finally{b.disabled=false;}});
 parent.insertBefore(b,out);return b;
}
function access(parent){
 if(!viewer){parent.append(link("请先登录后使用 AI 功能","/employee"));return false;}
 parent.append(n("small","提交的学习资料将发送给已配置的模型。反馈仅供练习，不作为正式能力评定。"));return true;
}
function practice(){
 main.append(n("h1","产品学习实训"));const box=section("场景决策"),scenario=field(box,"选择场景","select",scenarios.map(s=>s[0])),desc=n("p"),dim=n("small");box.append(desc,dim);
 function scenarioView(){const s=scenarios[scenario.selectedIndex];desc.textContent=s[1]+" 可选做法："+s[2];dim.textContent="评价维度 · "+s[3];}
 scenario.onchange=scenarioView;scenarioView();
 if(access(box)){const answer=field(box,"你的方案及理由"),out=feedback(box);submit(box,"提交点评",out,()=>coach("点评",{scenario:scenario.value,material:desc.textContent,answer:answer.value}));}
 const plan=section("个性化学习路线");if(!access(plan))return;
 const bg=field(plan,"职业背景"),role=field(plan,"目标岗位","input"),weak=field(plan,"薄弱项","input"),hours=field(plan,"每周小时数","number"),weeks=field(plan,"计划周数","number"),out=feedback(plan);
 submit(plan,"生成学习路线",out,()=>coach("路线",{material:[bg.value,role.value,weak.value].join(" / "),hours:Number(hours.value),weeks:Number(weeks.value)}));
}
function portfolio(){
 main.append(n("h1","面试作品"));section("一分钟项目介绍",n("p","初见面向内部员工，以制度问答为入口。员工可以核对原文、查询本人年假，遇到回答覆盖不了的情况可以转人工。项目把权限、评测和发布门禁嵌入工作流，让试点人员能回查每一步的依据。"));
 section("立项过程与取舍",n("p","先建立账号、部门和制度可见性，再接入检索与回答核验；随后把反馈和工单接到人工服务。余额走结构化台账，避免让模型估算；冲突候选保留人工决定。"));
 section("困难、成果与追问",n("p","新制度发布会改变待复核的对照范围，复核必须在当前版本下重新确认。现有成果可通过角色隔离、工单办理和发布回归验证。用户规模、节省工时、线上准确率：【待补充】。"),
 n("p","问：为什么保留人工？答：证据不足时由经办人处理并留下记录。问：如何判断提示词改进？答：先看同题回归，再核对上线后的题目分布和指标口径。"));
 const box=section("职业背景定制介绍");if(!access(box))return;
 const bg=field(box,"职业背景与已证实的项目经历"),job=field(box,"目标岗位","input"),out=feedback(box);
 const background=()=>{if(!bg.value.trim()||!job.value.trim())throw Error("请填写职业背景和目标岗位");return bg.value+"；目标岗位："+job.value;};
 submit(box,"生成介绍",out,()=>coach("介绍",{material:background()}));
 const interview=section("模拟面试"),log=n("div");interview.append(log);const reply=field(interview,"本轮回答"),result=feedback(interview),history=[];let ended=false;
 const ask=submit(interview,"开始面试",result,async()=>{const base=background();if(history.length&&!reply.value.trim())throw Error("请先回答本轮问题");const last=reply.value.trim();const turns=history.concat(last?["学员："+last]:[]);const question=await coach("面试",{material:[base,...turns].join("\n")});if(last)history.push("学员："+last);history.push("面试官："+question);log.replaceChildren(n("pre",history.join("\n\n")));reply.value="";ask.textContent="提交并继续追问";return "请回答上方最新问题。";});
 submit(interview,"结束并复盘",result,async()=>{if(!history.length||ended)throw Error("请先开始一轮面试");const review=await coach("复盘",{material:[background(),...history,"最后补充："+reply.value].join("\n")});ended=true;ask.disabled=true;return review;});
}
function noteKey(){return "notes."+viewer.id;}
function notes(){
 main.append(n("h1","我的笔记"),n("small","笔记保存在当前浏览器。"));if(!viewer){access(main);return;}
 const list=storeRead(noteKey(),[]);if(!list.length)main.append(n("p","还没有保存的学习笔记。"));
 for(const group of new Set(list.map(x=>x.group))){const box=section(group);for(const item of list.filter(x=>x.group===group)){box.append(n("blockquote",item.selected),n("pre",item.text),button("删除笔记",()=>{save(noteKey(),list.filter(x=>x.id!==item.id));render();}));}}
}
let selection="";
document.addEventListener("selectionchange",()=>{
 const s=window.getSelection(),trigger=$("explain");if(!s.rangeCount||!main.contains(s.anchorNode)||!main.contains(s.focusNode)||!s.toString().trim()){trigger.hidden=true;return;}
 selection=s.toString().trim().slice(0,1800);const rect=s.getRangeAt(0).getBoundingClientRect();trigger.hidden=false;trigger.style.left=Math.max(4,Math.min(rect.right,innerWidth-110))+"px";trigger.style.top=Math.max(4,Math.min(rect.bottom,innerHeight-45))+"px";
});
$("explain").onpointerdown=e=>e.preventDefault();
$("close").onclick=()=>$("panel").close();
$("explain").onclick=async()=>{
 const selected=selection,group=page===sections[0]?unit[1]:page,context=[page,group,tab,main.innerText.slice(0,2400)].join(" / ");
 $("explain").hidden=true;const d=$("discussion");d.replaceChildren(n("blockquote",selected));$("panel").showModal();if(!access(d))return;
 const dialog=[],log=n("pre");d.append(log);const input=field(d,"继续追问"),out=feedback(d);
 const material=()=>[context,"选中原文："+selected,...dialog].join("\n");
 const follow=submit(d,"发送追问",out,async()=>{const q=input.value.trim();if(!q)throw Error("请填写追问");const r=await coach("追问",{material:material()+"\n追问："+q});dialog.push("追问："+q,r);log.textContent=dialog.join("\n\n");input.value="";return "";});
 follow.disabled=true;
 const saveNote=button("保存为笔记",()=>{const list=storeRead(noteKey(),[]);list.push({id:crypto.randomUUID(),group,selected,text:dialog.join("\n\n")});save(noteKey(),list);out.textContent="已保存到我的笔记";});saveNote.disabled=true;d.append(saveNote);
 try{log.textContent="正在解释…";dialog.push(await coach("解释",{material:material()}));log.textContent=dialog[0];follow.disabled=saveNote.disabled=false;}catch(e){log.textContent=e.message;}
};
