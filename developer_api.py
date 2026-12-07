"""产品运营和系统管理员的离线开发者工作台。"""
import csv
import json
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

import dev_index
from dev_evaluation import run_cases
from prompt_defaults import DEFAULTS
from handbook_prompts import LABELS
from service_api import NOW, rows


def dump(value):
    return json.dumps(value,ensure_ascii=False)


def migrate(db):
    schema={
        "dev_config":"id INTEGER PRIMARY KEY,revision INTEGER,top_k INTEGER,candidates INTEGER",
        "dev_prompts":f"id INTEGER PRIMARY KEY,content TEXT,actor TEXT,reason TEXT,stamp TEXT DEFAULT ({NOW})",
        "dev_indexes":"policy INTEGER PRIMARY KEY,source TEXT,revision INTEGER,length INTEGER,chunks TEXT,edits TEXT",
        "dev_jobs":"id INTEGER PRIMARY KEY,policy INTEGER,state TEXT,progress INTEGER,note TEXT",
        "dev_cases":"id INTEGER PRIMARY KEY AUTOINCREMENT,spec TEXT,origin TEXT UNIQUE",
        "dev_runs":f"id INTEGER PRIMARY KEY,config TEXT,versions TEXT,actor TEXT,state TEXT,stamp TEXT DEFAULT ({NOW})",
        "dev_results":"id INTEGER PRIMARY KEY,run INTEGER,spec TEXT,outputs TEXT,model TEXT,evidence TEXT,verdict TEXT,reason TEXT,reviewer TEXT"
    }
    for name,cols in schema.items():db.execute(f"CREATE TABLE IF NOT EXISTS {name}({cols})")
    db.execute("UPDATE dev_runs SET state='已中断' WHERE state='运行中'")
    db.execute("UPDATE dev_jobs SET state='已中断',note='服务已重启，可重新建立索引' WHERE state='运行中'")
    if not db.execute("SELECT 1 FROM dev_config").fetchone():
        db.execute("INSERT INTO dev_config VALUES(1,1,9,18)")
        db.execute("INSERT INTO dev_prompts(content,actor,reason) VALUES(?,?,?)",(dump(DEFAULTS),"系统","在线基线"))
        with Path(__file__).with_name("问答验收题库.csv").open(encoding="utf-8-sig",newline="") as f:
            for i,row in enumerate(csv.DictReader(f),1):
                q=row["问题"];kind=row["期望的回答类型"]
                spec=dict(name=q,question=q,department=row["提问人所在部门"],sources=list(filter(None,row["期望引用的制度名称"].split("、"))),
                          keywords=[],refuse=kind in ("越权拒绝","依据不足拒答"),kind=kind)
                db.execute("INSERT INTO dev_cases(spec,origin) VALUES(?,?)",(dump(spec),f"阶段6/{i}"))


class Config(BaseModel):
    revision:int
    top_k:int=Field(ge=1,le=20)
    candidates:int=Field(ge=1,le=100)


class Search(BaseModel):
    department:str
    question:str=Field(min_length=1,max_length=2000)


class Revision(BaseModel):
    source:str
    revision:int


class Edit(Revision):
    number:int=Field(ge=1)
    text:str=Field(min_length=1,max_length=12000)


class Rebuild(Revision):
    length:int=Field(ge=32,le=4000)


class Case(Search):
    name:str=Field(min_length=1,max_length=200)
    sources:list[str]=Field(max_length=30)
    keywords:list[str]=Field(max_length=50)
    refuse:bool
    kind:str=""


class Prompt(BaseModel):
    content:dict[str,str]
    reason:str=Field(min_length=1,max_length=1000)


class Run(BaseModel):
    cases:list[int]=Field(min_length=1,max_length=200)
    versions:list[int]=Field(min_length=1,max_length=2)


class Verdict(BaseModel):
    verdict:str
    reason:str=Field(min_length=1,max_length=2000)


def router(connect,current):
    api=APIRouter(prefix="/api/dev")

    @contextmanager
    def access(req,write=False):
        with closing(connect()) as db,db:
            if write:db.execute("BEGIN IMMEDIATE")
            actor=current(db,req)
            if not actor or actor["role"] not in ("产品运营","系统管理员"):raise HTTPException(403,"仅产品运营和系统管理员可访问")
            yield db,actor

    def cfg(db):return dict(db.execute("SELECT * FROM dev_config WHERE id=1").fetchone())

    def document(db,pid):
        row=db.execute("SELECT id,title,version,filename,body FROM policies WHERE id=? AND body!=''",(pid,)).fetchone()
        if not row:raise HTTPException(404,"未找到已解析的制度")
        return row

    def department(db,name):
        if not db.execute("SELECT 1 FROM departments WHERE name=?",(name,)).fetchone():raise HTTPException(400,"部门无效")

    @api.get("/overview")
    def overview(request:Request):
        with access(request) as (db,_):
            from governance import live,active_prompt
            online=live(db)
            return dict(config=cfg(db),live_prompt=active_prompt(online),live_top_k=json.loads(online["config"])["top_k"],count=db.execute("SELECT count(*) FROM dev_cases").fetchone()[0],
                departments=[r[0] for r in db.execute("SELECT name FROM departments ORDER BY name")],
                policies=rows(db,"SELECT id,title,version FROM policies WHERE body!='' ORDER BY id DESC"))

    @api.post("/config")
    def save(data:Config,request:Request):
        with access(request,True) as (db,u):
            if not db.execute("UPDATE dev_config SET top_k=?,candidates=?,revision=revision+1 WHERE id=1 AND revision=?",
                             (data.top_k,data.candidates,data.revision)).rowcount:raise HTTPException(409,"草稿已变化，请刷新")
            from governance import live,freeze_draft
            current=live(db)
            freeze_draft(db,u,current["a"],current["b"],current["slot"])
            return cfg(db)

    @api.post("/search")
    def search(data:Search,request:Request):
        with access(request) as (db,_):
            department(db,data.department)
            return dev_index.search(db,data.department,data.question,cfg(db))

    @api.get("/chunks/{pid}")
    def chunks(pid:int,request:Request):
        with access(request) as (db,_):
            return dict(dev_index.index_view(db,document(db,pid)),job=db.execute(
                "SELECT max(id) FROM dev_jobs WHERE policy=?",(pid,)).fetchone()[0])

    @api.post("/chunks/{pid}")
    def edit(pid:int,data:Edit,request:Request):
        with access(request,True) as (db,_):
            dev_index.edit(db,document(db,pid),data)
            return {"ok":True}

    @api.post("/chunks/{pid}/rebuild")
    def rebuild(pid:int,data:Rebuild,request:Request,tasks:BackgroundTasks):
        with access(request,True) as (db,_):
            doc=document(db,pid)
            if dev_index.source_key(doc)!=data.source:raise HTTPException(409,"制度版本已变化")
            existing=db.execute("SELECT id FROM dev_jobs WHERE policy=? AND state='运行中'",(pid,)).fetchone()
            if existing:raise HTTPException(409,"已有重建任务正在运行")
            jid=db.execute("INSERT INTO dev_jobs(policy,state,progress,note) VALUES(?,'运行中',0,'正在生成切片')",(pid,)).lastrowid
        tasks.add_task(dev_index.rebuild,connect,jid,pid,data.length,data.source,data.revision)
        return {"id":jid}

    @api.get("/jobs/{jid}")
    def job(jid:int,request:Request):
        with access(request) as (db,_):
            r=db.execute("SELECT * FROM dev_jobs WHERE id=?",(jid,)).fetchone()
            if not r:raise HTTPException(404)
            return dict(r)

    @api.get("/cases")
    def cases(request:Request):
        with access(request) as (db,_):
            return [dict(json.loads(r["spec"]),id=r["id"],origin=r["origin"]) for r in db.execute("SELECT * FROM dev_cases ORDER BY id")]

    def spec(db,data):
        department(db,data.department)
        if not data.name.strip() or not data.question.strip():raise HTTPException(400,"请填写名称和问题")
        return dump(data.model_dump())

    @api.post("/cases")
    def add(data:Case,request:Request):
        with access(request,True) as (db,_):
            return {"id":db.execute("INSERT INTO dev_cases(spec) VALUES(?)",(spec(db,data),)).lastrowid}

    @api.post("/cases/{cid}")
    def update(cid:int,data:Case,request:Request):
        with access(request,True) as (db,_):
            if not db.execute("UPDATE dev_cases SET spec=? WHERE id=?",(spec(db,data),cid)).rowcount:raise HTTPException(404)
            return {"ok":True}

    @api.post("/cases/{cid}/delete")
    def delete(cid:int,request:Request):
        with access(request,True) as (db,_):
            db.execute("DELETE FROM dev_cases WHERE id=?",(cid,))
            return {"ok":True}

    @api.get("/imports")
    def imports(request:Request):
        with access(request) as (db,_):
            return rows(db,"""SELECT r.turn,r.question,u.department FROM review_questions r JOIN turns t ON t.id=r.turn
                JOIN consultations c ON c.id=t.thread JOIN users u ON u.id=c.owner
                WHERE NOT EXISTS(SELECT 1 FROM dev_cases d WHERE d.origin='反馈/'||r.turn) ORDER BY r.turn DESC""")

    @api.post("/imports/{turn}")
    def import_case(turn:int,data:Case,request:Request):
        with access(request,True) as (db,_):
            if not db.execute("SELECT 1 FROM review_questions WHERE turn=?",(turn,)).fetchone():raise HTTPException(404)
            db.execute("INSERT OR IGNORE INTO dev_cases(spec,origin) VALUES(?,?)",(spec(db,data),"反馈/"+str(turn)))
            return {"ok":True}

    @api.get("/prompts")
    def prompts(request:Request):
        with access(request) as (db,_):
            return [dict(dict(r),content=json.loads(r["content"])) for r in db.execute("SELECT * FROM dev_prompts ORDER BY id DESC")]

    @api.post("/prompts")
    def save_prompt(data:Prompt,request:Request):
        with access(request,True) as (db,u):
            if not set(DEFAULTS)<=set(data.content)<=set(LABELS) or not data.reason.strip() or any(not v.strip() or len(v)>12000 for v in data.content.values()):
                raise HTTPException(400,"请完整填写每项指令和修改原因")
            vid=db.execute("INSERT INTO dev_prompts(content,actor,reason) VALUES(?,?,?)",(dump(data.content),u["name"],data.reason)).lastrowid
            from governance import live,active_prompt,freeze_draft
            freeze_draft(db,u,active_prompt(live(db)),vid,1)
            return {"id":vid}

    @api.post("/runs")
    def queue(data:Run,request:Request,tasks:BackgroundTasks):
        with access(request,True) as (db,u):
            from governance import idle
            idle(db)
            if len(set(data.versions))!=len(data.versions):raise HTTPException(400,"请选择两个不同版本")
            for v in data.versions:
                if not db.execute("SELECT 1 FROM dev_prompts WHERE id=?",(v,)).fetchone():raise HTTPException(404,"版本不存在")
            rid=db.execute("INSERT INTO dev_runs(config,versions,actor,state) VALUES(?,?,?,'运行中')",
                           (dump(cfg(db)),dump(data.versions),u["name"])).lastrowid
            for cid in dict.fromkeys(data.cases):
                case=db.execute("SELECT spec FROM dev_cases WHERE id=?",(cid,)).fetchone()
                if not case:raise HTTPException(404,"评测题已变化，请刷新")
                db.execute("INSERT INTO dev_results(run,spec) VALUES(?,?)",(rid,case[0]))
        tasks.add_task(run_cases,connect,rid)
        return {"id":rid}

    @api.get("/runs")
    def runs(request:Request):
        with access(request) as (db,_):
            return rows(db,"""SELECT r.*,count(*) total,count(x.outputs) done FROM dev_runs r JOIN dev_results x
                ON x.run=r.id GROUP BY r.id ORDER BY r.id DESC""")

    @api.get("/runs/{rid}")
    def run(rid:int,request:Request):
        with access(request) as (db,_):
            record=db.execute("SELECT * FROM dev_runs WHERE id=?",(rid,)).fetchone()
            if not record:raise HTTPException(404)
            items=[]
            for r in db.execute("SELECT * FROM dev_results WHERE run=? ORDER BY id",(rid,)):
                outputs=json.loads(r["outputs"] or "[]")
                comparable=len(outputs)==2 and not any("error" in v for v in outputs) and outputs[0]["conditions"]==outputs[1]["conditions"]
                items.append(dict(id=r["id"],spec=json.loads(r["spec"]),outputs=outputs,comparable=comparable,
                                  verdict=r["verdict"],reason=r["reason"],reviewer=r["reviewer"],model=json.loads(r["model"] or "{}"),
                                  evidence=json.loads(r["evidence"] or "[]")))
            return dict(state=record["state"],config=json.loads(record["config"]),versions=json.loads(record["versions"]),items=items)

    @api.post("/results/{result}/review")
    def review(result:int,data:Verdict,request:Request):
        with access(request,True) as (db,u):
            if data.verdict not in ("通过","不通过") or not data.reason.strip():raise HTTPException(400,"请填写复核结论及理由")
            if not db.execute("UPDATE dev_results SET verdict=?,reason=?,reviewer=? WHERE id=? AND outputs IS NOT NULL",
                              (data.verdict,data.reason,u["name"],result)).rowcount:raise HTTPException(404)
            return {"ok":True}
    return api
