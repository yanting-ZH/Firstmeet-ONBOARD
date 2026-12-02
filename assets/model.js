async function modelPage(version) {
  let saved=await api("model");
  if(version!==pageVersion)return;
  const layout=node("div",undefined,"modelLayout"),form=node("form",undefined,"modelForm");
  const info=node("section",undefined,"modelInfo"),state=node("p"),message=node("p");
  message.setAttribute("role","status");
  form.append(node("h2","对话模型连接"));
  function field(caption,type,value,attrs={}) {
    const label=node("label",caption),input=node("input");
    input.type=type;input.value=value;
    for(const [name,v] of Object.entries(attrs)) input.setAttribute(name,v);
    label.append(input);form.append(label);return input;
  }
  const endpoint=field("接口地址","url",saved.endpoint,{required:"",placeholder:"模型服务的基础地址或完整对话地址"});
  const model=field("模型名称","text",saved.model,{required:"",maxlength:"200"});
  const key=field("密钥","password","",{autocomplete:"new-password"});
  const temperature=field("回答随机度","number",saved.temperature,{min:"0",max:"1",step:"0.1",required:""});
  const length=field("单次回答最大长度","number",saved.max_tokens,{min:"512",max:"6000",step:"1",required:""});
  const save=node("button","保存配置","primary"),test=node("button","测试已保存连接");
  test.type="button";
  const buttons=node("div",undefined,"modelButtons");buttons.append(save,test);form.append(buttons,message);
  info.append(node("h3","连接状态"),state,node("strong","回答之前一定先验证"),
    node("p","密钥在服务端加密，不向浏览器回传。"),
    node("p","启用智能问答后，外部模型会收到员工的问题和相关制度片段；年假余额由系统直接读取，不交给模型计算。"));
  layout.append(form,info);el("listing").append(layout);
  function update(){
    key.required=!saved.version;
    key.placeholder=saved.version?"已加密保存，留空保留现有凭据":"填写模型服务密钥";
    state.textContent=saved.version?"配置版本 "+saved.version+" · "+(saved.verified?"连接已验证":"待验证"):"尚未保存配置，请先保存再测试。";
    test.disabled=false;
  }
  async function submit(testing){
    if ((!testing || !saved.version) && URL.canParse(endpoint.value) &&
        new URL(endpoint.value).hostname==="platform.deepseek.com") {
      message.textContent="这里填的是 DeepSeek 控制台地址。请将接口地址改为 https://api.deepseek.com，Flash 模型名填写 deepseek-flash，再保存配置。";
      endpoint.focus();
      return;
    }
    if(testing && !saved.version){
      message.textContent="请先点击「保存配置」，保存成功后再测试连接。";
      save.focus();
      return;
    }
    save.disabled=test.disabled=true;
    message.textContent=testing?"正在测试已保存的配置…":"正在保存…";
    try {
      if(testing){
        const result=await api("model/test",{});
        saved.verified=1;saved.version=result.version;
        message.textContent="连接成功，用时 "+result.milliseconds+" 毫秒，"+
          (result.tokens===null?"服务未返回用量":"消耗 "+result.tokens+" 个计算单位");
      }else{
        saved=await api("model",{endpoint:endpoint.value,model:model.value,key:key.value,
          temperature:Number(temperature.value),max_tokens:Number(length.value)});
        key.value="";message.textContent="配置已保存";
      }
    }catch(err){message.textContent=err.message;if(testing)saved.verified=0;}
    finally{save.disabled=false;update();}
  }
  form.onsubmit=e=>{e.preventDefault();submit(false);};
  test.onclick=()=>submit(true);
  update();
}
