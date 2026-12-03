"""Employee feedback, shared tickets and onboarding task snapshots."""
import json
from contextlib import closing, contextmanager
from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from directory_api import MANAGERS
from assistant_service import visible

REASONS = ("回答不准确","制度已过时","没有解决问题","引用不匹配")
STATES = ("待处理","处理中","已解决","已关闭")
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ','now')"


def migrate(db):
    tables = {
        "feedback": f"turn INTEGER PRIMARY KEY, helpful INTEGER NOT NULL, reason TEXT, note TEXT, question TEXT, answer TEXT, stamp TEXT DEFAULT ({NOW}), state TEXT DEFAULT '待处理', handling TEXT DEFAULT ''",
        "tickets": f"id INTEGER PRIMARY KEY, turn INTEGER UNIQUE, owner INTEGER NOT NULL, summary TEXT NOT NULL, handler INTEGER, state TEXT DEFAULT '待处理', stamp TEXT DEFAULT ({NOW})",
        "ticket_events": f"id INTEGER PRIMARY KEY,ticket INTEGER, by_name TEXT, body TEXT,stamp TEXT DEFAULT ({NOW})",
        "task_templates": "id INTEGER PRIMARY KEY,name TEXT NOT NULL,description TEXT NOT NULL,days INTEGER NOT NULL",
        "employee_tasks": "id INTEGER PRIMARY KEY,owner INTEGER,template INTEGER,start TEXT,name TEXT,description TEXT,due TEXT,done INTEGER DEFAULT 0,UNIQUE(owner,template,start)",
        "review_questions": f"turn INTEGER PRIMARY KEY,question TEXT,reviewer INTEGER,stamp TEXT DEFAULT ({NOW})",
        "feedback_updates": f"id INTEGER PRIMARY KEY,turn INTEGER,state TEXT,note TEXT,by_name TEXT,stamp TEXT DEFAULT ({NOW})"
    }
    for name,columns in tables.items():
        db.execute(f"CREATE TABLE IF NOT EXISTS {name}({columns})")
    db.execute("CREATE TABLE IF NOT EXISTS direct_requests(owner INTEGER,request_id TEXT,ticket INTEGER,PRIMARY KEY(owner,request_id))")
    if "asked_at" not in {r[1] for r in db.execute("PRAGMA table_info(turns)")}:
        db.execute("ALTER TABLE turns ADD COLUMN asked_at TEXT")
    if not db.execute("SELECT 1 FROM task_templates LIMIT 1").fetchone():
        db.executemany("INSERT INTO task_templates(name,description,days) VALUES(?,?,?)",[
            ("签署劳动合同","与 HR 核对并签署合同。",0),("领取设备","核对设备清单，确认领取。",1),
            ("开通邮箱","登录公司邮箱，检查收发功能。",1),("完成安全培训","阅读安全培训材料并确认完成。",5)])


class Feedback(BaseModel):
    helpful:bool
    reason:str=""
    note:str=Field(default="",max_length=2000)


class Summary(BaseModel):
    summary:str=Field(min_length=1,max_length=3500)


class DirectTicket(Summary):
    request_id:UUID


class Update(BaseModel):
    state:str=""
    reply:str=Field(default="",max_length=3000)
    handler:int|None=None


class Template(BaseModel):
    id:int|None=None
    name:str=Field(min_length=1,max_length=120)
    description:str=Field(min_length=1,max_length=2000)
    days:int=Field(ge=0,le=365)


class Assign(BaseModel):
    owner:int
    start:date
    templates:list[int]=Field(min_length=1,max_length=100)


class Review(BaseModel):
    question:str=Field(min_length=1,max_length=2000)
    confirmed:bool


def rows(db,sql,args=()):
    return [dict(r) for r in db.execute(sql,args)]


def router(connect,current):
    api=APIRouter(prefix="/api/service")

    @contextmanager
    def access(request,admin=False,write=False):
        with closing(connect()) as db,db:
            if write:db.execute("BEGIN IMMEDIATE")
            user=current(db,request)
            if not user or (admin and user["role"] not in MANAGERS):
                raise HTTPException(403,"当前账号无权操作")
            yield db,user

    def own_turn(db,user,tid):
        row=db.execute("""SELECT t.* FROM turns t JOIN consultations c ON c.id=t.thread
            WHERE t.id=? AND c.owner=? AND t.state!='等待中'""",(tid,user["id"])).fetchone()
        if not row:raise HTTPException(404,"找不到可操作的回答")
        return row

    def ticket(db,user,tid):
        t=db.execute("SELECT * FROM tickets WHERE id=?",(tid,)).fetchone()
        if not t or (user["role"] not in MANAGERS and user["id"] not in (t["owner"],t["handler"])):
            raise HTTPException(404,"找不到可访问的工单")
        return t

    def event(db,tid,user,text,kind='操作'):
        db.execute("INSERT INTO ticket_events(ticket,by_name,body,actor_id,event_kind) VALUES(?,?,?,?,?)",(tid,user["name"],text,user["id"],kind))

    @api.post("/turn/{tid}/feedback")
    def feedback(tid:int,data:Feedback,request:Request):
        with access(request,write=True) as (db,u):
            t=own_turn(db,u,tid)
            if not data.helpful and data.reason not in REASONS:raise HTTPException(400,"请选择问题类型")
            snapshot=json.loads(t["result"]) if t["result"] else {"note":t["error"]}
            if snapshot.get("claims"):
                documents={d["id"]:d for d in visible(db,u)}
                if any(c["policy"] not in documents or c["version"]!=documents[c["policy"]]["version"] or
                       c["quote"] not in documents[c["policy"]]["body"] for c in snapshot["claims"]):
                    snapshot={"status":"依据不足","note":"原引用已变更或不再可见，请重新提问。","claims":[],"checks":[]}
            if not db.execute("""INSERT OR IGNORE INTO feedback(turn,helpful,reason,note,question,answer)
                VALUES(?,?,?,?,?,?)""",(tid,data.helpful,"" if data.helpful else data.reason,data.note,t["question"],json.dumps(snapshot,ensure_ascii=False))).rowcount:
                raise HTTPException(409,"已记录过这条反馈")
        return {"ok":True}

    @api.post("/turn/{tid}/ticket")
    def handoff(tid:int,data:Summary,request:Request):
        with access(request,write=True) as (db,u):
            own_turn(db,u,tid)
            if not data.summary.strip():raise HTTPException(400,"请填写事项摘要")
            cursor=db.execute("INSERT OR IGNORE INTO tickets(turn,owner,summary) VALUES(?,?,?)",(tid,u["id"],data.summary.strip()))
            if cursor.rowcount:event(db,cursor.lastrowid,u,"提交工单 · 待处理")
            return {"id":db.execute("SELECT id FROM tickets WHERE turn=?",(tid,)).fetchone()[0]}

    @api.get("/mine/feedback")
    def my_feedback(request:Request):
        with access(request) as (db,u):
            return rows(db,"""SELECT f.question,f.helpful,f.reason,f.state,f.stamp
                FROM feedback f JOIN turns t ON t.id=f.turn JOIN consultations c ON c.id=t.thread
                WHERE c.owner=? ORDER BY f.stamp DESC""",(u["id"],))

    @api.post("/tickets")
    def create_ticket(data:DirectTicket,request:Request):
        with access(request,write=True) as (db,u):
            summary=data.summary.strip()
            if not summary:raise HTTPException(400,"请填写事项摘要")
            key=(u["id"],str(data.request_id))
            existing=db.execute("SELECT ticket FROM direct_requests WHERE owner=? AND request_id=?",key).fetchone()
            if existing:return {"id":existing[0]}
            tid=db.execute("INSERT INTO tickets(owner,summary) VALUES(?,?)",(u["id"],summary)).lastrowid
            db.execute("INSERT INTO direct_requests VALUES(?,?,?)",(*key,tid))
            event(db,tid,u,"提交工单 · 待处理")
            return {"id":tid}

    @api.get("/tickets")
    def tickets(request:Request,manage:bool=False):
        with access(request,admin=manage) as (db,u):
            where,args=("",()) if manage else ("WHERE t.owner=? OR t.handler=?",(u["id"],u["id"]))
            return rows(db,f"""SELECT t.id,t.summary,t.state,t.stamp,COALESCE((SELECT MAX(e.stamp) FROM ticket_events e WHERE e.ticket=t.id),t.stamp) AS updated,t.handler,u.name AS employee,h.name AS assignee
                FROM tickets t JOIN users u ON u.id=t.owner LEFT JOIN users h ON h.id=t.handler {where}
                ORDER BY CASE t.state WHEN '待处理' THEN 0 WHEN '处理中' THEN 1 ELSE 2 END,t.id DESC""",args)

    @api.get("/tickets/{tid}")
    def timeline(tid:int,request:Request):
        with access(request) as (db,u):
            t=ticket(db,u,tid)
            return {"summary":t["summary"],"state":t["state"],"handler":t["handler"],
                "can_handle":u["role"] in MANAGERS or t["handler"]==u["id"],
                "events":rows(db,"SELECT by_name,body,stamp FROM ticket_events WHERE ticket=? ORDER BY id",(tid,))}

    @api.post("/tickets/{tid}")
    def update_ticket(tid:int,data:Update,request:Request):
        with access(request,write=True) as (db,u):
            t=ticket(db,u,tid)
            if data.handler is not None:
                if u["role"] not in MANAGERS:raise HTTPException(403,"仅管理员可指派")
                h=db.execute("SELECT name FROM users WHERE id=? AND enabled=1",(data.handler,)).fetchone()
                if not h:raise HTTPException(400,"请选择启用的经办人")
                if data.handler!=t["handler"]:
                    db.execute("UPDATE tickets SET handler=? WHERE id=?",(data.handler,tid))
                    event(db,tid,u,"指派给 "+h[0])
            if data.state:
                if u["role"] not in MANAGERS and t["handler"]!=u["id"]:raise HTTPException(403,"无权修改状态")
                if data.state not in STATES:raise HTTPException(400,"工单状态无效")
                if t["state"]!=data.state:
                    db.execute("UPDATE tickets SET state=? WHERE id=?",(data.state,tid))
                    event(db,tid,u,t["state"]+" → "+data.state)
            if data.reply.strip():event(db,tid,u,data.reply.strip(),"回复")
        return {"ok":True}

    @api.get("/inquiries")
    def inquiries(request:Request):
        with access(request,True) as (db,_):
            return rows(db,"""SELECT t.id,t.question,t.state,t.asked_at,u.name,u.department,f.helpful,f.reason,
                 f.state AS followup FROM turns t JOIN consultations c ON c.id=t.thread JOIN users u ON u.id=c.owner
                 LEFT JOIN feedback f ON f.turn=t.id ORDER BY t.id DESC""")

    @api.get("/inquiries/{tid}")
    def inquiry(tid:int,request:Request):
        with access(request,True) as (db,_):
            row=db.execute("""SELECT t.question,coalesce(f.answer,t.result) AS answer,t.error,f.reason,f.note,f.stamp,f.state,
                EXISTS(SELECT 1 FROM review_questions WHERE turn=t.id) AS reviewed,
                (SELECT id FROM tickets WHERE turn=t.id) AS ticket
                FROM turns t LEFT JOIN feedback f ON f.turn=t.id WHERE t.id=?""",(tid,)).fetchone()
            if not row:raise HTTPException(404,"问询不存在")
            return {**dict(row),"answer":json.loads(row["answer"]) if row["answer"] else None,
                    "updates":rows(db,"SELECT * FROM feedback_updates WHERE turn=? ORDER BY id",(tid,))}

    @api.post("/feedback/{tid}")
    def follow(tid:int,data:Update,request:Request):
        with access(request,True,True) as (db,u):
            if data.state not in ("待处理","处理中","已处理"):raise HTTPException(400,"处理状态无效")
            if not db.execute("UPDATE feedback SET state=?,handling=? WHERE turn=? AND helpful=0",(data.state,data.reply,tid)).rowcount:
                raise HTTPException(404,"找不到反馈事项")
            db.execute("INSERT INTO feedback_updates(turn,state,note,by_name) VALUES(?,?,?,?)",(tid,data.state,data.reply,u["name"]))
        return {"ok":True}

    @api.post("/feedback/{tid}/evaluation")
    def evaluation(tid:int,data:Review,request:Request):
        with access(request,True,True) as (db,u):
            if not data.confirmed or not data.question.strip():raise HTTPException(400,"请确认题目已脱敏")
            if not db.execute("SELECT 1 FROM feedback WHERE turn=? AND helpful=0",(tid,)).fetchone():raise HTTPException(404)
            db.execute("INSERT OR IGNORE INTO review_questions(turn,question,reviewer) VALUES(?,?,?)",(tid,data.question.strip(),u["id"]))
        return {"ok":True}

    @api.get("/templates")
    def templates(request:Request):
        with access(request,True) as (db,_):
            return rows(db,"SELECT * FROM task_templates ORDER BY id")

    @api.post("/templates")
    def template(data:Template,request:Request):
        with access(request,True,True) as (db,_):
            values=(data.name.strip(),data.description.strip(),data.days)
            if not all(values[:2]):raise HTTPException(400,"请填写名称和说明")
            if data.id is None:db.execute("INSERT INTO task_templates(name,description,days) VALUES(?,?,?)",values)
            elif not db.execute("UPDATE task_templates SET name=?,description=?,days=? WHERE id=?",(*values,data.id)).rowcount:
                raise HTTPException(404)
        return {"ok":True}

    @api.post("/assign")
    def assign(data:Assign,request:Request):
        with access(request,True,True) as (db,_):
            if not db.execute("SELECT 1 FROM users WHERE id=? AND enabled=1",(data.owner,)).fetchone():raise HTTPException(400,"员工不可用")
            for i in set(data.templates):
                t=db.execute("SELECT * FROM task_templates WHERE id=?",(i,)).fetchone()
                if not t:raise HTTPException(400,"模板不存在")
                db.execute("""INSERT OR IGNORE INTO employee_tasks(owner,template,start,name,description,due)
                    VALUES(?,?,?,?,?,?)""",(data.owner,i,data.start.isoformat(),t["name"],t["description"],(data.start+timedelta(days=t["days"])).isoformat()))
        return {"ok":True}

    @api.get("/tasks")
    def tasks(request:Request):
        with access(request) as (db,u):
            return rows(db,"SELECT *,due<? AND done=0 AS overdue FROM employee_tasks WHERE owner=? ORDER BY done,due",(date.today().isoformat(),u["id"]))

    @api.post("/tasks/{i}/complete")
    def complete(i:int,request:Request):
        with access(request,write=True) as (db,u):
            if not db.execute("UPDATE employee_tasks SET done=1 WHERE owner=? AND id=?",(u["id"],i)).rowcount:raise HTTPException(404)
        return {"ok":True}
    from workflow_api import register
    register(api,access)
    return api
