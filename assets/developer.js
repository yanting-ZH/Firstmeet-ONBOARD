const devTabs=["检索调试","切片管理","Prompt 管理","评测集","运行记录"];
const devPromptLabels={
  career:["职业背景定制介绍","依据学员经历生成有事实边界的面试介绍。"],
  route:["个性化学习路线","按教材模块名称和投入工时制定路线。"],
  decision:["项目决策实训点评","按原始维度评分并逐字引用学员表述。"],
  interview:["模拟面试与复盘","按当前任务追问或生成学习复盘。"],
  explain:["学习划词解释","解释选文、给出假设例子与边界。"],
  discuss:["学习助手连续对话","结合已提供上下文回答本次追问。"],
  planner:["意图路由 · 规则参考","本机代码负责路由与权限，本项仅记录设计。"],
  generate:["生成回答","从候选原文提取结论和引用。"],
  audit:["核验回答","检查结论是否有依据、是否完整及是否存在冲突。"],
  protocol:["通用输出约束","生成与核验共同使用的输出格式及资料处理指令。"]
};
function devNumber(value,min,max){
  const field=textField(value);field.type="number";field.min=min;field.max=max;field.required=true;return field;
}
function devCard(title){
  const card=node("section",undefined,"debugCard");card.append(node("h3",title));return card;
}
function devButton(label,fn){
  const b=action(label,async()=>{
    b.disabled=true;
    try{await fn();}catch(e){el("notice").textContent=e.message;}finally{b.disabled=false;}
  });
  return b;
}
async function developerPage(version){
  const listing=el("listing"),overview=await api("dev/overview");if(version!==pageVersion)return;
  const metrics=node("div",undefined,"workMetrics devMetrics"),tabs=node("div",undefined,"serviceTabs"),panel=node("section",undefined,"devPanel");
  const summary=()=>drawMetrics(metrics,[["检索草稿版本","v"+overview.config.revision],["在线 Prompt","v"+overview.live_prompt],
    ["在线 / 草稿 Top-K",overview.live_top_k+" / "+overview.config.top_k],["评测题目",overview.count]]);
  listing.append(workspaceBanner("DEVELOPER WORKBENCH","开发者工作台","检索调试、切片维护与离线评测"),metrics,tabs,panel);
  summary();
  let tab="",generation=0,policyId=overview.policies[0]?.id,runId;
  const selected=new Set();
  async function render(name=tab){
    tab=name;const seq=++generation,active=()=>version===pageVersion&&seq===generation;
    const switchTo=(n)=>{if(active())return render(n);};
    const refresh=()=>switchTo(name);
    panel.replaceChildren();el("notice").textContent="";
    for(const b of tabs.children)b.setAttribute("aria-pressed",String(b.textContent===name));
    if(name==="检索调试"){
      const grid=node("div",undefined,"debugGrid"),left=devCard("检索参数"),right=devCard("按部门测试");
      const k=devNumber(overview.config.top_k,1,20),cap=devNumber(overview.config.candidates,1,100);
      left.append(node("p","按部门过滤后，合并关键词和语义候选，保留排名靠前的原文。"),
        labeled("最终保留数量（Top-K）",k),labeled("每路候选数量",cap),devButton("保存配置草稿",async()=>{
          if(!k.reportValidity()||!cap.reportValidity())return;
          overview.config=await api("dev/config",{revision:overview.config.revision,top_k:Number(k.value),candidates:Number(cap.value)});
          if(active()){summary();el("notice").textContent="已保存草稿，员工端仍使用在线配置。";}
        }));
      const dep=dropdown(overview.departments),q=textField("",true),results=node("div");q.required=true;q.maxLength=2000;
      right.append(labeled("评测部门",dep),labeled("检索问题",q),devButton("运行检索",async()=>{
        if(!q.reportValidity())return;
        const hits=await api("dev/search",{question:q.value,department:dep.value});
        results.replaceChildren(node("h3","命中 "+hits.length+" 段原文"),node("small","分数仅用于排序，不代表可信概率。"));
        hits.forEach((h,i)=>{const d=fold((i+1)+" · "+h.title+" · "+h.version+" · "+h.score.toFixed(4));
          d.append(node("small",h.position),node("p",h.text));results.append(d);});
      }),results);grid.append(left,right);panel.append(grid);
    }else if(name==="切片管理"){
      if(!policyId){panel.append(node("p","暂无已解析的制度"));return;}
      const view=await api("dev/chunks/"+policyId);if(!active())return;
      const doc=dropdown(overview.policies.map(p=>[p.title+" · "+p.version,p.id]),policyId);
      doc.onchange=()=>{policyId=Number(doc.value);refresh().catch(e=>el("notice").textContent=e.message);};
      const length=devNumber(view.length,32,4000),status=node("p"),rev={source:view.source,revision:view.revision};
      const controls=node("div",undefined,"devControls");
      controls.append(labeled("制度版本",doc),labeled("切片长度（字）",length),devButton("重新建立索引",async()=>{
        if(!length.reportValidity())return;
        const j=await api("dev/chunks/"+policyId+"/rebuild",{...rev,length:Number(length.value)});await progress(j.id,true);
      }));
      async function progress(id,reload){
        const j=await api("dev/jobs/"+id);if(!active())return;
        status.textContent=j.state+" · "+j.progress+"% · "+j.note;
        if(j.state==="运行中")setTimeout(()=>{if(active())progress(id,true).catch(e=>status.textContent=e.message);},1200);
        else if(reload&&j.state==="完成")await refresh();
      }
      panel.append(controls,node("small","检查金额和适用条件是否落在同一段。切片编辑保存在开发者草稿索引。"),status,
        serviceTable(["编号","位置","字数","内容","操作"],view.chunks.map((c,i)=>[
          i+1,c.position,c.text.length,node("p",c.text,"devExcerpt"),action("编辑",()=>{
            const t=textField(c.text,true);t.required=true;t.maxLength=12000;
            formPanel("编辑第 "+(i+1)+" 段",[node("p",c.title+" · "+c.version+" · "+c.position),labeled("内容",t)],"保存切片",async()=>{
              await api("dev/chunks/"+c.policy,{...rev,number:i+1,text:t.value});await refresh();
            });
          })]),"没有切片"));
      if(view.job)await progress(view.job,false);
    }else if(name==="Prompt 管理"){
      const versions=await api("dev/prompts");if(!active())return;
      const options=versions.map(v=>["v"+v.id+" · "+v.actor,v.id]);
      const select=dropdown(options),meta=node("p"),editors=node("div",undefined,"debugGrid"),fields={};
      for(const [key,[title,desc]] of Object.entries(devPromptLabels)){
        fields[key]=textField("",true);fields[key].rows=7;fields[key].maxLength=12000;
        const card=devCard(title);card.append(node("p",desc),labeled("指令内容",fields[key]));editors.append(card);
      }
      const fill=()=>{const v=versions.find(item=>item.id===Number(select.value));meta.textContent=leaveTime(v.stamp)+" · "+v.actor+" · "+v.reason;
        for(const key of Object.keys(fields)){fields[key].value=v.content[key]??"";fields[key].placeholder="此版本未自定义，沿用系统规则";}};
      select.onchange=fill;fill();
      const reason=textField();reason.required=true;reason.maxLength=1000;
      panel.append(labeled("载入版本",select),meta,node("small","意图与权限判断使用本机规则。在线版本 v"+overview.live_prompt+"，草稿可在 Prompt 发布页运行回归。"),editors,labeled("修改原因",reason),
        devButton("另存为新草稿版本",async()=>{
          if(!reason.reportValidity())return;
          const content=Object.fromEntries(Object.entries(fields).filter(([k,f])=>["generate","audit","protocol"].includes(k)||f.value.trim()).map(([k,f])=>[k,f.value]));
          await api("dev/prompts",{content,reason:reason.value});await refresh();
        }));
      const compare=devCard("A/B 对比"),a=dropdown(options,1),b=dropdown(options,versions[0].id);
      compare.append(node("p","同一批题目、同一组原文及模型配置下比较两个版本。结果仅反映本次离线评测。"),labeled("版本 A",a),labeled("版本 B",b),
        node("p","当前选中 "+selected.size+" 道题"),devButton("选择评测题",()=>switchTo("评测集")),devButton("运行 A/B 对比",async()=>{
          if(a.value===b.value)throw Error("请选择两个不同版本");
          await startRun([Number(a.value),Number(b.value)]);
        }));panel.append(compare);
    }else if(name==="评测集"){
      const [cases,imports,versions]=await Promise.all([api("dev/cases"),api("dev/imports"),api("dev/prompts")]);if(!active())return;
      overview.count=cases.length;summary();
      const opts=dropdown(versions.map(v=>["v"+v.id,v.id]),1),controls=node("div",undefined,"devControls");
      controls.append(action("新增题目",()=>devCaseEditor({},overview.departments,"dev/cases",refresh)),labeled("评测 Prompt",opts),
        devButton("运行所选题目",()=>startRun([Number(opts.value)])),devButton("选择 A/B 版本",()=>switchTo("Prompt 管理")));
      const importer=dropdown([["选择已确认脱敏的题目",""],...imports.map(i=>[i.question,i.turn])]);
      controls.append(importer,action("导入反馈 / 缺口题",()=>{
        const i=imports.find(i=>i.turn===Number(importer.value));if(i)devCaseEditor(i,overview.departments,"dev/imports/"+i.turn,refresh);
        else el("notice").textContent="请选择已在反馈或缺口页确认脱敏的题目。";
      }));
      const checks=new Map(),selectionBar=node("div",undefined,"devControls"),count=node("span");
      count.setAttribute("role","status");
      const all=action("全选",()=>setAll(true)),none=action("全不选",()=>setAll(false));
      function selectionChanged(){
        count.textContent="已选 "+selected.size+" / "+cases.length+" 题";
        all.disabled=selected.size===cases.length;none.disabled=selected.size===0;
      }
      function setAll(checked){
        selected.clear();
        for(const [id,check] of checks){
          check.checked=checked;
          if(checked)selected.add(id);
        }
        selectionChanged();
      }
      selectionBar.append(all,none,count);
      panel.append(controls,node("p","开发回归检查引用、关键词、回答类型和拒答预期。请结合运行错误逐题查看；答案的正确性与完整性由独立评审评分。"),selectionBar,
        serviceTable(["选择","名称 / 部门","问题","预期","操作"],cases.map(c=>{
          const check=node("input");check.type="checkbox";check.checked=selected.has(c.id);check.setAttribute("aria-label","选择 "+c.name);
          checks.set(c.id,check);
          check.onchange=()=>{if(check.checked)selected.add(c.id);else selected.delete(c.id);selectionChanged();};
          const buttons=node("div",undefined,"devActions");
          buttons.append(action("编辑",()=>devCaseEditor(c,overview.departments,"dev/cases/"+c.id,refresh)),action("删除",()=>{
            formPanel("删除评测题",[node("p",c.name)],"确认删除",async()=>{await api("dev/cases/"+c.id+"/delete",{});selected.delete(c.id);await refresh();});
          }));
          return [check,c.name+" · "+c.department,node("p",c.question,"devExcerpt"),c.refuse?"应拒答":c.kind||"正常回答",buttons];
        }),"暂无评测题"));
      for(const id of selected)if(!checks.has(id))selected.delete(id);
      selectionChanged();
    }else{
      const runs=await api("dev/runs");if(!active())return;
      if(!runs.length){panel.append(node("p","暂无评测运行记录。"));return;}
      if(!runs.some(r=>r.id===runId))runId=runs[0].id;
      const sel=dropdown(runs.map(r=>["#"+r.id+" · "+leaveTime(r.stamp)+" · "+r.actor+" · "+r.state,r.id]),runId);
      sel.onchange=()=>{runId=Number(sel.value);refresh().catch(e=>el("notice").textContent=e.message);};
      const detail=await api("dev/runs/"+runId);if(!active())return;
      panel.append(labeled("运行记录",sel));
      devRunDetails(panel,detail,refresh);
      if(detail.state==="运行中")setTimeout(()=>{if(active())refresh().catch(e=>el("notice").textContent=e.message);},2200);
    }
    async function startRun(versions){
      if(!selected.size)throw Error("请先在评测集勾选题目");
      const r=await api("dev/runs",{cases:[...selected],versions});runId=r.id;await switchTo("运行记录");
    }
  }
  for(const t of devTabs)tabs.append(svcAction(t,()=>render(t)));
  const initialTab=new URLSearchParams(location.search).get("tab");
  await render(devTabs.includes(initialTab)?initialTab:devTabs[0]);
}

function devCaseEditor(c,depts,url,refresh){
  const name=textField(c.name||c.question||""),question=textField(c.question||"",true),department=dropdown(depts,c.department);
  const sources=textField((c.sources||[]).join("、")),keywords=textField((c.keywords||[]).join("、")),refuse=node("input");
  const kind=textField(c.kind||"");refuse.type="checkbox";refuse.checked=!!c.refuse;name.required=question.required=true;
  const terms=f=>f.value.split(/[、,，\n]/).map(s=>s.trim()).filter(Boolean);
  formPanel("评测题目",[labeled("名称",name),labeled("问题",question),labeled("部门",department),labeled("预期制度（以顿号分隔）",sources),
    labeled("预期关键词（以顿号分隔）",keywords),labeled("预期回答类型（可选）",kind),labeled("应该拒答",refuse)],"保存题目",async()=>{
    await api(url,{name:name.value,question:question.value,department:department.value,sources:terms(sources),keywords:terms(keywords),refuse:refuse.checked,kind:kind.value});
    await refresh();
  });
}

function devRunDetails(panel,d,refresh){
  const finished=d.items.filter(i=>i.outputs.length),metrics=node("div",undefined,"workMetrics");
  drawMetrics(metrics,[["运行状态",d.state],["已完成题目",finished.length+" / "+d.items.length],...d.versions.map((v,j)=>[
    "v"+v+" 自动通过率",finished.length?Math.round(100*finished.filter(i=>i.outputs[j]?.passed).length/finished.length)+"%":"—"])]);
  panel.append(metrics,node("small","运行时检索草稿 v"+(d.config.revision??"（发布快照）")+" · Top-K "+d.config.top_k+" · 每路候选 "+d.config.candidates));
  for(const i of d.items){
    const card=devCard(i.spec.name);card.append(node("p",i.spec.department+" · "+i.spec.question));
    if(!i.outputs.length){card.append(node("p",d.state==="运行中"?"等待运行":"未完成"));panel.append(card);continue;}
    if(d.versions.length===2)card.append(badge(i.comparable?"对比条件一致":"不可直接比较"));
    const grid=node("div",undefined,d.versions.length===2?"debugGrid":"");
    i.outputs.forEach((o,j)=>{
      const side=node("section");side.append(node("h4","v"+d.versions[j]+" · "+o.score+" 分 · "+(o.passed?"通过":"未通过")),
        node("p",o.error||o.answer||o.status),node("small","引用："+(o.titles?.join("、")||"无")));
      for(const [k,v] of Object.entries(o.checks||{}))side.append(node("small",k+" · "+(v==null?"未指定":v?"命中":"未命中")));
      grid.append(side);
    });
    const refs=fold("运行条件与检索原文（"+i.evidence.length+" 段）");refs.append(node("p",i.model.model||"无模型配置"));
    i.evidence.forEach(h=>refs.append(node("strong",h.title+" · "+h.version+" · "+h.position),node("p",h.text)));
    card.append(grid,refs,node("p",i.verdict?"人工复核 · "+i.verdict+" · "+i.reviewer+" · "+i.reason:"待人工复核"),
      action("人工复核",()=>{
        const v=dropdown(["通过","不通过"],i.verdict),reason=textField(i.reason||"",true);reason.required=true;
        formPanel("人工复核",[labeled("结论",v),labeled("理由",reason)],"保存复核",async()=>{
          await api("dev/results/"+i.id+"/review",{verdict:v.value,reason:reason.value});
          if(el("workspace").dataset.page==="developer")await refresh();
        });
      }));
    panel.append(card);
  }
}
