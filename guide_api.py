from contextlib import closing
from types import SimpleNamespace

from fastapi import APIRouter,HTTPException,Request
from pydantic import BaseModel,Field

import assistant_service as service

# A fixed teaching corpus keeps branch experiments independent of employee records.
EXAMPLES=(
    "差旅报销应附合规发票。","差旅报销应附出差审批单。","差旅报销需提供实际支付凭证。",
    "差旅报销材料应注明出差日期。","差旅住宿报销按实际入住夜数核对。","差旅住宿报销需酒店明细。",
    "差旅交通报销需行程单。","差旅报销如有退款，应先扣除已退金额。")

class Comparison(BaseModel):
    question:str=Field(min_length=1,max_length=1000)

def router(connect,current):
    api=APIRouter()
    @api.post("/api/guide/compare")
    def compare(data:Comparison,request:Request):
        with closing(connect()) as db:
            if not current(db,request):raise HTTPException(401,"请先登录再运行分支实验")
            settings=db.execute("SELECT * FROM model_settings WHERE id=1").fetchone()
        q=data.question.strip()
        if not q:raise HTTPException(400,"请输入实验问题")
        words=service.tokens(q)
        ranked=sorted(enumerate(EXAMPLES,1),key=lambda pair:len(words & service.tokens(pair[1])),reverse=True)
        refs=[dict(policy=1,title="教学差旅制度（虚构）",version="演示",position=f"第 {i} 行",text=text)
              for i,text in ranked if words & service.tokens(text)]
        results=[]
        for limit in (4,8):
            trace=service.ExecutionTrace()
            trace.begin(0);trace.end("通过","教学实验限定为制度咨询")
            ctx=SimpleNamespace(settings=settings,prompts=service.DEFAULTS,generate=service.model_json,references=lambda:refs[:limit])
            answer=service.policy_answer(None,None,q,trace,ctx)
            trace.begin(5);trace.end("已完成",answer["status"])
            results.append(dict(limit=limit,steps=trace.steps,answer=answer["note"]+"\n"+"\n".join(c["quote"] for c in answer["claims"]),status=answer["status"],count=len(refs[:limit])))
        return results
    return api
