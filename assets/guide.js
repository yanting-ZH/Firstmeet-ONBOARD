"use strict";
const $=s=>document.getElementById(s), frame=$("frame");
function el(tag,text){const e=document.createElement(tag);if(text!=null)e.textContent=text;return e;}
function btn(label,fn){const b=el("button",label);b.onclick=fn;return b;}
const layers=["员工或管理页面","业务规则层","问答与核验层","数据与知识库","外部模型服务"];
const vocab={
 "检索增强回答":["回答前先找相关原文","从可见制度提取片段供回答引用","保留来源版本","只依据所给片段回答","相关不等于支持"],
 "提示词":["给模型的任务说明","约束输入、输出及证据要求","可版本化比较","给出结论及引用","文字无法替代权限检查"],
 "工具调用":["按任务读取结构化数据","余额按账号查询台账","先确定主体","仅查本人指定年度","模型不应估算余额"],
 "函数调用":["按约定参数调用程序","程序校验参数再执行","明确副作用","输入年度返回余额","调用不表示成功"],
 "向量表示":["文本的数值表示","按语义距离找候选","关注召回覆盖","返回相关原文标识","相似不是相同"],
 "文档切片":["可独立检索的原文片段","分段保留出处","勿切断适用条件","返回正文和位置","过短容易丢失例外"],
 "返回条数":["保留的候选数量","按排序截取前几项","比较遗漏和噪声","指定最大候选数","更多不一定更好"],
 "重排序":["调整候选先后","根据相关性重新排列","同时核对访问范围","按问题排列可见片段","排序不能授权访问"],
 "证据约束":["结论需要原文支持","核对引文与条件","缺证据时说明边界","逐条提供出处","引用存在不代表正确"],
 "上下文":["本次任务携带的资料","把问题及相关记录送入步骤","限制范围","只使用当前请求资料","不会自动知道所有历史"],
 "评测":["用固定题目比较输出","逐题核对预期","覆盖失败与拒答","返回逐题结果","离线分数不是线上收益"],
 "人工介入":["把问题交给经办人","咨询关联工单并跟进","保留交接信息","返回工单号和状态","转交不等于办结"],
 "提示词对比":["同题比较指令版本","固定输入观察不同输出","控制变量","按相同题目分别运行","单次差异不能推广"],
 "版本发布与回滚":["控制当前使用的配置","保存草稿、验证再切换","保留历史版本","验证通过后发布指定版本","回滚不是删除历史"],
 "业务接口":["页面与服务之间的约定","请求携带会话并校验权限","区分读写","返回状态及业务结果","按钮可见不代表有权限"]
};
const routes={员工:[
 ["打开小初","/assistant","01","读取本人历史咨询并展示话题入口","上下文","欢迎页、话题卡片和本人历史咨询"],
 ["输入问题","/assistant","0","编辑咨询草稿，发送前可以修改","提示词","尚未发送的问题草稿"],
 ["发送问题","/assistant","01234","提交问题，服务创建回答任务并执行意图判断、检索或工具查询","检索增强回答","本次咨询记录和等待核验的回答"],
 ["看回答与依据","/assistant","023","展开引用，核对制度版本、位置与适用条件","证据约束","可展开的制度出处与引文"],
 ["查看验证过程","/employee?page=traces","013","读取本人回答轨迹，检查实际执行或跳过的阶段","评测","按阶段列出的状态、记录与耗时"],
 ["转人工","/assistant","013","从回答创建关联工单，交给经办人处理","人工介入","与原咨询关联的工单编号"],
 ["查看我的年假","/employee?page=mine","013","按本人账号和年度读取变动记录并汇总余额","工具调用","本人年度余额和变动明细"]
]};
const captions=["是什么","如何工作","产品设计要点","接口或提示词描述","常见误区"];
let route="员工",index=0,free=false,operating=false,timer,phase=0,selected;
function fields(container,names,values){container.replaceChildren();names.forEach((s,i)=>container.append(el("h3",s),el("p",values[i])));}
function describe(s){
 selected=s;$("chainTitle").textContent="设计调用链";$("chain").className="";$("chain").replaceChildren();
 const order=Array.from(s[2],Number);
 layers.forEach((l,i)=>{const d=el("div",(order.includes(i)?(order.indexOf(i)+1)+" · ":"")+l);if(order.includes(i))d.className="on";$("chain").append(d);});
 $("chain").append(el("p","本步调用顺序："+order.map(i=>layers[i]).join(" → ")),el("small","这是设计调用链，不是实时执行记录。"));
 $("feature").textContent=s[0];const v=vocab[s[4]];
 fields($("detail"),["内部流程","业务行为","功能输出","功能描述","设计要点"],[order.map(i=>layers[i]).join(" → ")+"。"+s[3],s[3],s[5]||s[3],s[3]+"；"+v[3]+"。",v[2]+"。"+v[4]+"。"]);
 $("terms").replaceChildren(...[s[4],...Object.keys(vocab).filter(k=>k!==s[4])].map(k=>btn(k,()=>fields($("definition"),captions,vocab[k]))));$("definition").replaceChildren();
}
function pause(){clearInterval(timer);timer=null;}
function navigate(path){if(decodeURI(frame.dataset.path||"")!==decodeURI(path)){frame.dataset.path=path;frame.src=path;}$("external").href=path;}
function change(i){
 pause();index=Math.max(0,Math.min(routes[route].length-1,i));phase=0;
 const s=routes[route][index];$("step").value=index;$("page").value=s[1];navigate(s[1]);describe(s);$("status").textContent="";toolsPanel();
}
function routeMenu(){
 $("step").replaceChildren(...routes[route].map((s,i)=>new Option((i+1)+" · "+s[0],i)));change(0);
}
function initialize(){
 for(const key of Object.keys(routes))$("route").add(new Option(key+"路线",key));
 const pages=new Map(Object.values(routes).flat().map(s=>[s[1],s[1]==="/assistant"?"客服小初":s[0]]));for(const [path,label] of pages)$("page").add(new Option(label,path));
 routeMenu();
}
$("route").onchange=e=>{route=e.target.value;routeMenu();};$("step").onchange=e=>change(+e.target.value);
$("page").onchange=e=>{
 const path=e.target.value;
 const key=routes[route].some(s=>s[1]===path)?route:Object.keys(routes).find(k=>routes[k].some(s=>s[1]===path));
 route=key;$("route").value=key;
 $("step").replaceChildren(...routes[key].map((s,i)=>new Option((i+1)+" · "+s[0],i)));
 change(routes[key].findIndex(s=>s[1]===path));
};
$("prev").onclick=()=>change(index-1);$("next").onclick=()=>change(index+1);$("reset").onclick=()=>change(0);
$("play").onclick=()=>{pause();phase=0;const steps=Array.from(selected[2],Number);function tick(){$("status").textContent="教学讲解 "+(phase+1)+"/"+steps.length+" · "+layers[steps[phase]]+" · "+selected[3];if(++phase>=steps.length)pause();}timer=setInterval(tick,1500);tick();};
$("pause").onclick=pause;
function mode(value){operating=value;$("learn").setAttribute("aria-pressed",!value);$("operate").setAttribute("aria-pressed",value);try{frame.contentDocument.documentElement.classList.toggle("guideExplain",!value);}catch{}}
$("learn").onclick=()=>mode(false);$("operate").onclick=()=>mode(true);
$("free").onclick=()=>{free=!free;pause();mode(free);for(const id of ["route","step","prev","next","play","reset"])$(id).disabled=free;$("free").textContent=free?"恢复引导":"退出引导 · 自由探索";};
function exitGuide(){const back=new URLSearchParams(location.search).get("from");location.replace(back&&/^\/(?!\/)[a-z]*(\?[\w=&%-]*)?$/.test(back)?back:"/academy");}
$("exit").onclick=exitGuide;window.addEventListener("keydown",e=>{if(e.key==="Escape")exitGuide();});
