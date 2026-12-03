"""制度发布前的条款候选比较和逐项确认。"""
import re
from heapq import heappush, heapreplace

from fastapi import HTTPException

from assistant_service import tokens
from dev_index import fingerprint

MONEY=re.compile(r"(?:人民币|[￥¥])?\s*\d+(?:\.\d+)?\s*(?:万元|元|块钱)")
TERM=re.compile(r"\d+(?:\.\d+)?\s*(?:个工作日|工作日|小时|个月|分钟|天|日|周|年)")
APPROVAL=re.compile(r"审批|批准|核准|签批|审核|核签|签字")
CONTEXT=("住宿","差旅","发票","报销","请假","入职","休假","采购","合同","补贴","付款","加班","出差")


def clauses(doc):
    for line,text in enumerate(doc["body"].splitlines(),1):
        text=text.strip()
        if not text or text.startswith(("#","- ","> ")):continue
        for clause in re.split(r"(?<=[。；！？])",text):
            if not clause.strip():continue
            yield line,clause.strip()


def candidates(db,pid):
    doc=db.execute("SELECT id,title,scope,version,body FROM policies WHERE id=?",(pid,)).fetchone()
    if not doc:raise HTTPException(404,"制度不存在")
    old=db.execute("""SELECT id,title,scope,version,body FROM policies WHERE status='已发布' AND id!=?
        AND (scope='全员' OR ?='全员' OR scope=?) ORDER BY id""",(pid,doc["scope"],doc["scope"])).fetchall()
    revisions=dict(db.execute("SELECT id,revision FROM policy_epochs"))
    output=[]
    sequence=0
    for other in old:
        revision=fingerprint([dict(doc),dict(other),revisions.get(pid,0),revisions.get(other["id"],0)])
        previous=list(clauses(other))
        for line,text in clauses(doc):
            for old_line,prior in previous:
                if prior==text:continue
                overlap=tokens(text)&tokens(prior)
                relevant=any(w in text and w in prior for w in CONTEXT) or len(overlap)>=3
                if not relevant:continue
                kinds=[]
                for label,pattern in (("金额不同",MONEY),("期限不同",TERM)):
                    a=set(pattern.findall(text));b=set(pattern.findall(prior))
                    if a and b and {v.strip() for v in a}!={v.strip() for v in b}:kinds.append(label)
                if APPROVAL.search(text) and APPROVAL.search(prior):kinds.append("审批条件不同")
                if not kinds:continue
                key=fingerprint([revision,line,old_line,text,prior])
                item=dict(key=key,kind=" / ".join(kinds),old=dict(title=other["title"],version=other["version"],line=old_line,text=prior),
                                   new=dict(title=doc["title"],version=doc["version"],line=line,text=text),weight=len(overlap))
                sequence+=1
                entry=(len(overlap),-sequence,item)
                if len(output)<60:heappush(output,entry)
                elif entry[:2]>output[0][:2]:heapreplace(output,entry)
    output=[e[2] for e in sorted(output,reverse=True)]
    reviews={r["key"]:dict(r) for r in db.execute("SELECT * FROM clause_reviews WHERE policy=?",(pid,))}
    for item in output[:60]:item["review"]=reviews.get(item["key"])
    return output[:60]


def guard(db,pid):
    items=candidates(db,pid)
    pending=sum(not i["review"] for i in items)
    if pending:raise HTTPException(409,f"尚有 {pending} 项未确认，请在制度冲突检查中逐项核对",headers={"X-Policy-Action":"review-conflicts"})
    if any(i["review"]["verdict"]=="确实冲突" for i in items):
        raise HTTPException(409,"存在已确认的冲突，请先处理制度内容或适用范围",headers={"X-Policy-Action":"review-conflicts"})
