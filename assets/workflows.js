const workflowPages={inbox:"消息与待办",receipts:"我的制度签收",campaigns:"制度更新与签收",gaps:"知识缺口诊断",traces:"Agent 执行轨迹",allTraces:"员工回答轨迹"};
const workflowTime=value=>value?leaveTime(value):"未记录";

async function readReceipt(id,refresh){
  const d=await api("service/receipts/"+id);
  const {dialog,body}=dialogPanel(d.title+" · "+d.version);
  body.append(node("small","签收表示已知悉此版本内容。"),node("pre",d.body,"snapshotText"));
  if(d.signed){body.append(badge("已签收 · "+workflowTime(d.signed)));return;}
  const confirm=svcAction("我已阅读并确认",async()=>{
    await api("service/receipts/"+id,{});dialog.close();await refresh();
  });
  body.append(confirm);
}

async function previewReceipt(doc,departments,refresh){
  const d=await api("service/publications/"+doc.id+"/preview");
  const changes=node("div",undefined,"policyDiff");
  changes.append(node("h3",d.before?d.before+" → "+d.version:"首次发布 · "+d.version));
  if(!d.changes.length)changes.append(node("p","正文无变化"));
  for(const line of d.changes){
    changes.append(node("strong",({replace:"修改",insert:"新增",delete:"删除"})[line.kind]));
    if(line.old.length)changes.append(node("pre",line.old.join("\n"),"diffRemoved"));
    if(line.new.length)changes.append(node("pre",line.new.join("\n"),"diffAdded"));
  }
  const request_id=crypto.randomUUID();
  const scope=dropdown(doc.scope==="全员"?["全员",...departments]:[doc.scope]);
  formPanel("发起签收 · "+doc.title,[changes,labeled("收件范围",scope),node("small","提交时固定正文和当前启用人员名单。")],"确认发起签收",async()=>{
    await api("service/publications/"+doc.id+"/launch",{request_id,scope:scope.value,revision:d.revision,previous:d.previous});await refresh();
  });
}

async function workflowPage(page,version){
  const listing=el("listing"),actions=el("actions"),refresh=()=>showPage(page),active=()=>version===pageVersion;
  if(page==="inbox"){
    const items=await api("service/inbox");if(!active())return;
    actions.append(svcAction("全部标为已读",async()=>{await api("service/inbox/read/all",{});await refresh();}));
    const open=async i=>{
      await api("service/inbox/read/"+i.key,{});await refresh();
      if(i.kind==="工单动态")return openTicket(i.target,false,refresh);
      if(i.kind==="制度签收")return readReceipt(i.target,refresh);
      const {dialog,body}=dialogPanel(i.title);
      body.append(badge(i.state),node("p",i.detail||"暂无补充说明"));
      if(i.kind==="入职任务"&&i.state!=="已完成")body.append(svcAction("确认完成任务",async()=>{
        await api("service/tasks/"+i.target+"/complete",{});dialog.close();await refresh();
      }));
    };
    listing.append(serviceTable(["事项","类型","时间","阅读状态","办理状态"],items.map(i=>[
      svcAction(i.title,()=>open(i)),i.kind,workflowTime(i.stamp),i.read?"已读":"未读",badge(i.state)]),"暂无消息或待办"));
  }else if(page==="receipts"){
    const items=await api("service/receipts");if(!active())return;
    listing.append(serviceTable(["制度","版本","发起时间","签收时间","操作"],items.map(i=>[
      i.title,i.version,workflowTime(i.stamp),i.signed?workflowTime(i.signed):"待签收",
      svcAction(i.signed?"查看已签版本":"阅读并签收",()=>readReceipt(i.id,refresh))]),"暂无需要签收的制度"));
  }else if(page==="campaigns"){
    const [docs,items]=await Promise.all([api("policies?manage=true"),api("service/campaigns")]);if(!active())return;
    listing.append(node("h2","签收活动"),serviceTable(["制度 / 版本","范围","签收进度","完成比例","明细"],items.map(i=>[
      i.title+" · "+i.version,i.scope,i.signed+" / "+i.total,Math.round(i.signed*100/i.total)+"%",
      svcAction("查看名单",async()=>{
        const people=await api("service/campaigns/"+i.id);
        dialogPanel(i.title+" · 签收名单").body.append(serviceTable(["员工","部门","签收时间"],people.map(p=>[
          p.name+" · "+p.account,p.department,p.signed?workflowTime(p.signed):"未签收"]),"暂无收件人"));
      })]),"尚未发起签收活动"),node("h2","已发布制度"),
      serviceTable(["制度","适用范围","版本","操作"],docs.items.filter(d=>d.status==="已发布").map(d=>[
        d.title,d.scope,d.version,svcAction("对比并发起签收",()=>previewReceipt(d,docs.departments,refresh))]),"暂无已发布制度"));
  }else if(page==="gaps"){
    const items=await api("service/gaps");if(!active())return;
    listing.append(node("p","按相近关键词归组。不同说法可能分到不同组，次数按问答记录去重。"),
      serviceTable(["代表问题","次数 / 最近时间","涉及部门","跟进人","状态","操作"],items.map(i=>[
        i.question,i.total+" · "+workflowTime(i.recent),i.departments,i.assignee||"待指派",badge(i.state),
        svcAction("跟进事项",async()=>{
          const handler=dropdown([["待指派",""],...(await api("service/gap-handlers")).map(p=>[p.name+" · "+p.department,p.id])],i.handler);
          const state=dropdown(["待处理","处理中","已补充知识","无需处理"],i.state),note=textField(i.note,true);
          const add=action(i.reviewed?"已加入评测集":"加入评测集",()=>{
            const q=textField(i.question,true),check=node("input");q.required=true;check.type="checkbox";check.required=true;
            formPanel("确认评测题目",[labeled("脱敏后的题目",q),labeled("我已确认移除个人敏感信息",check)],"加入评测集",async()=>{
              await api("service/gaps/"+i.id+"/evaluation",{question:q.value,confirmed:check.checked});add.disabled=true;add.textContent="已加入评测集";await refresh();
            });
          });
          add.type="button";add.disabled=!!i.reviewed;
          formPanel("跟进知识缺口",[node("p",i.question),labeled("跟进人",handler),labeled("状态",state),labeled("处理说明",note),add],"保存跟进",async()=>{
            await api("service/gaps/"+i.id,{handler:handler.value?Number(handler.value):null,state:state.value,note:note.value});await refresh();
          });
        })]),"暂无知识缺口"));
  }else{
    const query="?manage="+(page==="allTraces"),items=await api("service/traces"+query);if(!active())return;
    listing.append(serviceTable(["问题","提问人","时间","状态","操作"],items.map(i=>[
      i.question,i.name,workflowTime(i.asked_at),badge(i.state),svcAction("查看轨迹",async()=>{
        const d=await api("service/traces/"+i.id+query),{body}=dialogPanel(i.question);
        if(d.note)body.append(node("p",d.note));
        const line=node("ol",undefined,"timeline");
        for(const stage of d.steps){
          const li=node("li");li.append(node("strong",stage.label),badge(stage.status),node("small",stage.ms==null?"—":stage.ms+" 毫秒"),node("p",stage.note));
          for(const ref of stage.refs||[]){
            const part=fold(ref.title+" · "+ref.version+" · "+ref.position+(ref.changed?" · 当前切片已变化":""));
            if(ref.text)part.append(node("blockquote",ref.text));li.append(part);
          }
          line.append(li);
        }
        body.append(line);
      })]),"暂无问答记录"));
  }
}
