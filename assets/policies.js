let policyTimer, policyEdit, policyOptions;

async function policyPage(page, version) {
  const manage = page === "library";
  const endpoint = "policies?manage=" + manage;
  const data = await api(endpoint);
  if (version !== pageVersion) return;
  policyOptions = data;
  const listing = el("listing");
  if (!manage) {
    const hero = node("section", undefined, "policyHero");
    hero.append(node("h2","每一项制度，都有清晰的依据"),node("p",directoryUser.department+" · 可查看全员及本部门的有效制度"));
    listing.append(hero);
  }
  const filters=node("div",undefined,"policyFilters"), cards=node("div",undefined,manage?"policyTableWrap":"groups");
  const search=node("input"); search.placeholder="按制度名称搜索";search.setAttribute("aria-label","制度名称");
  function select(label,values) {
    const field=node("select"); field.setAttribute("aria-label",label);
    field.append(new Option(label,""), ...values.map(v=>new Option(v,v)));
    return field;
  }
  const category=select("全部分类",data.categories), dept=select("全部范围",["全员",...data.departments]);
  let status="", items=data.items;
  const tabs=node("div",undefined,"policyFilters");
  if (manage) {
    for (const label of ["全部","已发布","待发布","失败","已下架","已替代","待生效"]) {
      const button=action(label,()=>{status=label==="全部"?"":label;paint();});
      tabs.append(button);
    }
    tabs.classList.add("policyTabs");
    const toolbar=node("div",undefined,"policyToolbar");
    const upload=action("上传制度",()=>policyForm(null));upload.className="primary";
    toolbar.append(tabs,upload);listing.append(toolbar);
  }
  filters.append(search,category);
  if (manage) filters.append(dept);
  listing.append(filters,cards);
  const note=node("small");listing.append(note);
  const pending=new Set(),feedback=new Map();
  async function publish(p){
    if(pending.has(p.id))return;
    pending.add(p.id);feedback.delete(p.id);paint();
    try{
      const published=await api("policies/"+p.id+"/publish",{});
      if(version!==pageVersion)return;
      feedback.set(p.id,{message:published.status});
      el("notice").textContent=p.title+" "+published.status;
      await refresh();
    }catch(err){
      if(version!==pageVersion)return;
      if(err.policyAction==="review-conflicts"){
        const {dialog,body}=dialogPanel("发布前需要核对制度");
        const go=action("去处理",()=>{dialog.close();showPage("conflicts","",p.id);});go.className="primary";
        const choices=node("div",undefined,"reviewChoices");
        choices.append(action("稍后处理",()=>dialog.close()),go);
        body.append(node("strong",p.title+" · "+p.version),node("p",err.message),choices);
      }else feedback.set(p.id,{message:err.message});
    }finally{
      pending.delete(p.id);
      if(version===pageVersion)paint();
    }
  }
  const run = async (p,op)=>{
    try {
      await api("policies/"+p.id+"/"+op,{});
      await refresh();
    } catch(err){el("notice").textContent=err.message;}
  };
  function paint() {
    for (const b of tabs.children) b.setAttribute("aria-pressed",String(b.textContent===(status||"全部")));
    cards.replaceChildren();
    const shown=items.filter(p=>p.title.includes(search.value.trim()) && (!category.value||p.category===category.value) &&
      (!manage||!dept.value||dept.value===p.scope) && (!status||p.status===status));
    if (manage && shown.length) {
      const table=node("table",undefined,"policyTable"), header=table.createTHead().insertRow();
      ["制度名称 / 分类","适用范围","版本 / 生效日期","状态","操作"].forEach(h=>header.append(node("th",h)));
      const body=table.createTBody();
      for (const p of shown) {
        const row=body.insertRow(), name=row.insertCell();
        const detail=action(p.title,()=>policyDetail(p.id,true));
        detail.className="policyTitle";name.append(detail,node("small",p.category));
        row.insertCell().textContent=p.scope;
        const version=row.insertCell();version.append(node("span",p.version),node("small",p.effective));
        const state=row.insertCell();state.append(node("span",p.status,"policyStatus"));
        if(p.error)state.append(node("small",p.error,"invalid"));
        const controls=row.insertCell();
        if(p.status!=="已替代")controls.append(action("编辑",()=>policyForm(p)));
        if (["待发布","已下架"].includes(p.status)){
          const button=action(pending.has(p.id)?"发布中…":"发布",()=>publish(p));
          button.disabled=pending.has(p.id);controls.append(button);
        }
        const result=feedback.get(p.id);
        if(result){
          const message=node("div",result.message,"publishFeedback");message.setAttribute("role","status");
          controls.append(message);
        }
        if (["已发布","待生效"].includes(p.status)) controls.append(action("下架",()=>run(p,"withdraw")));
        if (p.status==="失败") controls.append(action("重试",()=>run(p,"retry")));
      }
      cards.append(table);
    } else if (!manage) {
      for (const p of shown) {
        const card=node("section",undefined,"policyCard");
        card.append(node("small","▤　"+(p.scope==="全员"?"全员可见":p.scope+"专属")+" · "+p.category),
          node("h3",p.title),node("p","版本 "+p.version+" · "+p.effective+" 生效"),
          action("查看制度正文",()=>policyDetail(p.id,false)));
        cards.append(card);
      }
    }
    if (!shown.length) cards.append(node("p","没有符合条件的制度，可调整筛选条件后再试。"));
    note.textContent=manage?"仅已发布、生效且适用员工部门的制度可用于回答。扫描件 PDF 需要先做文字识别。":
      (shown.some(p=>p.title.includes("示例"))?"示例制度仅用于演示，正式使用前由管理员替换。":"");
  }
  async function refresh(){
    clearTimeout(policyTimer);
    if (version!==pageVersion) return;
    const latest=await api(endpoint);
    if (version!==pageVersion) return;
    if (JSON.stringify(items)!==JSON.stringify(latest.items)) {items=latest.items;paint();}
    schedule();
  }
  function schedule(){
    if(manage) policyTimer=setTimeout(()=>refresh().catch(err=>{
      if(version===pageVersion){el("notice").textContent=err.message;schedule();}
    }),3500);
  }
  filters.oninput=paint;
  paint();schedule();
}

function policyForm(policy) {
  policyEdit=policy;
  openForm("policyDialog");
  const f=el("policyForm").elements;
  el("policyFormTitle").textContent=policy?"编辑制度信息":"上传制度";
  el("fileLabel").hidden=!!policy;f.file.required=!policy;
  f.category.replaceChildren(...policyOptions.categories.map(s=>new Option(s,s)));
  f.scope.replaceChildren(...["全员",...policyOptions.departments].map(s=>new Option(s,s)));
  for (const key of ["title","category","scope","version","effective","expires"]) {
    if(policy) f[key].value=policy[key]||"";
  }
  if(!policy){f.version.value="1.0";f.effective.valueAsDate=new Date();}
  f.file.onchange=()=>{if(!f.title.value && f.file.files[0]) f.title.value=f.file.files[0].name.replace(/\.[^.]+$/,"");};
}

onSave("policyForm",async form=>{
  const f=form.elements, payload={};
  for(const key of ["title","category","scope","version","effective","expires"])payload[key]=f[key].value||null;
  if(policyEdit) await api("policies/"+policyEdit.id+"/metadata",payload);
  else{
    const file=f.file.files[0];
    if(file.size>10*1024*1024)throw Error("请选择 10 MB 以内的文件");
    const url=await new Promise((resolve,reject)=>{
      const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error("文件读取失败"));reader.readAsDataURL(file);
    });
    await api("policies",{...payload,filename:file.name,content:url.split(",")[1]});
  }
  el("policyDialog").close();await showPage("library",policyEdit?"制度信息已保存":"制度已进入解析队列");
});
async function policyDetail(uid,manage){
  try{
    const p=await api("policies/"+uid+"?manage="+manage);
    el("policyPreviewTitle").textContent=p.title;
    el("policyPreviewMeta").textContent=p.scope+" · "+p.category+" · 版本 "+p.version+" · "+p.effective+" 生效";
    if(p.replaced_by)el("policyPreviewMeta").textContent+=" · 已由制度 #"+p.replaced_by+" 替代";
    if(p.source_version && p.source_version!==p.version)el("policyPreviewMeta").textContent+=" · 原件标注版本 "+p.source_version+"（与登记版本不同）";
    el("policyDownload").href="/api/policies/"+uid+"/download?manage="+manage;
    el("policyBody").textContent=p.body||p.error||"正在处理，请稍后重新查看。";
    el("policyDetail").showModal();
    el("policyArticle").scrollTop=0;
  }catch(err){el("notice").textContent=err.message;}
}
