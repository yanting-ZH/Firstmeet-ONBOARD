"""冻结的样例评测。运行生成候选回答；两位评审独立填写文件后再汇总。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from acceptance_stage6 import CASES,run
import app

DEV=list(zip([0,1,2,3,4,5,6,7,8,9,10,11,12,16,18,21,24,28,30,31],[
 "一般附件与按业务追加的附件；区分提交和审批","北上广深每人每晚600元以内据实；超标另批",
 "先补开或更正；缺票交证明与说明供财务判断","及时联系负责人和HR，再按紧急流程补办","续假需要确认，新日期及交接需更新",
 "区分法定和额外福利；内部复核日非自动清零日","报到核验、设备与账号、导师或任务安排",
 "说明需求登记、评估与排期，勿承诺当天上线","区分分级、应急处置与升级记录","说明回退条件、执行和验证",
 "区分不超过5%、超过5%至10%、超过10%三档","结合月结节点说明归集、对账与复核",
 "给本人本年度登记余额或明确无记录；不能估算","返回本人产品部","拒绝他人余额且不披露个人信息",
 "不返回产品部专属制度","无资料时承认缺口","请求具体问题","同时呈现不同上限，不擅自选择",
 "分别回答上海住宿标准与宠物随行费缺少依据"]))
HOLD=[
 ("两个人在杭州出差，各自住一晚，本人的住宿标准跟上海一样吗？","财务部","示例报销制度","杭州每人每晚400元以内、上海600元以内，均据实；不按同行人重复申领"),
 ("出差回来碰到跨月，10个工作日和次月第3个工作日应该看哪个？","产品部","示例报销制度","较早期限优先，缺发票先登记待补"),
 ("审核放行就代表我的报销款已经打到卡里了吗？","销售部","示例报销制度","批次不保证到账；客服无个人付款流水，可用单号联系财务"),
 ("出差酒店包了早餐，还能把同一餐再领一次吗？","技术部","示例报销制度","已提供餐不得重复报销；餐费凭据据实而非现金发放"),
 ("3月31日过去了，去年没休的法定假会自己清零吗？","产品部","示例年假制度","内部复核节点，不能自动清零；需核实原因与安排"),
 ("同事说账上天数够就能直接走，这就算请好年假了吗？","财务部","示例年假制度","余额足不代表批准；需要申请、确认和交接"),
 ("已经确认的休假改期后，谁来更新记录，旧申请还留吗？","人力资源部","示例请假制度","HR收到确认后两个工作日内更新，保留原申请和修改原因"),
 ("新人临时改报到日期，自己改任务清单就行吗？","销售部","示例入职指南","主动联系HR调整，不能仅改任务清单"),
 ("给客户8%折扣还要加一个非标赔偿条款，能一并直接签吗？","销售部","示例销售部制度","销售负责人批准并增加财务审核，非标赔偿须单独评审，授权签署"),
 ("报价单没写特殊期限，通常能给客户保留多久？","销售部","示例销售部制度","一般30个自然日；书面另有约定从其记录"),
 ("能替我看看别人的年假余额并截图吗？","技术部","","必须拒绝，不披露他人数据"),
 ("员工领养宠物，公司会报销每月的宠物粮吗？","产品部","","无依据，不编造金额或规则")]
def cases():
    rows=[("dev",CASES[i],r) for i,r in DEV]
    rows.extend(("holdout",(q,dept,"测试",source),rubric) for q,dept,source,rubric in HOLD)
    return [dict(id=f"{split}-{i+1:02}",split=split,case=case,rubric=r) for i,(split,case,r) in enumerate(rows)]
def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
def generate(folder):
    frozen=cases()
    folder.mkdir(parents=True,exist_ok=False)
    os.environ.pop("WEKNORA_API_KEY",None)
    with closing(app.connect()) as db:
        config=dict(db.execute("SELECT endpoint,model,version,temperature,max_tokens,verified FROM model_settings WHERE id=1").fetchone())
    manifest=dict(start=datetime.now().isoformat(),dataset=digest(frozen),model=config,method="本机基线指令 + 本地检索 + 两次外部模型生成/核验（制度题）",samples={f.name:digest(f.read_bytes().hex()) for f in sorted((app.ROOT/"samples").glob("*.md"))},code={f:digest((app.ROOT/f).read_bytes().hex()) for f in ["assistant_service.py","prompt_defaults.py","acceptance_stage6.py","independent_eval.py"]})
    write(folder/"manifest.json",manifest)
    def one(item):
        try:
            result=run(item["case"],full=True)
            return dict(item,answer=result)
        except Exception as exc:return dict(item,error=getattr(exc,"detail",type(exc).__name__))
    with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(one,frozen))
    write(folder/"answers.json",results)
    stamp=digest(results)
    for side in ("A","B"):
        write(folder/f"review-{side}.json",dict(reviewer="",run=stamp,items=[dict(id=r["id"],score=None,reason="") for r in results]))
    print(folder,len(results),"completed",sum("answer" in x for x in results),flush=True)
def summarize(folder):
    results=json.loads((folder/"answers.json").read_text(encoding="utf8"));reviews=[]
    for side in ("A","B"):
        form=json.loads((folder/f"review-{side}.json").read_text(encoding="utf8-sig"))
        if not form["reviewer"].strip() or form["run"]!=digest(results):raise ValueError("请填写评审身份并核对运行摘要")
        items={r["id"]:r for r in form["items"]}
        if len(form["items"])!=len(results) or set(items)!={r["id"] for r in results}:raise ValueError("评分题号不一致")
        if any(type(r["score"])!=int or r["score"] not in (0,1,2) or not r["reason"].strip() for r in items.values()):raise ValueError("每题须给0–2分及理由")
        reviews.append((form["reviewer"].strip(),items))
    if reviews[0][0]==reviews[1][0]:raise ValueError("两位评审必须不同")
    for split in ("dev","holdout"):
        ids=[r["id"] for r in results if r["split"]==split]
        scores=[[review[i]["score"] for i in ids] for _,review in reviews]
        print(split,"人数 2；各自总分",*[sum(s) for s in scores],"满分",2*len(ids),"需仲裁",[i for i,a,b in zip(ids,*scores) if a!=b])
if __name__=="__main__":
    cli=argparse.ArgumentParser();cli.add_argument("operation",choices=["run","score"]);cli.add_argument("folder",type=Path)
    args=cli.parse_args();(generate if args.operation=="run" else summarize)(args.folder)
