"""不可变发布草稿、回归证明及在线版本指针。"""
import difflib
import json
from contextlib import closing, contextmanager
from types import SimpleNamespace

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

import assistant_service as service
from handbook_prompts import LABELS
from dev_evaluation import run_cases
from dev_index import search, fingerprint
from operations import dashboard
from policy_conflicts import candidates
from service_api import NOW, rows


def migrate(db):
    tables={
        "release_drafts":f"id INTEGER PRIMARY KEY,base INTEGER,config TEXT,a INTEGER,b INTEGER,slot INTEGER,actor TEXT,stamp TEXT DEFAULT ({NOW}),published INTEGER UNIQUE,note TEXT",
        "release_indexes":"draft INTEGER,policy INTEGER,source TEXT,chunks TEXT,PRIMARY KEY(draft,policy)",
        "release_runs":"run INTEGER PRIMARY KEY,draft INTEGER,kb INTEGER,model INTEGER,cases TEXT",
        "governance_epoch":"id INTEGER PRIMARY KEY,kb INTEGER,model INTEGER",
        "policy_epochs":"id INTEGER PRIMARY KEY,revision INTEGER",
        "case_epochs":"id INTEGER PRIMARY KEY,revision INTEGER",
        "clause_reviews":f"key TEXT PRIMARY KEY,policy INTEGER,verdict TEXT,reason TEXT,actor TEXT,stamp TEXT DEFAULT ({NOW})"
    }
    for name,cols in tables.items():db.execute(f"CREATE TABLE IF NOT EXISTS {name}({cols})")
    db.execute("INSERT OR IGNORE INTO governance_epoch VALUES(1,0,0)")
    db.execute("""INSERT OR IGNORE INTO release_drafts(id,config,a,b,slot,actor,published,note)
        VALUES(1,'{"top_k":9,"candidates":8,"legacy":true}',1,1,0,'系统',1,'初始在线版本')""")
    for table,col in (("policies","kb"),("dev_indexes","kb"),("wk_documents","kb"),("model_settings","model")):
        for op in ("INSERT","UPDATE","DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS epoch_{table}_{op} AFTER {op} ON {table}
                BEGIN UPDATE governance_epoch SET {col}={col}+1 WHERE id=1; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS policy_review_epoch AFTER UPDATE ON policies
        WHEN old.body!=new.body OR old.scope!=new.scope OR old.version!=new.version OR old.title!=new.title
        OR old.effective!=new.effective OR old.expires IS NOT new.expires OR old.status!=new.status
        BEGIN INSERT INTO policy_epochs VALUES(new.id,1) ON CONFLICT(id) DO UPDATE SET revision=revision+1; END""")
    for op in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS case_epoch_{op} AFTER {op} ON dev_cases BEGIN
            INSERT INTO case_epochs VALUES(old.id,1) ON CONFLICT(id) DO UPDATE SET revision=revision+1; END""")
    if "actor_id" not in [r[1] for r in db.execute("PRAGMA table_info(ticket_events)")]:
        db.execute("ALTER TABLE ticket_events ADD COLUMN actor_id INTEGER")
        db.execute("ALTER TABLE ticket_events ADD COLUMN event_kind TEXT")
        db.execute("""UPDATE ticket_events SET actor_id=(SELECT min(id) FROM users WHERE name=by_name HAVING count(*)=1),
            event_kind=CASE WHEN body='提交工单 · 待处理' OR body LIKE '指派给 %' OR body LIKE '% → %' THEN '操作' ELSE '回复' END""")


def live(db):
    return db.execute("SELECT * FROM release_drafts WHERE published IS NOT NULL ORDER BY published DESC LIMIT 1").fetchone()


def active_prompt(d):
    return (d["a"],d["b"])[d["slot"]]


def live_context(db,actor,q):
    d=live(db)
    if d["published"]==1:return None
    cfg=json.loads(d["config"])
    settings=db.execute("SELECT * FROM model_settings WHERE id=1").fetchone()
    prompts=json.loads(db.execute("SELECT content FROM dev_prompts WHERE id=?",(active_prompt(d),)).fetchone()[0])
    def references():
        return service.retrieve(db,actor,q) if cfg.get("legacy") else search(db,actor["department"],q,cfg,d["id"])
    return SimpleNamespace(settings=settings,prompts=prompts,references=references,
        generate=lambda settings,instruction,data: service.model_json(settings,instruction,data,prompts["protocol"]),published=True)


def idle(db):
    if db.execute("SELECT 1 FROM dev_runs WHERE state='运行中' LIMIT 1").fetchone():raise HTTPException(409,"已有评测任务正在运行，请等待完成")


class Draft(BaseModel):
    base:int
    a:int
    b:int
    slot:int=Field(ge=0,le=1)


class Publish(BaseModel):
    run:int|None=None
    confirmed:bool=False
    note:str=Field(default="",max_length=2000)


class Decision(BaseModel):
    key:str
    verdict:str
    reason:str=Field(min_length=1,max_length=2000)


def freeze_draft(db,user,a,b,slot):
    current=live(db)
    config=dict(db.execute("SELECT top_k,candidates FROM dev_config WHERE id=1").fetchone())
    did=db.execute("INSERT INTO release_drafts(base,config,a,b,slot,actor) VALUES(?,?,?,?,?,?)",
        (current["published"],json.dumps(config),a,b,slot,user["name"])).lastrowid
    db.execute("INSERT INTO release_indexes SELECT ?,policy,source,chunks FROM dev_indexes",(did,))
    return did


def case_revision(db,cid):
    r=db.execute("SELECT coalesce(e.revision,0) FROM dev_cases c LEFT JOIN case_epochs e ON c.id=e.id WHERE c.id=?",(cid,)).fetchone()
    return r[0] if r else None


def scores(db,run,slot):
    outcomes=[]
    for r in db.execute("SELECT spec,outputs FROM dev_results WHERE run=? ORDER BY id",(run,)):
        result=json.loads(r["outputs"] or "[]")
        if not result:continue
        answer=result[slot]
        outcomes.append(dict(name=json.loads(r["spec"])["name"],passed=answer["passed"],
            reason=answer.get("error") or "、".join(k for k,v in answer.get("checks",{}).items() if v is False)))
    return outcomes


def get_draft(db,did):
    d=db.execute("SELECT * FROM release_drafts WHERE id=?",(did,)).fetchone()
    if not d:raise HTTPException(404,"草稿不存在")
    return d


def publish(db,d,data,u):
    if d["published"]:raise HTTPException(409,"这个草稿已经发布过")
    current=live(db)
    if current["published"]!=d["base"]:raise HTTPException(409,"线上版本已更新，请基于当前版本另存草稿")
    run=db.execute("""SELECT g.*,r.state FROM release_runs g JOIN dev_runs r ON r.id=g.run
        WHERE g.run=? AND draft=?""",(data.run,d["id"])).fetchone()
    if not run or run["state"]!="完成":raise HTTPException(409,"必须使用本草稿完成的回归运行")
    epoch=db.execute("SELECT * FROM governance_epoch WHERE id=1").fetchone()
    if epoch["kb"]!=run["kb"]:raise HTTPException(409,"制度知识库或切片已变化，请重新评测")
    if epoch["model"]!=run["model"]:raise HTTPException(409,"模型连接设置已变化，请重新评测")
    cases=json.loads(run["cases"])
    if any(case_revision(db,int(i))!=v for i,v in cases.items()):raise HTTPException(409,"参与回归的评测题已改变，请重新评测")
    results=scores(db,run["run"],d["slot"])
    if not results or len(results)!=len(cases) or not all(r["passed"] for r in results):
        raise HTTPException(409,"启用版本的回归题目未全部通过")
    if not data.confirmed or len(data.note.strip())<5:raise HTTPException(400,"请勾选人工确认并填写至少 5 个字的发布说明")
    version=current["published"]+1
    note=f"发布 v{version} · 草稿 #{d['id']} · 回归 #{run['run']} · {data.note.strip()}"
    db.execute("UPDATE release_drafts SET published=?,note=? WHERE id=?",(version,note,d["id"]))
    db.execute("INSERT INTO operation_audit(actor_id,actor_name,action,version) VALUES(?,?,?,?)",(u["id"],u["name"],f"发布 v{version}",version))
    return {"version":version}


def router(connect,current):
    api=APIRouter(prefix="/api/governance")
    @contextmanager
    def access(request,write=False,hr=False):
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            u=current(db,request)
            if not u or u["role"] not in ("系统管理员","HR 管理员" if hr else "产品运营"):raise HTTPException(403,"当前账号无权访问")
            yield db,u

    @api.get("/releases")
    def listing(request:Request):
        with access(request) as (db,_):
            current=live(db)
            items=rows(db,"SELECT * FROM release_drafts ORDER BY id DESC")
            for d in items:
                d["runs"]=rows(db,"SELECT x.run,r.state FROM release_runs x JOIN dev_runs r ON r.id=x.run WHERE draft=? ORDER BY x.run DESC",(d["id"],))
                for r in d["runs"]:r["results"]=scores(db,r["run"],d["slot"])
            audit=rows(db,"SELECT actor_name,action,stamp FROM operation_audit WHERE action LIKE '发布 v%' ORDER BY id DESC")
            return dict(live=current["published"],drafts=items,audit=audit,prompts=rows(db,"SELECT id,reason FROM dev_prompts ORDER BY id DESC"))

    @api.get("/diff/{did}")
    def diff(did:int,request:Request):
        with access(request) as (db,_):
            def fields(d):
                result=json.loads(d["config"])
                result.pop("revision",None);result.pop("id",None)
                result["启用分支"]="AB"[d["slot"]]
                for label,v in (("A",d["a"]),("B",d["b"])):
                    result[label+" 版本"]=v
                    for k,text in json.loads(db.execute("SELECT content FROM dev_prompts WHERE id=?",(v,)).fetchone()[0]).items():
                        result[label+" · "+LABELS.get(k,k)]=text
                for r in db.execute("SELECT policy,source,chunks FROM release_indexes WHERE draft=?",(d["id"],)):
                    result["切片索引 #"+str(r["policy"])]=fingerprint([r["source"],r["chunks"]])[:12]
                return result
            old=fields(live(db));new=fields(get_draft(db,did));changes=[]
            for k in sorted(old.keys()|new.keys()):
                a,b=str(old.get(k,"")),str(new.get(k,""))
                if a==b:continue
                segments=[dict(kind=op,old=a[i:j],new=b[x:y]) for op,i,j,x,y in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes()]
                changes.append(dict(field=k,segments=segments))
            return changes

    @api.post("/drafts")
    def save(data:Draft,request:Request):
        with access(request,True) as (db,u):
            if live(db)["published"]!=data.base:raise HTTPException(409,"线上版本已更新，请刷新")
            for v in (data.a,data.b):
                if not db.execute("SELECT 1 FROM dev_prompts WHERE id=?",(v,)).fetchone():raise HTTPException(404,"提示词版本不存在")
            return {"id":freeze_draft(db,u,data.a,data.b,data.slot)}

    @api.post("/restore/{did}")
    def restore(did:int,request:Request):
        with access(request,True) as (db,u):
            d=get_draft(db,did)
            if not d["published"]:raise HTTPException(409,"请选择历史发布版本")
            new=db.execute("INSERT INTO release_drafts(base,config,a,b,slot,actor) VALUES(?,?,?,?,?,?)",
                (live(db)["published"],d["config"],d["a"],d["b"],d["slot"],u["name"])).lastrowid
            db.execute("INSERT INTO release_indexes SELECT ?,policy,source,chunks FROM release_indexes WHERE draft=?",(new,did))
            return {"id":new}

    @api.post("/regress/{did}")
    def regress(did:int,request:Request,tasks:BackgroundTasks):
        with access(request,True) as (db,u):
            d=get_draft(db,did);idle(db)
            if d["published"]:raise HTTPException(409,"草稿已发布")
            if d["base"]!=live(db)["published"]:raise HTTPException(409,"草稿基于旧的线上版本")
            cases=rows(db,"SELECT id,spec FROM dev_cases ORDER BY id LIMIT 10")
            if not cases:raise HTTPException(409,"评测集没有有效题目")
            rid=db.execute("INSERT INTO dev_runs(config,versions,actor,state) VALUES(?,?,?,'运行中')",
                (d["config"],json.dumps([d["a"],d["b"]]),u["name"])).lastrowid
            db.executemany("INSERT INTO dev_results(run,spec) VALUES(?,?)",[(rid,c["spec"]) for c in cases])
            epochs=db.execute("SELECT kb,model FROM governance_epoch WHERE id=1").fetchone()
            db.execute("INSERT INTO release_runs VALUES(?,?,?,?,?)",(rid,did,*epochs,json.dumps({c["id"]:case_revision(db,c["id"]) for c in cases})))
        tasks.add_task(run_cases,connect,rid)
        return {"id":rid}

    @api.post("/publish/{did}")
    def release(did:int,data:Publish,request:Request):
        with access(request,True) as (db,u):return publish(db,get_draft(db,did),data,u)

    @api.get("/analytics")
    def analytics(request:Request,days:int=30):
        if days not in (7,30,90):raise HTTPException(400,"请选择 7、30 或 90 天")
        with access(request) as (db,_):return dashboard(db,days)

    @api.get("/conflicts")
    def pending(request:Request):
        with access(request,hr=True) as (db,_):return rows(db,"SELECT id,title,version FROM policies WHERE status IN ('待发布','已下架') ORDER BY id DESC")

    @api.get("/conflicts/{pid}")
    def differences(pid:int,request:Request):
        with access(request,hr=True) as (db,_):return candidates(db,pid)

    @api.post("/conflicts/{pid}")
    def decide(pid:int,data:Decision,request:Request):
        with access(request,True,True) as (db,u):
            if not data.reason.strip() or data.verdict not in ("确实冲突","不冲突"):raise HTTPException(400,"请选择结论并填写理由")
            if not any(x["key"]==data.key for x in candidates(db,pid)):raise HTTPException(409,"内容已变化，请重新核对")
            db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("确认制度冲突",u["name"],f"{pid}/{data.key}"))
            db.execute("INSERT OR REPLACE INTO clause_reviews(key,policy,verdict,reason,actor) VALUES(?,?,?,?,?)",
                (data.key,pid,data.verdict,data.reason.strip(),u["name"]))
            return {"ok":True}
    return api
