"""Private consultation history and background answer jobs."""
import json
import logging
import re
from contextlib import closing

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

import assistant_service as service
import weknora_search


def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS consultations(id INTEGER PRIMARY KEY,owner INTEGER NOT NULL,title TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, thread INTEGER NOT NULL,
        question TEXT NOT NULL, state TEXT NOT NULL DEFAULT '等待中',result TEXT,error TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS turns_thread ON turns(thread,id)")
    db.execute("CREATE TABLE IF NOT EXISTS wk_documents(kb TEXT,policy INTEGER,remote TEXT NOT NULL,PRIMARY KEY(kb,policy))")
    db.execute("UPDATE turns SET state='失败',error='服务已重启，请重新发送问题' WHERE state='等待中'")


class Ask(BaseModel):
    question:str=Field(min_length=1,max_length=2000)
    thread:int|None=None


def standalone_question(db,uid,owner):
    turn=db.execute("""SELECT t.thread,t.question FROM turns t JOIN consultations c ON c.id=t.thread
        WHERE t.id=? AND c.owner=?""",(uid,owner)).fetchone()
    question=turn["question"]
    follow=re.fullmatch(r"(?:那|那么|换成)?([^，。！？？?]{1,18}?)(?:呢|怎么办呢)[？?]?",question)
    if not follow:return question
    previous=db.execute("SELECT question,result FROM turns WHERE thread=? AND id<? ORDER BY id DESC LIMIT 1",
                        (turn["thread"],uid)).fetchone()
    if not previous or not previous["result"]:return question
    prior=json.loads(previous["result"])
    if prior.get("kind") not in ("有依据回答","依据不足拒答","冲突提示"):return question
    anchor=prior.get("resolved_question") or previous["question"]
    subject=follow[1]
    cities=r"北京|上海|广州|深圳|杭州|成都|南京|苏州|天津|武汉|重庆|西安"
    if re.fullmatch(cities,subject) and re.search(cities,anchor):
        return re.sub(cities,lambda _:subject,anchor,count=1)
    return "关于"+anchor[:150]+"，追问："+question


def worker(connect,uid,owner,demo=False):
    trace=service.ExecutionTrace()
    with closing(connect()) as db:
        try:
            actor=db.execute("SELECT * FROM users WHERE id=? AND enabled=1",(owner,)).fetchone()
            if not actor:raise HTTPException(403,"账号已停用")
            q=standalone_question(db,uid,owner)
            from governance import live_context
            from types import SimpleNamespace
            context=live_context(db,actor,q)
            if demo:
                context=SimpleNamespace(references=lambda:service.retrieve(db,actor,q),settings=None,demo_excerpt=True)
            result=service.answer(db,actor,q,trace,context)
            result["resolved_question"]=q
            with db:
                db.execute("INSERT OR REPLACE INTO turn_traces VALUES(?,?)",(uid,json.dumps(trace.steps,ensure_ascii=False)))
                db.execute("UPDATE turns SET state='完成',result=? WHERE id=?",(json.dumps(result,ensure_ascii=False),uid))
        except Exception as exc:
            logging.warning("Question %d failed (%s)",uid,type(exc).__name__)
            reason=exc.detail if isinstance(exc,HTTPException) else "回答生成或核验失败，请稍后重试"
            trace.end("未通过",reason)
            trace.begin(5)
            trace.end("未通过",reason)
            with db:
                db.execute("INSERT OR REPLACE INTO turn_traces VALUES(?,?)",(uid,json.dumps(trace.steps,ensure_ascii=False)))
                db.execute("UPDATE turns SET state='失败',error=? WHERE id=?",(reason,uid))


def router(connect,current):
    api=APIRouter(prefix="/api/assistant")

    def actor(db,request,admin=False):
        user=current(db,request)
        if not user or (admin and user["role"]!="系统管理员"):raise HTTPException(403,"当前账号无权访问")
        return user

    def owned(db,tid,user):
        if not db.execute("SELECT 1 FROM consultations WHERE id=? AND owner=?",(tid,user["id"])).fetchone():
            raise HTTPException(404,"找不到这次咨询")

    @api.get("/recent")
    def recent(request:Request):
        with closing(connect()) as db:
            user=actor(db,request)
            return [dict(r) for r in db.execute("""SELECT c.id,c.title FROM consultations c JOIN turns t ON c.id=t.thread
                WHERE c.owner=? GROUP BY c.id ORDER BY MAX(t.id) DESC LIMIT 12""",(user["id"],))]

    @api.get("/thread/{tid}")
    def thread(tid:int,request:Request):
        with closing(connect()) as db:
            user=actor(db,request);owned(db,tid,user)
            docs={d["id"]:d for d in service.visible(db,user)}
            rows=[]
            for row in db.execute("SELECT t.*,f.helpful,k.id AS ticket FROM turns t LEFT JOIN feedback f ON f.turn=t.id LEFT JOIN tickets k ON k.turn=t.id WHERE thread=? ORDER BY t.id",(tid,)):
                r=dict(row);result=json.loads(r["result"]) if r["result"] else None
                if result and any(c["policy"] not in docs or c["version"]!=docs[c["policy"]]["version"] or
                    c["quote"] not in docs[c["policy"]]["body"] for c in result["claims"]):
                    result={"status":"依据不足","note":"原引用已变更或不再可见，请重新提问。","claims":[],"checks":[]}
                r["result"]=result;rows.append(r)
            return rows

    @api.post("/ask")
    def ask(data:Ask,request:Request,tasks:BackgroundTasks):
        with closing(connect()) as db,db:
            user=actor(db,request);q=data.question.strip()
            if not q:raise HTTPException(400,"请输入问题")
            tid=data.thread
            if tid is None:
                tid=db.execute("INSERT INTO consultations(owner,title) VALUES(?,?)",(user["id"],q[:48])).lastrowid
            else:owned(db,tid,user)
            uid=db.execute("INSERT INTO turns(thread,question,asked_at) VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",(tid,q)).lastrowid
        tasks.add_task(worker,connect,uid,user["id"],getattr(request.app.state,"demo",False))
        return {"thread":tid,"turn":uid}

    @api.post("/search")
    def search(data:Ask,request:Request,employee:int|None=None):
        with closing(connect()) as db:
            user=actor(db,request,True)
            if employee is not None:user=db.execute("SELECT * FROM users WHERE id=? AND enabled=1",(employee,)).fetchone()
            if not user:raise HTTPException(400,"请选择启用的员工")
            return service.retrieve(db,user,data.question)

    @api.post("/sync")
    def sync(request:Request):
        with closing(connect()) as db:
            actor(db,request,True)
            return weknora_search.sync(db)
    return api
