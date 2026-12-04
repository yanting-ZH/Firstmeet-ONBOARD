async function feishuPage(listing,version){
  const [settings,people]=await Promise.all([api("feishu"),peopleOptions()]);
  if(version!==pageVersion)return;
  listing.append(node("p","当前未与真实企业飞书联调，不含机器人消息通知。"));
  const appId=textField(settings.app),secret=textField();
  secret.type="password";secret.autocomplete="new-password";
  secret.placeholder=settings.app?"已保存，留空沿用原密钥":"App Secret";
  const panels=node("div",undefined,"hrQueues");
  const config=node("section"),bindings=node("section");
  const save=svcAction("保存应用配置",async()=>{
    await api("feishu",{app:appId.value.trim(),secret:secret.value});
    await showPage("feishu","应用配置已保存");
  });
  config.append(node("h2","企业自建应用"),labeled("App ID",appId),labeled("App Secret",secret),
    node("p","在飞书开放平台登记此回调地址"),node("code",settings.callback),save);
  const identity=textField(),employee=dropdown([["选择已有员工",""],...people.filter(p=>p[1])]);
  identity.placeholder="ou_…";
  const add=svcAction("绑定身份",async()=>{
    await api("feishu/bind",{identity:identity.value.trim(),employee:Number(employee.value)});
    await showPage("feishu","身份已绑定");
  });
  add.disabled=!settings.app;
  bindings.append(node("h2","员工身份绑定"),labeled("此应用下的飞书 Open ID",identity),labeled("员工账号",employee),add);
  panels.append(config,bindings);listing.append(panels,node("h2","已绑定账号"));
  listing.append(serviceTable(["员工","员工账号","飞书 Open ID","操作"],settings.bindings.map(b=>[
    b.name,b.account,b.identity,svcAction("解除绑定",async()=>{
      if(!confirm("解除 "+b.name+" 的飞书绑定并退出其飞书登录会话？"))return;
      await api("feishu/unbind",{employee:b.employee,identity:b.identity});await showPage("feishu","绑定已解除");
    })
  ]),"暂无已绑定账号"));
}
