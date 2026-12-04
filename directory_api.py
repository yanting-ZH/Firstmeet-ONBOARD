"""Employee directory and spreadsheet import for the local workspace."""
import csv
import io
import secrets
from contextlib import closing, contextmanager

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

DEPARTMENTS = ("产品部", "技术部", "销售部", "财务部", "人力资源部")
COLUMNS = ("姓名", "员工编号", "部门", "角色")
MANAGERS = ("HR 管理员", "系统管理员")


def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS departments(name TEXT PRIMARY KEY)")
    db.executemany("INSERT OR IGNORE INTO departments VALUES(?)", [(d,) for d in DEPARTMENTS])
    db.execute("INSERT OR IGNORE INTO departments SELECT DISTINCT department FROM users")
    if "sample" not in {r[1] for r in db.execute("PRAGMA table_info(users)")}:
        db.execute("ALTER TABLE users ADD COLUMN sample INTEGER NOT NULL DEFAULT 0")


class Employee(BaseModel):
    name: str
    account: str
    department: str
    role: str
    password: str = ""
    enabled: bool = True


class Department(BaseModel):
    name: str


class Batch(BaseModel):
    csv_text: str = Field(max_length=2_000_000)
    password: str = Field(default="", max_length=512)


def validate(person, roles, need_password):
    for value, limit, label in ((person.name,80,"姓名"),(person.account,120,"员工编号"),(person.department,80,"部门")):
        if not value.strip() or len(value.strip()) > limit:
            return f"{label}为空或过长"
    if person.role not in roles:
        return "角色不合法或无权分配"
    if (need_password or person.password) and not 10 <= len(person.password) <= 512:
        return "密码长度应为 10 至 512 位"
    return ""


def insert(db, person, derive, sample=False):
    salt = secrets.token_bytes(16)
    db.execute("INSERT OR IGNORE INTO departments VALUES(?)",(person.department.strip(),))
    db.execute("""INSERT INTO users(name,account,department,role,salt,digest,sample,enabled)
        VALUES(?,?,?,?,?,?,?,?)""",(person.name.strip(),person.account.strip(),person.department.strip(),
        person.role,salt,derive(person.password,salt),sample,person.enabled))


def router(connect, current, derive, roles):
    api = APIRouter(prefix="/api")

    @contextmanager
    def access(request, manage=True, write=False):
        with closing(connect()) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            actor = current(db, request)
            if not actor or (manage and actor["role"] not in MANAGERS):
                raise HTTPException(403,"当前账号无权访问")
            yield db, actor

    def allowed(actor):
        return roles if actor["role"]=="系统管理员" else ("员工",)

    @api.get("/employees")
    def employees(request: Request):
        with access(request) as (db,actor):
            return {"people":[dict(r) for r in db.execute("SELECT id,name,account,department,role,enabled,sample FROM users ORDER BY id")],
                    "roles":allowed(actor),"departments":[r[0] for r in db.execute("SELECT name FROM departments ORDER BY rowid")]}

    @api.post("/employees")
    def create(data: Employee, request: Request):
        with access(request,write=True) as (db,actor):
            error = validate(data,allowed(actor),True)
            if error:
                raise HTTPException(400,error)
            if db.execute("SELECT 1 FROM users WHERE account=?", (data.account.strip(),)).fetchone():
                raise HTTPException(409,"员工编号重复")
            db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("创建员工",actor["name"],data.account.strip()))
            insert(db,data,derive)
        return {"ok":True}

    @api.post("/employees/{uid:int}")
    def edit(uid: int, data: Employee, request: Request):
        with access(request,write=True) as (db,actor):
            old=db.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
            if not old or old["role"] not in allowed(actor):
                raise HTTPException(403,"无权编辑该账号")
            if old["account"] != data.account or old["role"] != data.role:
                raise HTTPException(400,"员工编号和角色不可修改")
            error=validate(data,allowed(actor),False)
            if error or (uid==actor["id"] and not data.enabled):
                raise HTTPException(400,error or "无法停用当前账号")
            db.execute("INSERT OR IGNORE INTO departments VALUES(?)",(data.department.strip(),))
            db.execute("UPDATE users SET name=?, department=?, enabled=? WHERE id=?",
                       (data.name.strip(),data.department.strip(),data.enabled,uid))
            db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("修改员工",actor["name"],uid))
            if data.password:
                salt=secrets.token_bytes(16)
                db.execute("UPDATE users SET salt=?,digest=? WHERE id=?",(salt,derive(data.password,salt),uid))
            if data.password or not data.enabled:
                db.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
        return {"ok":True}

    @api.get("/organization")
    def organization(request: Request):
        with access(request,manage=False) as (db,_):
            groups={r[0]:[] for r in db.execute("SELECT name FROM departments ORDER BY rowid")}
            for r in db.execute("SELECT name,department,sample FROM users WHERE enabled=1 ORDER BY id"):
                groups.setdefault(r["department"],[]).append({"name":r["name"],"sample":r["sample"]})
            return groups

    @api.post("/departments")
    def department(data: Department, request: Request):
        with access(request,write=True) as (db,_):
            name=data.name.strip()
            if not 1 <= len(name) <= 80:
                raise HTTPException(400,"请填写 1 至 80 字的部门名称")
            if not db.execute("INSERT OR IGNORE INTO departments VALUES(?)",(name,)).rowcount:
                raise HTTPException(409,"部门已存在")
            return {"ok":True}

    @api.get("/employees/template")
    def template(request: Request):
        with access(request):
            return Response(("\ufeff"+",".join(COLUMNS)+"\r\n").encode(),media_type="text/csv",
                headers={"Content-Disposition":'attachment; filename="employees.csv"'})

    @api.post("/employees/import/{action}")
    def batch(action: str, data: Batch, request: Request):
        if action not in ("preview","confirm"):
            raise HTTPException(404)
        confirm=action=="confirm"
        with access(request,write=confirm) as (db,actor):
            reader=csv.DictReader(io.StringIO(data.csv_text.lstrip("\ufeff")),strict=True)
            if reader.fieldnames != list(COLUMNS):
                raise HTTPException(400,"表头应为：姓名、员工编号、部门、角色")
            seen=set()
            existing={r[0] for r in db.execute("SELECT account FROM users")}
            results=[]
            try:
                for number,row in enumerate(reader,2):
                    if number>1001:
                        raise HTTPException(400,"每次最多导入 1000 行")
                    person=Employee(**dict(zip(("name","account","department","role"),[(row[k] or "").strip() for k in COLUMNS])),password=data.password)
                    error=validate(person,allowed(actor),True)
                    if None in row:
                        error="列数不正确"
                    elif person.account in seen or person.account in existing:
                        error="员工编号重复"
                    seen.add(person.account)
                    if confirm and not error:
                        db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("导入员工",actor["name"],person.account))
                        insert(db,person,derive)
                    results.append({"number":number,"name":person.name,"account":person.account,"error":error})
            except csv.Error:
                raise HTTPException(400,"表格格式有误，请使用下载的 CSV 模板")
            if not results:
                raise HTTPException(400,"表格没有员工数据")
            passed=sum(not r["error"] for r in results)
            return {"rows":results,"passed":passed,"skipped":len(results)-passed}
    return api
