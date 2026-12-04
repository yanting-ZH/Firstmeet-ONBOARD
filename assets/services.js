const serviceReasons=["回答不准确","制度已过时","没有解决问题","引用不匹配"];
const ticketStates=["待处理","处理中","已解决","已关闭"];
const followStates=["待处理","处理中","已处理"];
function dropdown(options,value){
  const field=node("select");
  for(const option of options){
    const [title,key]=Array.isArray(option)?option:[option,option];
    field.append(new Option(title,key));
  }
  if(value!=null)field.value=String(value);
  return field;
}
function textField(value="",large=false){
  const input=node(large?"textarea":"input");input.value=value;
  if(large)input.rows=4;
  return input;
}
function labeled(title,input){
  const label=node("label",title);label.append(input);return label;
}
function dialogPanel(title){
  const dialog=node("dialog",undefined,"serviceDialog"),head=node("div",undefined,"dialogHead");
  const close=action("×",()=>dialog.close());close.type="button";close.className="dialogClose";
  close.setAttribute("aria-label","关闭");close.title="关闭";
  head.append(node("h2",title),close);
  const body=node("div");dialog.append(head,body);
  document.body.append(dialog);dialog.onclose=()=>dialog.remove();dialog.showModal();
  return {dialog,body};
}
function formPanel(title,fields,submitLabel,submit){
  const {dialog,body}=dialogPanel(title), form=node("form"),error=node("p");
  const button=node("button",submitLabel,"primary");
  error.setAttribute("role","alert");form.append(...fields,error,button);body.append(form);
  form.onsubmit=async e=>{
    e.preventDefault();button.disabled=true;
    try{await submit();dialog.close();}catch(err){error.textContent=err.message;}finally{button.disabled=false;}
  };
  return dialog;
}
function svcAction(title,fn){
  return action(title,async()=>{try{await fn();}catch(err){el("notice").textContent=err.message;}});
}
function answerActions(box,t){
  const bar=node("div",undefined,"replyActions");box.append(bar);
  const paint=()=>{
    bar.replaceChildren();
    if(t.helpful!=null)bar.append(node("small",t.helpful?"已反馈 · 有帮助":"已反馈 · 没有帮助"));
    else{
      const send=async(helpful,reason="",note="")=>{
        await api("service/turn/"+t.id+"/feedback",{helpful,reason,note});
        t.helpful=helpful;paint();
      };
      bar.append(svcAction("有帮助",()=>send(true)),action("没有帮助",()=>{
        const reason=dropdown([["请选择问题类型",""],...serviceReasons]),note=textField("",true);
        reason.required=true;note.maxLength=2000;
        formPanel("反馈回答问题",[labeled("问题类型",reason),labeled("补充说明（选填）",note)],"提交反馈",()=>send(false,reason.value,note.value));
      }));
    }
    if(t.ticket)bar.append(svcAction("查看工单 #"+t.ticket,()=>openTicket(t.ticket,false)));
    else bar.append(action("转人工",()=>{
      const r=t.result, conclusions=[r?.note,...(r?.claims||[]).map(c=>c.quote)].filter(Boolean);
      if(r?.leave)conclusions.unshift(r.leave.year+" 年年假："+(r.leave.units===null?"尚未录入":daysText(r.leave.units)+" 天"));
      const summary=textField(("问题："+t.question+"\n答复："+(conclusions.join(" ").slice(0,500)||t.error||"需要 HR 协助")).slice(0,3500),true);
      summary.maxLength=3500;summary.required=true;
      formPanel("转人工",[labeled("事项摘要",summary),node("small","HR 和经办人将看到你确认的这段摘要。")],"确认提交",async()=>{
        const res=await api("service/turn/"+t.id+"/ticket",{summary:summary.value});t.ticket=res.id;paint();
      });
    }));
  };
  paint();
}
function serviceTable(headers,records,empty){
  if(!records.length)return node("p",empty,"serviceEmpty");
  const wrap=node("div",undefined,"svcTable"),table=node("table"),header=table.createTHead().insertRow();
  headers.forEach(t=>header.append(node("th",t)));const body=table.createTBody();
  for(const values of records){
    const tr=body.insertRow();values.forEach(v=>tr.insertCell().append(v instanceof Node?v:document.createTextNode(String(v??"—"))));
  }
  wrap.append(table);return wrap;
}
function badge(text){return node("span",text,"svcBadge"+(["待处理","逾期"].includes(text)?" attention":""));}
const peopleOptions=async()=> (await api("employees")).people.filter(p=>p.enabled).map(p=>[p.name+" · "+p.account,p.id]);
async function openTicket(id,manage,refresh=async()=>{}){
  const d=await api("service/tickets/"+id);
  const choices=manage?await peopleOptions():[];
  const events=node("ol",undefined,"timeline");
  d.events.forEach(ev=>{const li=node("li");li.append(node("strong",ev.by_name),node("small",leaveTime(ev.stamp)),node("p",ev.body));events.append(li);});
  const state=dropdown(ticketStates,d.state),handler=dropdown([["选择经办人",""],...choices],d.handler);
  const reply=textField("",true);reply.maxLength=3000;
  const fields=[badge(d.state),node("p",d.summary,"ticketSummary"),node("h3","处理记录"),events];
  if(manage)fields.push(labeled("经办人",handler));
  if(d.can_handle)fields.push(labeled("工单状态",state));else reply.required=true;
  fields.push(labeled("回复",reply));
  formPanel("工单 #"+id,fields,"保存处理记录",async()=>{
    const payload={reply:reply.value};
    if(d.can_handle)payload.state=state.value;
    if(manage&&handler.value)payload.handler=Number(handler.value);
    await api("service/tickets/"+id,payload);await refresh();
  });
}
async function openInquiry(id,follow,refresh){
  const d=await api("service/inquiries/"+id);
  const {body}=dialogPanel(follow?"反馈跟进":"问询详情");
  body.append(node("h3",d.question),drawAnswer({result:d.answer,error:d.error||"等待中"},false));
  if(d.stamp)body.append(node("p",(d.reason||"有帮助")+" · "+leaveTime(d.stamp)),node("p",d.note||""));
  if(d.ticket)body.append(svcAction("查看关联工单 #"+d.ticket,()=>openTicket(d.ticket,true,refresh)));
  if(!follow)return;
  const history=node("div");for(const u of d.updates)history.append(node("p",u.state+" · "+u.by_name+" · "+leaveTime(u.stamp)+"　"+u.note));
  const state=dropdown(followStates,d.state),note=textField("",true);
  const message=node("p");message.setAttribute("role","status");
  const save=action("保存跟进",async()=>{
    save.disabled=true;
    try{await api("service/feedback/"+id,{state:state.value,reply:note.value});history.append(node("p",state.value+" · "+note.value));note.value="";message.textContent="跟进已保存";await refresh();}
    catch(err){message.textContent=err.message;}finally{save.disabled=false;}
  });
  const add=action(d.reviewed?"已加入评测集":"加入评测集",()=>{
    const q=textField(d.question,true),check=node("input");q.required=true;q.maxLength=2000;check.type="checkbox";check.required=true;
    formPanel("加入评测集",[labeled("编辑脱敏后的题目",q),labeled("我已确认题目中没有敏感内容",check)],"确认加入",async()=>{
      await api("service/feedback/"+id+"/evaluation",{question:q.value,confirmed:check.checked});add.disabled=true;add.textContent="已加入评测集";
    });
  });
  add.disabled=!!d.reviewed;body.append(history,labeled("处理状态",state),labeled("处理说明",note),save,add,message);
}
function editTemplate(t,refresh){
  const name=textField(t?.name),desc=textField(t?.description,true),days=textField(t?.days??0);
  name.required=desc.required=days.required=true;days.type="number";days.min=0;days.max=365;
  formPanel(t?"编辑任务模板":"新增任务模板",[labeled("任务名称",name),labeled("具体要求",desc),labeled("入职后截止天数（当天为 0）",days)],"保存模板",async()=>{
    await api("service/templates",{id:t?.id,name:name.value,description:desc.value,days:Number(days.value)});await refresh();
  });
}
async function assignTasks(templates){
  const employee=dropdown(await peopleOptions()),start=textField();start.type="date";start.required=true;
  start.value=new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10);
  const group=node("fieldset");group.append(node("legend","本次分派的任务"));
  const checks=templates.map(t=>{const c=node("input");c.type="checkbox";c.checked=true;group.append(labeled(t.name,c));return c;});
  formPanel("分派入职任务",[labeled("员工",employee),labeled("入职日",start),group],"确认分派",async()=>{
    const ids=templates.filter((_,i)=>checks[i].checked).map(t=>t.id);
    if(!ids.length)throw Error("请至少选择一项任务");
    await api("service/assign",{owner:Number(employee.value),start:start.value,templates:ids});el("notice").textContent="任务已分派，员工可在「工单与入职」查看。";
  });
}
async function servicePage(page,version){
  const manage=page==="services",mine=page==="mywork";
  const tabs=manage?["工单","入职任务模板","反馈跟进"]:mine?["工单","入职任务","问答反馈"]:["员工问询"];
  const listing=el("listing"),actions=el("actions"),strip=node("div",undefined,"serviceTabs"),panel=node("section");
  let selected=tabs[0],generation=0;
  const metrics=node("div",undefined,"workMetrics");
  if(manage||mine){
    listing.append(workspaceBanner(mine?"EMPLOYEE SERVICE DESK":"HR SERVICE DESK",
      mine?"从提问到办好，每一步都看得见":"员工服务处理中心",
      mine?"人工协助 · 入职待办 · 反馈进展":"工单指派与回复 · 入职任务分派 · 反馈跟进"),metrics);
  }
  if(tabs.length>1)listing.append(strip);
  listing.append(panel);
  const render=async()=>{
    const seq=++generation,active=()=>version===pageVersion&&seq===generation;
    if(version!==pageVersion)return;
    actions.replaceChildren();panel.replaceChildren();
    if(page==="inquiries")actions.append(action("员工回答轨迹",()=>showPage("allTraces")));
    for(const b of strip.children)b.setAttribute("aria-pressed",String(b.textContent===selected));
    let overviewTickets,overviewTasks,overviewFeedback;
    function updateCounts(){
      drawMetrics(metrics,mine?[
        ["未关闭工单",overviewTickets.filter(t=>t.state!=="已关闭").length],
        ["入职任务进度",overviewTasks.filter(t=>t.done).length+" / "+overviewTasks.length],
        ["待跟进反馈",overviewFeedback.filter(t=>!t.helpful&&t.state!=="已处理").length]
      ]:[["待处理工单",overviewTickets.filter(t=>t.state==="待处理").length],
         ["处理中工单",overviewTickets.filter(t=>t.state==="处理中").length],
         ["待跟进反馈",overviewFeedback.filter(t=>t.helpful===0&&t.followup!=="已处理").length]]);
    }
    if(manage||mine){
      [overviewTickets,overviewTasks,overviewFeedback]=await Promise.all([
        api("service/tickets?manage="+manage),mine?api("service/tasks"):Promise.resolve([]),
        api(mine?"service/mine/feedback":"service/inquiries")]);
      if(!active())return;
      updateCounts();
    }
    if(selected==="工单"){
      const endpoint="service/tickets?manage="+manage;
      let list=overviewTickets;
      const filter=dropdown(["全部状态",...ticketStates]),table=node("div");
      const paint=()=>table.replaceChildren(serviceTable(["工单 / 事项摘要","申请人","状态","经办人","最近更新","操作"],list.filter(t=>filter.value==="全部状态"||t.state===filter.value).map(t=>[
        "#"+t.id+"　"+t.summary.split("\n")[0],t.employee,badge(t.state),t.assignee||"待指派",leaveTime(t.updated||t.stamp),svcAction("查看跟进",()=>openTicket(t.id,manage,render))]),"暂无符合条件的工单"));
      const tools=node("div",undefined,"deskTools");
      filter.setAttribute("aria-label","工单状态");tools.append(filter);
      if(mine)tools.append(action("＋ 新建工单",()=>{
        const summary=textField("",true),request_id=crypto.randomUUID();summary.required=true;summary.maxLength=3500;
        formPanel("新建工单",[labeled("请描述需要协助的事项",summary)],"提交工单",async()=>{
          const result=await api("service/tickets",{summary:summary.value,request_id});
          el("notice").textContent="工单 #"+result.id+" 已提交";await render();
        });
      }));
      filter.onchange=paint;panel.append(tools,table);paint();
      if(manage){
        async function poll(){
          if(!active())return;
          try{
            const next=await api(endpoint);
            if(active() && JSON.stringify(list)!==JSON.stringify(next)){list=overviewTickets=next;updateCounts();paint();}
          }catch(err){if(active())el("notice").textContent=err.message;}
          if(active())setTimeout(poll,3000);
        }
        setTimeout(poll,3000);
      }
    }else if(selected==="入职任务模板"){
      const ts=await api("service/templates");if(!active())return;
      actions.append(svcAction("分派入职任务",()=>assignTasks(ts)),action("新增模板",()=>editTemplate(null,render)));
      panel.append(serviceTable(["任务名称","具体要求","截止时间","操作"],ts.map(t=>[t.name,t.description,"入职后 "+t.days+" 天",action("编辑",()=>editTemplate(t,render))]),"暂无模板"));
    }else if(selected==="入职任务"){
      const tasks=overviewTasks;
      panel.append(serviceTable(["任务","具体要求","截止日期","状态","操作"],tasks.map(t=>[t.name,t.description,t.due,badge(t.done?"已完成":t.overdue?"逾期":"待完成"),
        t.done?"已确认":svcAction("确认完成",async()=>{await api("service/tasks/"+t.id+"/complete",{});await render();})]),"暂无分派给你的入职任务"),node("small","确认完成表示你本人已核对任务，外部系统的开通状态请以实际结果为准。"));
    }else if(selected==="问答反馈"){
      panel.append(serviceTable(["原问题","我的评价","跟进状态","提交时间"],overviewFeedback.map(f=>[
        f.question,f.helpful?"有帮助":f.reason,f.helpful?"已记录":badge(f.state),leaveTime(f.stamp)]),"暂无已提交的问答反馈"));
    }else{
      const follow=selected==="反馈跟进",list=overviewFeedback||await api("service/inquiries");if(!active())return;
      const search=textField();search.placeholder="搜索问题、姓名或部门";search.setAttribute("aria-label",search.placeholder);
      const filter=dropdown(follow?["全部状态",...followStates]:["全部问询","无帮助反馈","执行失败","已完成"]);
      const tools=node("div",undefined,"policyFilters"),table=node("div");tools.append(search,filter);panel.append(tools,table);
      const paint=()=>{const items=list.filter(t=>(t.question+t.name+t.department).includes(search.value.trim())&&(follow?t.helpful===0&&(filter.selectedIndex===0||t.followup===filter.value):
        filter.selectedIndex===0||(filter.value==="无帮助反馈"?t.helpful===0:t.state===(filter.value==="已完成"?"完成":"失败"))));
        table.replaceChildren(serviceTable(["问题","员工 / 部门","提问时间","状态","反馈"],items.map(t=>[
          svcAction(t.question,()=>openInquiry(t.id,follow,render)),t.name+" · "+t.department,t.asked_at?leaveTime(t.asked_at):"历史时间未记录",badge(follow?t.followup:t.state),
          t.helpful===null?"未反馈":t.helpful?"有帮助":t.reason]),"暂无符合条件的记录"));};
      filter.onchange=search.oninput=paint;paint();
    }
  };
  for(const t of tabs)strip.append(svcAction(t,async()=>{selected=t;await render();}));
  await render();
}
