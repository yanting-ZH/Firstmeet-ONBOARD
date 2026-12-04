"""阶段 9：制度发布留档、签收活动和员工工作台。"""
import difflib
from contextlib import contextmanager
import re
from uuid import UUID
import json

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from assistant_service import tokens, visible
from service_api import NOW, Review, rows


def migrate(db):
    tables = {
        "policy_history": "id INTEGER PRIMARY KEY,policy INTEGER,title TEXT,scope TEXT,version TEXT,body TEXT",
        "receipts": f"id INTEGER PRIMARY KEY,policy INTEGER,title TEXT,version TEXT,body TEXT,scope TEXT,stamp TEXT DEFAULT ({NOW})",
        "recipients": "activity INTEGER,owner INTEGER,signed TEXT,PRIMARY KEY(activity,owner)",
        "inbox_reads": "owner INTEGER,item TEXT,PRIMARY KEY(owner,item)",
        "receipt_requests": "actor INTEGER,request_id TEXT,activity INTEGER,PRIMARY KEY(actor,request_id)",
        "gap_cases": "id INTEGER PRIMARY KEY,question TEXT,state TEXT DEFAULT '待处理',handler INTEGER,note TEXT DEFAULT ''",
        "gap_turns": "turn INTEGER PRIMARY KEY,case_id INTEGER",
        "turn_traces": "turn INTEGER PRIMARY KEY,steps TEXT NOT NULL"
    }
    for name, columns in tables.items():
        db.execute(f"CREATE TABLE IF NOT EXISTS {name}({columns})")
    if "assigned_at" not in {r[1] for r in db.execute("PRAGMA table_info(employee_tasks)")}:
        db.execute("ALTER TABLE employee_tasks ADD COLUMN assigned_at TEXT")
    db.execute(f"""CREATE TRIGGER IF NOT EXISTS task_assignment_time AFTER INSERT ON employee_tasks
        BEGIN UPDATE employee_tasks SET assigned_at={NOW} WHERE id=new.id; END""")
    db.execute("""INSERT INTO policy_history(policy,title,scope,version,body)
        SELECT id,title,scope,version,body FROM policies p WHERE status IN ('已发布','已下架')
        AND NOT EXISTS (SELECT 1 FROM policy_history h WHERE h.policy=p.id) ORDER BY id""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS record_publication AFTER UPDATE ON policies
        WHEN new.status='已发布' AND (old.status!='已发布' OR old.body!=new.body OR old.version!=new.version
        OR old.title!=new.title OR old.scope!=new.scope)
        BEGIN INSERT INTO policy_history(policy,title,scope,version,body)
        VALUES(new.id,new.title,new.scope,new.version,new.body); END""")


class Launch(BaseModel):
    request_id: UUID
    scope: str
    revision: int
    previous: int


class GapUpdate(BaseModel):
    state: str
    handler: int | None = None
    note: str = Field(max_length=3000)


def require(row):
    if row is None:
        raise HTTPException(404,"记录不存在或无权查看")
    return row


def revisions(db, pid):
    latest = require(db.execute("""SELECT h.* FROM policy_history h JOIN policies p ON p.id=h.policy
        WHERE p.id=? AND p.status='已发布' ORDER BY h.id DESC LIMIT 1""",(pid,)).fetchone())
    previous = db.execute("""SELECT * FROM policy_history WHERE id<? AND
        (policy=? OR (title=? AND scope=?)) AND (version!=? OR body!=?) ORDER BY id DESC LIMIT 1""",
        (latest["id"],pid,latest["title"],latest["scope"],latest["version"],latest["body"])).fetchone()
    return latest, previous


def inbox(db, owner):
    items = rows(db,"""SELECT 'task:'||id AS key,'入职任务' AS kind,id AS target,name AS title,coalesce(assigned_at,start) AS stamp,
        CASE done WHEN 1 THEN '已完成' ELSE '未完成' END AS state,description AS detail FROM employee_tasks WHERE owner=?
        UNION ALL SELECT 'ticket:'||e.id,'工单动态',t.id,'#'||t.id||' '||e.body,e.stamp,t.state,e.by_name||' · '||e.body
        FROM ticket_events e JOIN tickets t ON t.id=e.ticket WHERE t.owner=? OR t.handler=?
        UNION ALL SELECT 'feedback:'||f.id,'反馈处理',f.turn,t.question,f.stamp,f.state,f.note
        FROM feedback_updates f JOIN turns t ON t.id=f.turn JOIN consultations c ON c.id=t.thread WHERE c.owner=?
        UNION ALL SELECT 'receipt:'||a.id,'制度签收',a.id,a.title,a.stamp,
        CASE WHEN r.signed IS NULL THEN '待签收' ELSE '已签收' END,a.version
        FROM recipients r JOIN receipts a ON a.id=r.activity WHERE r.owner=? ORDER BY stamp DESC""",(owner,)*5)
    read = {r[0] for r in db.execute("SELECT item FROM inbox_reads WHERE owner=?",(owner,))}
    return [dict(i,read=i["key"] in read) for i in items]


def collect_gaps(db):
    candidates = rows(db,"""SELECT t.id,t.question FROM turns t LEFT JOIN feedback f ON f.turn=t.id
        LEFT JOIN tickets k ON k.turn=t.id LEFT JOIN gap_turns g ON g.turn=t.id WHERE g.turn IS NULL
        AND (json_extract(t.result,'$.status')='依据不足' OR f.helpful=0 OR k.id IS NOT NULL) ORDER BY t.id""")
    groups = [(r["id"],tokens(r["question"])) for r in db.execute("SELECT * FROM gap_cases ORDER BY id")]
    for t in candidates:
        words=tokens(t["question"])
        score, group=max(((len(words & v)/max(1,len(words | v)),i) for i,v in groups),default=(0,None))
        if score < .52:
            group=db.execute("INSERT INTO gap_cases(question) VALUES(?)",(t["question"],)).lastrowid
            groups.append((group,words))
        db.execute("INSERT INTO gap_turns VALUES(?,?)",(t["id"],group))


def register(api,access):
    @api.get("/inbox")
    def messages(request:Request):
        with access(request) as (db,u):
            return inbox(db,u["id"])

    @api.post("/inbox/read/{item}")
    def mark_read(item:str,request:Request):
        with access(request,write=True) as (db,u):
            keys=[(u["id"],i["key"]) for i in inbox(db,u["id"]) if item in ("all",i["key"])]
            if not keys and item!="all":raise HTTPException(404)
            db.executemany("INSERT OR IGNORE INTO inbox_reads VALUES(?,?)",keys)
        return {"ok":True}

    @api.get("/publications/{pid}/preview")
    def preview(pid:int,request:Request):
        with access(request,True) as (db,_):
            h,prev=revisions(db,pid)
            old=prev["body"].splitlines() if prev else []
            new=h["body"].splitlines()
            changes=[dict(kind=kind,old=old[a:b],new=new[c:d]) for kind,a,b,c,d in
                difflib.SequenceMatcher(None,old,new,autojunk=False).get_opcodes() if kind!="equal"]
            return dict(revision=h["id"],previous=prev["id"] if prev else 0,version=h["version"],
                        before=prev["version"] if prev else None,changes=changes)

    @api.post("/publications/{pid}/launch")
    def launch(pid:int,data:Launch,request:Request):
        with access(request,True,True) as (db,u):
            key=(u["id"],str(data.request_id))
            existing=db.execute("SELECT activity FROM receipt_requests WHERE actor=? AND request_id=?",key).fetchone()
            if existing:return {"id":existing[0]}
            h,prev=revisions(db,pid)
            if (data.revision,data.previous)!=(h["id"],prev["id"] if prev else 0):
                raise HTTPException(409,"版本已变化，请重新预览差异")
            if h["scope"]!="全员" and data.scope!=h["scope"]:raise HTTPException(400,"范围超出制度适用部门")
            people=db.execute("SELECT id FROM users WHERE enabled=1 AND (?='全员' OR department=?)",(data.scope,data.scope)).fetchall()
            if not people:raise HTTPException(400,"范围内没有启用的员工")
            aid=db.execute("INSERT INTO receipts(policy,title,version,body,scope) VALUES(?,?,?,?,?)",
                (pid,h["title"],h["version"],h["body"],data.scope)).lastrowid
            db.executemany("INSERT INTO recipients(activity,owner) VALUES(?,?)",[(aid,p[0]) for p in people])
            db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("发起签收",u["name"],aid))
            db.execute("INSERT INTO receipt_requests VALUES(?,?,?)",(*key,aid))
            return {"id":aid}

    @api.get("/campaigns")
    def campaigns(request:Request):
        with access(request,True) as (db,_):
            return rows(db,"""SELECT a.id,a.title,a.version,a.scope,a.stamp,count(*) total,count(r.signed) signed
                FROM receipts a JOIN recipients r ON r.activity=a.id GROUP BY a.id ORDER BY a.id DESC""")

    @api.get("/campaigns/{aid}")
    def roster(aid:int,request:Request):
        with access(request,True) as (db,_):
            return rows(db,"""SELECT u.name,u.account,u.department,r.signed FROM recipients r JOIN users u ON u.id=r.owner
                WHERE r.activity=? ORDER BY r.signed IS NOT NULL,u.department,u.name""",(aid,))

    @api.get("/receipts")
    def mine(request:Request):
        with access(request) as (db,u):
            return rows(db,"""SELECT a.id,a.title,a.version,a.stamp,r.signed FROM recipients r JOIN receipts a ON a.id=r.activity
                WHERE owner=? ORDER BY r.signed IS NOT NULL,a.id DESC""",(u["id"],))

    @api.get("/receipts/{aid}")
    def snapshot(aid:int,request:Request):
        with access(request) as (db,u):
            return dict(require(db.execute("""SELECT a.title,a.version,a.body,r.signed FROM receipts a JOIN recipients r
                ON r.activity=a.id WHERE r.owner=? AND a.id=?""",(u["id"],aid)).fetchone()))

    @api.post("/receipts/{aid}")
    def sign(aid:int,request:Request):
        with access(request,write=True) as (db,u):
            if not db.execute(f"UPDATE recipients SET signed=coalesce(signed,{NOW}) WHERE activity=? AND owner=?",(aid,u["id"])).rowcount:
                raise HTTPException(404)
        return {"ok":True}

    @contextmanager
    def gap_access(request,write=False):
        with access(request,write=write) as (db,u):
            if u["role"] not in ("产品运营","系统管理员"):
                raise HTTPException(403,"当前账号无权操作知识缺口")
            yield db,u

    @api.get("/gap-handlers")
    def gap_handlers(request:Request):
        with gap_access(request) as (db,_):
            return rows(db,"SELECT id,name,department FROM users WHERE enabled=1 ORDER BY department,name")

    @api.get("/gaps")
    def gaps(request:Request):
        with gap_access(request,True) as (db,_):
            collect_gaps(db)
            return rows(db,"""SELECT g.*,count(*) total,nullif(max(max(coalesce(t.asked_at,''),coalesce(f.stamp,''),coalesce(k.stamp,''))),'') recent,group_concat(DISTINCT u.department) departments,
                h.name assignee,max(q.turn IS NOT NULL) reviewed FROM gap_cases g JOIN gap_turns m ON m.case_id=g.id
                JOIN turns t ON t.id=m.turn JOIN consultations c ON c.id=t.thread JOIN users u ON u.id=c.owner
                LEFT JOIN users h ON h.id=g.handler LEFT JOIN review_questions q ON q.turn=t.id
                LEFT JOIN feedback f ON f.turn=t.id AND f.helpful=0 LEFT JOIN tickets k ON k.turn=t.id
                GROUP BY g.id ORDER BY recent DESC,g.id DESC""")

    @api.post("/gaps/{gid}")
    def update_gap(gid:int,data:GapUpdate,request:Request):
        with gap_access(request,True) as (db,_):
            if data.state not in ("待处理","处理中","已补充知识","无需处理"):raise HTTPException(400,"状态无效")
            if data.handler is not None:require(db.execute("SELECT id FROM users WHERE enabled=1 AND id=?",(data.handler,)).fetchone())
            if not db.execute("UPDATE gap_cases SET state=?,handler=?,note=? WHERE id=?",(data.state,data.handler,data.note,gid)).rowcount:
                raise HTTPException(404)
        return {"ok":True}

    @api.post("/gaps/{gid}/evaluation")
    def review(gid:int,data:Review,request:Request):
        with gap_access(request,True) as (db,u):
            if not data.confirmed or not data.question.strip():raise HTTPException(400,"请确认题目已脱敏")
            tid=require(db.execute("SELECT turn FROM gap_turns WHERE case_id=? ORDER BY turn LIMIT 1",(gid,)).fetchone())[0]
            db.execute("INSERT OR IGNORE INTO review_questions(turn,question,reviewer) VALUES(?,?,?)",(tid,data.question.strip(),u["id"]))
        return {"ok":True}

    @api.get("/traces")
    def traces(request:Request,manage:bool=False):
        with access(request,manage) as (db,u):
            return rows(db,"""SELECT t.id,t.question,t.asked_at,t.state,u.name FROM turns t JOIN consultations c ON c.id=t.thread
                JOIN users u ON u.id=c.owner WHERE ? OR c.owner=? ORDER BY t.id DESC LIMIT 200""",(manage,u["id"]))

    @api.get("/traces/{tid}")
    def trace(tid:int,request:Request,manage:bool=False):
        with access(request,manage) as (db,u):
            t=require(db.execute("""SELECT t.result,t.state,x.steps FROM turns t JOIN consultations c ON c.id=t.thread
                LEFT JOIN turn_traces x ON x.turn=t.id WHERE t.id=? AND (? OR c.owner=?)""",(tid,manage,u["id"])).fetchone())
            note=""
            if t["steps"]:
                steps=json.loads(t["steps"])
            else:
                result=json.loads(t["result"] or "{}")
                note="回答处理中" if t["state"]=="等待中" else "历史回答未记录逐阶段耗时，仅展示已保存的信息。"
                steps=[dict(label=label,status=status,ms=None,note=detail) for label,status,detail in result.get("checks",[])]
                if result.get("claims"):
                    steps.insert(0,dict(label="历史引用",status="已记录",ms=None,note="当时保留的引用",refs=result["claims"]))
            docs={d["id"]:d for d in (db.execute("SELECT id,title,version,body FROM policies WHERE status='已发布'") if manage else visible(db,u))}
            for step in steps:
                for ref in step.get("refs",[]):
                    doc=docs.get(ref["policy"])
                    line=re.search(r"第 (\d+) 行$",ref["position"])
                    lines=doc["body"].splitlines() if doc else []
                    index=int(line[1])-1 if line else -1
                    ref["changed"]=not doc or doc["version"]!=ref["version"] or not (0<=index<len(lines) and
                        ref["text"] in [lines[index].strip()[i:i+900] for i in range(0,len(lines[index].strip()),900)])
                    if not manage and ref["changed"]:
                        ref.pop("text",None)
                        ref.pop("quote",None)
            return {"steps":steps,"note":note}
