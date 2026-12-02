let adjustmentKey, balancePayload;
const daysText = value => String(value / 100);
const leaveTime = stamp => new Date(stamp).toLocaleString("zh-CN",{hour12:false});

async function leavePage(page,version) {
  const manage=page==="ledger";
  const data=await api("leave?manage="+manage);
  if(version!==pageVersion) return;
  const listing=el("listing");
  if(manage) {
    el("actions").append(action("调整年假",()=>{
      openForm("adjustDialog");
      const f=el("adjustForm").elements;
      f.employee.replaceChildren(...data.people.map(p=>new Option(p.name+" · "+p.account,p.id)));
      f.year.value=String(new Date().getFullYear());
      adjustmentKey=crypto.randomUUID();
    }),action("导入余额",()=>{openForm("balanceDialog");clearBalancePreview();}));
  }
  if(data.rows.length) {
    const table=node("table");
    const header=table.createTHead().insertRow();
    ["员工","年度","剩余年假（天）","最后更新时间","变更记录"].forEach(h=>header.append(node("th",h)));
    const body=table.createTBody();
    for(const r of data.rows) {
      const row=body.insertRow(),identity=row.insertCell();
      identity.append(node("strong",r.name),node("small",r.account));
      for(const value of [r.year,daysText(r.units),leaveTime(r.stamp)])row.insertCell().textContent=value;
      row.insertCell().append(action("查看 "+r.entries+" 条流水",async()=>{
        try{
          const history=await api("leave/history/"+r.employee+"/"+r.year);
          el("flowTitle").textContent=r.name+" · "+r.year+" 年流水";
          el("flowList").replaceChildren(...history.map(h=>{
            const entry=node("section",undefined,"flowEntry");
            entry.append(node("strong",(h.units>0?"+":"")+daysText(h.units)+" 天"),node("p",h.reason),node("small",leaveTime(h.stamp)));
            return entry;
          }));
          el("flowDialog").showModal();
        }catch(err){el("notice").textContent=err.message;}
      }));
    }
    listing.append(table);
  } else listing.append(node("p",manage?"尚无年假流水，可调整年假或导入余额。":"请联系 HR 录入你的年假数据；没有记录不代表余额为零"));
  listing.append(node("small",manage?"余额由 HR 维护；导入余额会生成对账调整流水，历史变动始终保留。":"余额由 HR 维护。"));
}
onSave("adjustForm",async form=>{
  const f=form.elements;
  await api("leave/adjust",{employee:Number(f.employee.value),year:f.year.value,days:f.days.value,reason:f.reason.value,request_id:adjustmentKey});
  el("adjustDialog").close();await showPage("ledger","调整已保存");
});
function clearBalancePreview(){
  balancePayload=null;
  el("balancePreview").replaceChildren();
  el("balanceForm").querySelector(".primary").textContent="预览与校验";
}
document.getElementById("balanceForm").oninput=clearBalancePreview;
onSave("balanceForm",async form=>{
  if(balancePayload){
    const payload=balancePayload;
    clearBalancePreview();
    const result=await api("leave/import/confirm",payload);
    const skipped=result.rows.filter(r=>r.error).length;
    el("balanceDialog").close();
    await showPage("ledger","已核对 "+(result.rows.length-skipped)+" 行，跳过 "+skipped+" 行");
    return;
  }
  const file=form.elements.file.files[0];
  if(file.size>2000000)throw Error("文件过大，请拆分后导入");
  const bytes=await file.arrayBuffer();
  let text;
  try{text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);}
  catch{text=new TextDecoder("gb18030").decode(bytes);}
  const result=await api("leave/import/preview",{text});
  el("balancePreview").replaceChildren(...result.rows.map(r=>{
    const line=node("p","第 "+r.line+" 行 · "+r.account+" · "+(r.error ||
      r.year+" 年："+(r.old===null?"未录入":daysText(r.old)+" 天")+" → "+daysText(r.target)+" 天"),r.error?"invalid":"");
    return line;
  }));
  if(result.rows.some(r=>!r.error)){
    balancePayload={text,snapshot:result.snapshot};
    form.querySelector(".primary").textContent="确认导入";
  }
});
