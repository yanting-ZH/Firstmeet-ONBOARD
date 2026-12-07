"""Permission-scoped retrieval and evidence-checked employee answers."""
from collections import Counter
from datetime import date
import json
import math
import re
import time

from fastapi import HTTPException

from prompt_defaults import DEFAULTS
import model_api
from policy_api import visibility

CONCEPTS = ("报销 报账 费用 票据 发票", "材料 凭证 附件 证明", "跨年 结转 明年 下一年 延期",
            "申请 办理 提交 流程 手续", "标准 上限 限额 额度", "差旅 出差 酒店 住宿",
            "年假 带薪年休假 年休假", "入职 报到 新员工", "故障 事故 应急", "回滚 回退",
            "折扣 优惠 报价", "权限 授权 开通", "续假 延长假期", "发版 发布 上线",
            "对账 核对 复核", "交接 移交", "审批 批准 审核")
CONCEPTS = [group.split() for group in CONCEPTS]


def tokens(s):
    return {w[i:i+2] for w in re.findall(r"[\w]+",s.lower()) for i in range(max(1,len(w)-1))}


def visible(db,actor):
    rule,args=visibility(actor,False)
    return db.execute(f"SELECT id,title,version,body FROM policies WHERE {rule}",args).fetchall()


def retrieve(db,actor,question):
    docs=visible(db,actor)
    passages=[]
    for doc in docs:
        section=""
        for line,raw in enumerate(doc["body"].splitlines(),1):
            text=raw.strip()
            if text.startswith("#"):
                section=text.strip("# ");continue
            if not text or text.startswith(("- ","> ")):continue
            for offset in range(0,len(text),900):
                part=text[offset:offset+900]
                passages.append(dict(policy=doc["id"],title=doc["title"],version=doc["version"],
                                     position=f"{section} · 第 {line} 行",text=part))
    q=tokens(question)
    vectors=[tokens(p["title"]+" "+p["position"]+" "+p["text"]) for p in passages]
    df=Counter(w for v in vectors for w in v)
    topics=[words for words in CONCEPTS if any(w in question for w in words)]
    scores=[]
    for p,v in zip(passages,vectors):
        lexical=sum(math.log(1+(len(passages)+1)/(df[w]+1)) for w in q&v)
        concepts=sum(any(w in p["text"] for w in words) for words in topics)
        scores.append(lexical+concepts*1.8)
    from weknora_search import boost
    boost(db,question,docs,passages,scores)
    return [passages[i] for i in sorted(range(len(scores)),key=scores.__getitem__,reverse=True)[:9] if scores[i]>0]


def model_json(settings,instruction,data,protocol=DEFAULTS["protocol"],observe=None):
    if not settings or not settings["verified"]:
        raise HTTPException(400,"请联系系统管理员验证模型连接")
    result=model_api.completion(settings,[{"role":"system","content":instruction+" "+protocol},
        {"role":"user","content":json.dumps(data,ensure_ascii=False)}],structured=True)
    if observe:observe(result.get("model") or settings["model"])
    return json.loads(result["answer"])


class ExecutionTrace:
    labels = ("理解意图","查找制度原文","生成回答","规则核验","语义核验","最终状态")

    def __init__(self):
        self.steps = [dict(label=label,status="未执行",ms=None,note="此路径未执行该步骤") for label in self.labels]
        self.active = None

    def begin(self,index):
        self.active = index
        self.started = time.monotonic()

    def end(self,status,note,**details):
        if self.active is not None:
            self.steps[self.active].update(status=status,note=note,ms=round((time.monotonic()-self.started)*1000),**details)
            self.active = None


def policy_answer(db,actor,q,trace=None,experiment=None):
    trace=trace or ExecutionTrace()
    trace.begin(1)
    refs=experiment.references() if experiment else retrieve(db,actor,q)
    from weknora_search import retrieval_mode
    trace.end("通过" if refs else "未通过",f"{retrieval_mode.get()}；检索到 {len(refs)} 个可见原文片段",refs=refs)
    out={"status":"依据不足","claims":[],"checks":[],"note":"没找到能回答该问题的制度依据。"}
    if not refs:return out
    trace.begin(2)
    settings=experiment.settings if experiment else db.execute("SELECT * FROM model_settings WHERE id=1").fetchone()
    evidence=[dict(i=i,title=r["title"],location=r["position"],text=r["text"]) for i,r in enumerate(refs)]
    if getattr(experiment,"demo_excerpt",False):
        trace.end("未调用","离线演示只展示候选原文")
        examples=[{**r,"quote":r["text"]} for r in refs[:2]]
        return dict(status="候选原文",claims=examples,checks=[],note="离线演示 · 以下是检索到的原文，未调用生成模型或语义核验。")
    generate=experiment.generate if experiment else model_json
    prompts=experiment.prompts if experiment else DEFAULTS
    draft=generate(settings,prompts["generate"],{"question":q,"sources":evidence})
    trace.end("通过","已生成候选结论")
    trace.begin(3)
    candidates=[]
    proposed=draft.get("claims",[])
    originals={d["id"]:d["body"] for d in visible(db,actor)} if getattr(experiment,"published",False) else None
    for item in proposed[:6]:
        i,quote=item.get("i"),item.get("quote")
        if type(i) is int and 0<=i<len(refs) and isinstance(quote,str) and quote.strip() and quote in refs[i]["text"]:
            if originals is None or quote in originals.get(refs[i]["policy"],""):
                candidates.append({**refs[i],"quote":quote})
    out["model"]=settings["model"]
    out["checks"].append(["原文逐字核对","通过" if candidates and len(candidates)==len(proposed) else "部分通过" if candidates else "未通过",
                          f"{len(candidates)} 条结论与可见制度原文逐字一致。"])
    trace.end(out["checks"][-1][1],out["checks"][-1][2])
    if not candidates:
        out["checks"].append(["语义核验","未通过","没有可送审的原文结论。"])
        return out
    trace.begin(4)
    audit=generate(settings,prompts["audit"],{"question":q,"candidates":candidates})
    passed=[i for i in range(len(candidates)) if i in [v for v in audit.get("approved",[]) if type(v) is int]]
    conflict=[i for i in audit.get("conflict",[]) if type(i) is int and i in passed]
    clashes=len({candidates[i]["policy"] for i in conflict})>=2
    out["claims"]=[candidates[i] for i in (conflict if clashes else passed)]
    if clashes:out.update(status="存在冲突",note="两份制度对同一事项的规定不一致，请向 HR 人工确认。")
    elif passed:
        complete=audit.get("complete") is True and len(passed)==len(proposed)
        out.update(status="依据充分" if complete else "部分有依据",note="" if complete else "只能部分回答。"+str(audit.get("missing") or "其余条件缺少明确原文。"))
    elif audit.get("missing"):out["note"]+=" 缺少："+str(audit["missing"])
    out["checks"].append(["独立语义核验","通过" if out["status"]=="依据充分" else "部分通过" if passed else "未通过",
                          f"逐条检查条件、对象和例外，保留 {len(passed)} 条。"])
    trace.end(out["checks"][-1][1],out["checks"][-1][2])
    return out


def answer(db,actor,q,trace=None,experiment=None):
    trace=trace or ExecutionTrace()
    trace.begin(0)
    start=time.monotonic()
    result={"status":"","note":"","claims":[],"checks":[],"model":"本机数据"}
    leave=bool(re.search("年[休]?假|年休",q))
    balance=leave and bool(re.search("余额|剩|还有|几天|多少天|查查|查看我的|我的年假[？?。！!]*$",q))
    policy=bool(re.search("结转|跨年|怎么办|规定|制度|折算|资格|标准|审批|流程|申请|发放",q))
    private=balance or bool(re.search("余额|个人信息|属于哪个部门|在哪个部门|角色|员工编号|账号|身份|什么部门",q))
    own=bool(re.search("我|本人",q))
    # A policy entitlement question asks about rules, even when it mentions days.
    if policy and not own and not re.search("余额|还剩|还有",q):
        balance=False
        private=bool(re.search("个人信息|员工编号|账号|身份",q))
    balance_clause=re.split("[，,；;、]",q,maxsplit=1)[0]
    subjectless=re.fullmatch(r"(?:请问|请查|查询|查看|查查)?(?:今年|去年|明年|[12]\d{3}年)?年(?:休)?假(?:余额|还剩多少天|还有几天|剩几天)(?:多少|是多少)?[？?。]*",balance_clause)
    other=bool(re.search("同事|别人|他的|她的|他人",q)) or (private and not own and not subjectless)
    if private and not other:
        other=any(v and v in q for r in db.execute("SELECT name,account FROM users WHERE id!=?",(actor["id"],)) for v in r)
    foreign=any(r[0] in q and r[0]!=actor["department"] for r in db.execute("SELECT name FROM departments") if r[0])
    if private and (other or re.search(r"^[\u4e00-\u9fff]{2,4}(?:的年假余额|还有几天年假)",q) and "我" not in q):
        trace.end("通过","访问范围核对")
        result.update(kind="越权拒绝",note="只能查询本人信息。")
    elif foreign and re.search("专属|内部|制度|部门规定",q):
        trace.end("通过","访问范围核对")
        result.update(kind="越权拒绝",note="仅可查询全员及本人部门的有效制度。")
    elif balance:
        trace.end("通过","本人年假查询")
        y=re.search(r"\b(20\d{2})\b|(?<!\d)(20\d{2})(?!\d)",q)
        year=int(y.group(0)) if y else date.today().year-("去年" in q)+("明年" in q and "结转" not in q)
        rows=[dict(r) for r in db.execute("SELECT units,reason,stamp FROM leave_entries WHERE employee=? AND year=? ORDER BY stamp DESC,id DESC",(actor["id"],year))]
        if policy:
            result.update(policy_answer(db,actor,q,trace,experiment))
        result["checks"].append(["本人台账","通过",f"按登录账号读取 {year} 年度的 {len(rows)} 条流水。"])
        result.update(kind="年假查询",leave={"year":year,"units":sum(r["units"] for r in rows) if rows else None,"history":rows})
    elif private and ("我" in q or "本人" in q):
        trace.end("通过","本人资料查询")
        result.update(kind="本人资料",note=f"你的部门是{actor['department']}，角色是{actor['role']}，员工编号为 {actor['account']}。")
    elif len(q.strip("？?。！! "))<4 or q in ("怎么办","帮帮我","怎么弄","怎么申请","这个怎么办"):
        trace.end("通过","需要澄清问题")
        result.update(kind="需要追问",note="你想了解哪项制度，或查询哪一年度的本人年假？")
    else:
        trace.end("通过","制度咨询")
        result.update(policy_answer(db,actor,q,trace,experiment))
        result["kind"]={"依据不足":"依据不足拒答","存在冲突":"冲突提示"}.get(result["status"],"有依据回答")
    trace.begin(5)
    if not result["status"]:
        result["status"]=result["kind"]
    result["milliseconds"]=round((time.monotonic()-start)*1000)
    trace.end("未通过" if result["status"] in ("依据不足","存在冲突") else "通过",result["status"])
    return result

