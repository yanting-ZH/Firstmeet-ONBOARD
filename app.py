from contextlib import asynccontextmanager, closing
from hashlib import scrypt, sha256
from pathlib import Path
import hmac
import os
import secrets
import sqlite3
import time
import webbrowser
import errno
import socket
from http.client import HTTPConnection, HTTPException as HTTPClientError

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn
import directory_api
import policy_api
import leave_api
import guide_api
import academy_api
import feishu_api
import model_api
import assistant_api
import service_api
import workflow_api
import developer_api
import governance
import asyncio

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("ONBOARD_DB", ROOT / "data" / "onboard.sqlite"))
ROLES = ("员工", "HR 管理员", "产品运营", "系统管理员")


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


@asynccontextmanager
async def lifespan(application):
    DB.parent.mkdir(exist_ok=True, parents=True)
    with closing(connect()) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, account TEXT UNIQUE NOT NULL,
            department TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('员工','HR 管理员','产品运营','系统管理员')),
            enabled INTEGER NOT NULL DEFAULT 1, salt BLOB NOT NULL, digest BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
        """)
        with db:
            db.execute("BEGIN IMMEDIATE")
            directory_api.migrate(db)
            policy_api.migrate(db)
            leave_api.migrate(db)
            feishu_api.migrate(db)
            model_api.migrate(db)
            assistant_api.migrate(db)
            service_api.migrate(db)
            workflow_api.migrate(db)
            developer_api.migrate(db)
            governance.migrate(db)
            db.execute("""CREATE TABLE IF NOT EXISTS workspace_audit(id INTEGER PRIMARY KEY, action TEXT NOT NULL, actor TEXT NOT NULL, target TEXT NOT NULL, stamp TEXT DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')))""")
        pending = [r[0] for r in db.execute("SELECT id FROM policies WHERE status='排队中'")]

    async def recover():
        for uid in pending:
            await asyncio.to_thread(policy_api.parse,connect,uid)

    recovery = asyncio.create_task(recover())
    try:
        yield
    finally:
        await recovery


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")


def derive(password, salt):
    return scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)


def token_key(token):
    return sha256(token.encode()).hexdigest()


def current(db, request):
    return db.execute("""SELECT u.* FROM users u JOIN sessions s ON u.id=s.user_id
        WHERE s.token=? AND s.expires>? AND u.enabled=1""",
        (token_key(request.cookies.get("sid", "")), time.time())).fetchone()


def login_session(db, uid, response=None, feishu_identity=None):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
    db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_key(token), uid, time.time()+28800))
    if feishu_identity:
        db.execute("DELETE FROM fs_sessions WHERE token NOT IN (SELECT token FROM sessions)")
        db.execute("INSERT INTO fs_sessions VALUES(?,?,?)",(token_key(token),*feishu_identity))
    if response is None:response = JSONResponse({"ok": True})
    response.set_cookie("sid", token, httponly=True, samesite="strict", max_age=28800)
    return response


class Credentials(BaseModel):
    account: str = Field(max_length=120)
    password: str = Field(max_length=512)


class Setup(Credentials):
    name: str = Field(max_length=80)


class Login(Credentials):
    management: bool


class Change(BaseModel):
    old: str = Field(max_length=512)
    new: str = Field(max_length=512)


@app.middleware("http")
async def local_access(request, call_next):
    host = request.url.hostname
    origin = request.headers.get("origin")
    if host not in ("localhost", "127.0.0.1",getattr(app.state,"demo_host","127.0.0.1")) or (request.method == "POST" and
            (origin and origin != str(request.base_url).rstrip("/") or
             request.headers.get("content-type", "").split(";")[0] != "application/json")):
        return JSONResponse({"detail":"访问被拒绝"}, status_code=403)
    if (request.method=="GET" and request.url.path.startswith("/api/")) or request.url.path=="/api/assistant/ask":
        def refresh_due():
            with closing(connect()) as db:return policy_api.activate_due(db)
        activated=await asyncio.to_thread(refresh_due)
        if activated and policy_api.weknora_search.configured():
            for pid in activated:await asyncio.to_thread(policy_api.weknora_search.after_publish,connect,pid)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def portal():
    return FileResponse(ROOT / "assets" / "portal.html")


@app.get("/learning")
@app.get("/academy")
def academy():
    return FileResponse(ROOT/"assets"/"academy.html")


@app.get("/guide")
def guide():
    return FileResponse(ROOT/"assets"/"guide.html")


@app.get("/api/audit")
def audit_events(request:Request):
    with closing(connect()) as db:
        actor=current(db,request)
        if not actor or actor["role"]!="系统管理员": raise HTTPException(403,"仅系统管理员可查看操作审计")
        return [dict(row) for row in db.execute("""SELECT action,actor,target,stamp FROM workspace_audit
            UNION ALL SELECT CASE WHEN action LIKE '发布 v%' THEN '发布提示词' ELSE '修改模型配置' END,
            actor_name,'版本 '||version,stamp FROM operation_audit WHERE action LIKE '发布 v%' OR action='保存模型配置'
            ORDER BY stamp DESC""")]


@app.get("/assistant")
@app.get("/employee")
@app.get("/hr")
@app.get("/operations")
def index(request:Request):
    if request.url.path=="/employee" and request.query_params.get("page") in (None,"chat"):
        return RedirectResponse("/assistant")
    allowed={"/hr":"HR 管理员","/operations":"产品运营"}
    with closing(connect()) as db:
        user=current(db,request)
        role=allowed.get(request.url.path)
        if user and role and user["role"] not in (role,"系统管理员"):
            return FileResponse(ROOT/"assets"/"portal.html",status_code=403)
    return FileResponse(ROOT / "assets" / "index.html")


@app.get("/api/state")
def state(request: Request):
    with closing(connect()) as db:
        row = current(db, request)
        return {"demo":getattr(app.state,"demo",False),"setup": not db.execute("SELECT 1 FROM users LIMIT 1").fetchone(),
                "user": {k:row[k] for k in ("id","name","department","role")} if row else None}


@app.post("/api/setup")
def setup(data: Setup):
    if not data.name.strip() or not data.account.strip() or len(data.password)<10:
        raise HTTPException(400, "请填写姓名和账号，密码至少 10 位")
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(403, "工作空间已创建")
        salt = secrets.token_bytes(16)
        uid = db.execute("""INSERT INTO users(name,account,department,role,salt,digest)
            VALUES(?,?,'系统管理','系统管理员',?,?)""",
            (data.name.strip(),data.account.strip(),salt,derive(data.password,salt))).lastrowid
        db.execute("INSERT OR IGNORE INTO departments VALUES('系统管理')")
        return login_session(db, uid)


@app.post("/api/login")
def login(data: Login):
    with closing(connect()) as db, db:
        row = db.execute("SELECT * FROM users WHERE account=?", (data.account.strip(),)).fetchone()
        digest = derive(data.password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(digest,row["digest"]) or not row["enabled"] or (row["role"]!="员工") != data.management:
            raise HTTPException(401, "登录失败，请核对登录入口和账号凭据")
        return login_session(db,row["id"])


@app.get("/api/overview")
def overview(request: Request, management: bool):
    with closing(connect()) as db:
        row = current(db, request)
        if not row or (row["role"]!="员工") != management:
            raise HTTPException(403, "当前账号无权访问此工作台")
        return {"welcome": f"欢迎回来，{row['name']}。"}


@app.post("/api/password")
def password(request: Request, data: Change):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = current(db,request)
        if not row or not hmac.compare_digest(row["digest"],derive(data.old,row["salt"])):
            raise HTTPException(403,"请核对当前密码")
        if len(data.new)<10:
            raise HTTPException(400,"新密码至少 10 位")
        salt = secrets.token_bytes(16)
        db.execute("UPDATE users SET salt=?,digest=? WHERE id=?", (salt,derive(data.new,salt),row["id"]))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        return login_session(db,row["id"])


@app.post("/api/logout")
def logout(request: Request):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM sessions WHERE token=?", (token_key(request.cookies.get("sid","")),))
    response = JSONResponse({"ok":True})
    response.delete_cookie("sid")
    return response


app.include_router(governance.router(connect,current))
app.include_router(developer_api.router(connect,current))
app.include_router(service_api.router(connect,current))
app.include_router(assistant_api.router(connect,current))
app.include_router(guide_api.router(connect,current))
app.include_router(academy_api.router(connect,current))
app.include_router(feishu_api.router(connect,current,login_session))
app.include_router(model_api.router(connect,current))
app.include_router(leave_api.router(connect,current))
app.include_router(policy_api.router(connect,current))
app.include_router(directory_api.router(connect, current, derive, ROLES))


def existing_workspace(port):
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/")
        response = connection.getresponse()
        header=response.read(4096)
        return response.status==200 and any(title.encode() in header for title in ("<title>初见 · 企业员工服务</title>","<title>初见 · 工作空间</title>"))
    except (OSError, HTTPClientError):
        return False
    finally:
        connection.close()


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            webbrowser.open(f"http://127.0.0.1:{self.config.port}")


def launch():
    for port in (8765, *range(8768, 8778)):
        with socket.socket() as listener:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                listener.bind(("127.0.0.1", port))
            except OSError as error:
                if error.errno not in (errno.EADDRINUSE, errno.EACCES, 10048, 10013):
                    raise
                if existing_workspace(port):
                    print(f"初见已在运行，正在打开 http://127.0.0.1:{port}")
                    webbrowser.open(f"http://127.0.0.1:{port}")
                    return
                continue
            print(f"初见工作空间：http://127.0.0.1:{port}", flush=True)
            LocalServer(uvicorn.Config(app, host="127.0.0.1", port=port)).run(sockets=[listener])
            return
    raise SystemExit("本机启动端口均不可用，请关闭闲置服务后重试。")


if __name__ == "__main__":
    launch()
