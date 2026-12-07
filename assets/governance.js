const governanceTitles={releases:"Prompt 发布",analytics:"运营分析",conflicts:"制度冲突检查"};
const govApi=(path,data)=>api("governance/"+path,data);

async function releasePage(version){
  const d=await govApi("releases");if(version!==pageVersion)return;
  const list=el("listing"),actions=el("actions"),refresh=()=>showPage("releases");
  actions.append(action("保存发布草稿",()=>{
    const options=d.prompts.map(p=>["v"+p.id+" · "+p.reason,p.id]);
    const a=dropdown(options,d.prompts.at(-1).id),b=dropdown(options),slot=dropdown([["A","0"],["B","1"]]);
    formPanel("保存发布草稿",[node("p","固定开发者后台当前的检索参数和切片，基于线上 v"+d.live+"。"),labeled("分支 A",a),labeled("分支 B",b),labeled("发布时启用",slot)],
      "保存草稿",async()=>{await govApi("drafts",{base:d.live,a:+a.value,b:+b.value,slot:+slot.value});await refresh();});
  }));
  list.append(workspaceBanner("QUALITY GOVERNANCE","线上版本 v"+d.live,"先回归，再确认发布。恢复历史版本会生成新草稿，也需重新评测。"),
    node("p","离线回归只覆盖评测集内前 10 道有效题目，无法覆盖所有真实咨询。"));
  const diff=async id=>{
    const items=await govApi("diff/"+id),{body}=dialogPanel("与当前线上版本的差异");
    if(!items.length)body.append(node("p","配置内容相同"));
    for(const item of items){
      body.append(node("h3",({top_k:"最终保留数量",candidates:"每路候选数量",legacy:"基线检索方式"})[item.field]||item.field));
      const box=node("p",undefined,"govDiff");
      item.segments.forEach(s=>{if(s.kind==="equal")box.append(document.createTextNode(s.old));else{
        if(s.old)box.append(node("del",s.old));if(s.new)box.append(node("ins",s.new));
      }});body.append(box);
    }
  };
  let running=false;
  for(const draft of d.drafts){
    const cfg=JSON.parse(draft.config),card=devCard(draft.published?"历史发布 v"+draft.published:"草稿 #"+draft.id);
    card.append(node("p",[draft.base?"基于 v"+draft.base:"初始基线",draft.actor,workflowTime(draft.stamp),"Top-K "+cfg.top_k,
      "A v"+draft.a+" / B v"+draft.b+" · 启用 "+("AB"[draft.slot])].join("　·　")));
    const buttons=node("div",undefined,"devActions");buttons.append(devButton("查看差异",()=>diff(draft.id)));
    if(draft.published){
      card.append(node("p",draft.note));buttons.append(devButton("恢复为新草稿",async()=>{await govApi("restore/"+draft.id,{});await refresh();}));
    }else{
      buttons.append(devButton("运行回归",async()=>{await govApi("regress/"+draft.id,{});await refresh();}),
        action("人工确认发布",()=>{
          const run=dropdown(draft.runs.map(r=>["#"+r.run+" · "+r.state,r.run])),check=node("input"),note=textField("",true);check.type="checkbox";
          formPanel("人工确认发布",[labeled("本草稿回归记录",run),labeled("我已检查差异和回归结果，确认发布",check),labeled("发布说明（至少 5 个字）",note)],
            "确认发布",async()=>{await govApi("publish/"+draft.id,{run:run.value?+run.value:null,confirmed:check.checked,note:note.value});await refresh();});
        }));
    }
    card.append(buttons);
    for(const r of draft.runs){
      const pass=r.results.filter(x=>x.passed).length,detail=fold("回归 #"+r.run+" · "+r.state+" · 启用分支通过 "+pass+" / "+r.results.length);
      if(r.state==="运行中")running=true;
      for(const t of r.results)detail.append(node("p",(t.passed?"通过":"未通过")+" · "+t.name+(t.reason?" · "+t.reason:"")));
      card.append(detail);
    }
    list.append(card);
  }
  if(d.audit.length){
    const audit=fold("发布审计 · "+d.audit.length+" 条");
    audit.append(serviceTable(["操作人","发布时间","发布说明"],d.audit.map(r=>[r.actor_name,workflowTime(r.stamp),r.action]),"暂无记录"));list.append(audit);
  }
  function poll(){
    if(version!==pageVersion)return;
    if(document.querySelector("dialog[open]"))setTimeout(poll,2500);
    else refresh().catch(e=>el("notice").textContent=e.message);
  }
  if(running)setTimeout(poll,2500);
}

function metricRecords(title,records,base){
  const {body}=dialogPanel(title+" · 原始记录");
  const draw=(label,group)=>{body.append(node("h3",label+" · "+group.length+" 条"),serviceTable(["记录","事项","人员","时间","说明"],
    group.map(r=>["#"+r.id,r.title,r.name,workflowTime(r.stamp),r.detail]),"当前范围没有记录"));};
  draw(base?"分子":"明细",records);if(base)draw("分母",base);
}

async function analyticsPage(version){
  const selector=dropdown([["近 7 天","7"],["近 30 天","30"],["近 90 天","90"]],30),panel=node("div");
  el("actions").append(labeled("统计范围",selector));el("listing").append(panel);
  let generation=0;
  async function load(){
    const n=++generation,d=await govApi("analytics?days="+selector.value);
    if(version!==pageVersion||n!==generation)return;
    const cards=node("div",undefined,"govMetrics");
    for(const m of d.metrics){
      const button=action("",()=>metricRecords(m.label,m.records,m.base));
      button.append(node("strong",m.value),node("b",m.label),node("small",m.rule));cards.append(button);
    }
    function chart(label,data){
      const card=devCard(label),peak=Math.max(1,...Object.values(data).map(v=>v.length));
      for(const [key,list] of Object.entries(data)){
        const button=action("",()=>metricRecords(key,list)),bar=node("span",undefined,"govBar");
        bar.style.width=(100*list.length/peak)+"%";button.className="govChartRow";
        button.append(node("span",key),node("b",String(list.length)),bar);card.append(button);
      }
      if(!Object.keys(data).length)card.append(node("p","暂无记录"));
      return card;
    }
    const grid=node("div",undefined,"debugGrid");grid.append(chart("咨询主题 · 关键词归类",d.topics),chart("未解决问题排行 · 代理指标",d.unresolved));
    panel.replaceChildren(cards,grid);
  }
  selector.onchange=()=>load().catch(e=>el("notice").textContent=e.message);await load();
}

function compareClauses(item){
  const grid=node("div",undefined,"clauseCompare");
  for(const [label,side] of [["待发布原文",item.new],["已发布原文",item.old]]){
    const part=node("section");
    part.append(node("strong",label),node("small",side.title+" · 版本 "+side.version+" · 第 "+side.line+" 行"),node("blockquote",side.text));
    grid.append(part);
  }
  return grid;
}

async function conflictPage(version,policyId){
  const docs=await govApi("conflicts");if(version!==pageVersion)return;
  const list=el("listing"),panel=node("section"),doc=dropdown(docs.map(d=>[d.title+" · "+d.version,d.id]));
  list.append(node("p","按适用范围、金额、期限和审批条件筛选，最多显示 60 个候选。此检查可能漏检或误报，结论需人工判断，不构成法律意见。"));
  if(!docs.length){list.append(node("p","暂无待发布或可重新发布的制度。"));return;}
  if(policyId!=null){
    if(!docs.some(d=>d.id===policyId)){list.append(node("p","这份制度的发布状态已变化，请返回制度知识库查看。"));return;}
    doc.value=String(policyId);
  }
  list.append(labeled("待检查制度",doc),panel);
  let seq=0;
  async function scan(){
    const generation=++seq,id=doc.value,items=await govApi("conflicts/"+id);
    if(generation!==seq||pageVersion!==version)return;
    const pending=items.filter(i=>!i.review).length,blocked=items.filter(i=>i.review?.verdict==="确实冲突").length;
    const message=node("p",pending?"尚有 "+pending+" 项未确认，请逐项核对。":blocked?"有 "+blocked+" 项确实冲突，请先处理制度内容或适用范围。":"已完成检查，可以发布。");
    message.setAttribute("role","status");
    const publish=devButton("发布此制度",async()=>{
      try{const result=await api("policies/"+id+"/publish",{});await showPage("library","制度"+result.status);}
      catch(err){message.textContent=err.message;}
    });
    publish.disabled=Boolean(pending||blocked);
    const summary=node("div",undefined,"reviewSummary"),counts=node("div");
    counts.append(node("h3","待核对 "+pending+" 项"),message);summary.append(counts,publish);
    const queue=node("div",undefined,"reviewQueue"),history=fold("已核对条文（"+(items.length-pending)+"）");
    history.className="reviewHistory";
    const expanded=panel.querySelector(".reviewHistory")?.open&&panel.dataset.doc===id;
    history.open=Boolean(expanded);panel.dataset.doc=id;
    panel.replaceChildren(summary,queue);
    if(items.length>pending)panel.append(history);
    for(const i of items){
      const card=node("article",undefined,"clauseCard"),head=node("div",undefined,"clauseHead");
      head.append(node("h3",i.kind),action(i.review?"修改判断":"核对差异",()=>{
        const verdict=dropdown([["请选择判断",""],["确实冲突，需要处理","确实冲突"],["不冲突，只是情境不同","不冲突"]],i.review?.verdict||"");
        const reason=textField(i.review?.reason||"",true);verdict.required=reason.required=true;
        const form=formPanel("核对差异 · "+i.kind,[compareClauses(i),labeled("判断结果",verdict),labeled("判断理由",reason)],"保存确认",async()=>{
          await govApi("conflicts/"+id,{key:i.key,verdict:verdict.value,reason:reason.value});await scan();
        });
        form.classList.add("clauseDialog");
      }));
      card.append(head,compareClauses(i));
      if(i.review)card.append(node("p",i.review.verdict+" · "+i.review.actor+" · "+i.review.reason,"reviewOutcome"));
      (i.review?history:queue).append(card);
    }
  }
  doc.onchange=()=>scan().catch(e=>el("notice").textContent=e.message);await scan();
}
