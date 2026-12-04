"""飞书企业自建应用登录。仅使用服务端核实的 Open ID 匹配已有账号。"""
import json
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from http.client import HTTPSConnection, HTTPException as HTTPError
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, HTMLResponse
from pydantic import BaseModel, Field, SecretStr

from model_api import protect


def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS fs_app(id INTEGER PRIMARY KEY, app TEXT NOT NULL, secret BLOB NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS fs_binding(app TEXT, identity TEXT, employee INTEGER, PRIMARY KEY(app,identity), UNIQUE(app,employee))")
    db.execute("CREATE TABLE IF NOT EXISTS fs_flow(state TEXT PRIMARY KEY, browser TEXT, app TEXT, expires INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS fs_sessions(token TEXT PRIMARY KEY,app TEXT,identity TEXT)")


class Settings(BaseModel):
    app: str = Field(pattern=r"^cli_[A-Za-z0-9]+$",max_length=100)
    secret: SecretStr


class Binding(BaseModel):
    identity: str = Field(pattern=r"^ou_[a-zA-Z0-9]+$",max_length=150)
    employee: int


def provider(path, payload=None, token=None):
    conn=HTTPSConnection("open.feishu.cn",timeout=10)
    try:
        headers={"Content-Type":"application/json"}
        if token:headers["Authorization"]="Bearer "+token
        conn.request("POST" if payload else "GET",path,json.dumps(payload) if payload else None,headers)
        response=conn.getresponse()
        if response.status!=200:raise ValueError()
        return json.loads(response.read())
    finally:
        conn.close()


def verified_identity(config,code,redirect):
    try:
        grant=provider("/open-apis/authen/v2/oauth/token",dict(grant_type="authorization_code",client_id=config["app"],
            client_secret=protect(config["secret"],decrypt=True).decode(),code=code,redirect_uri=redirect))
        profile=provider("/open-apis/authen/v1/user_info",token=grant["access_token"])
        if profile.get("code")!=0:raise ValueError()
        return profile["data"]["open_id"]
    except (KeyError,ValueError,TypeError,OSError,HTTPError):
        raise HTTPException(403,"飞书授权验证失败，请重新从登录页进入")


def router(connect,current,login_session):
    api=APIRouter()
    @contextmanager
    def admin(request):
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            user=current(db,request)
            if not user or user["role"]!="系统管理员":raise HTTPException(403,"仅系统管理员可配置飞书")
            yield db

    def config(db):
        row=db.execute("SELECT * FROM fs_app WHERE id=1").fetchone()
        if not row:raise HTTPException(409,"请先由系统管理员保存飞书企业应用配置")
        return row

    @api.get("/api/feishu")
    def settings(request:Request):
        with admin(request) as db:
            row=db.execute("SELECT app FROM fs_app").fetchone()
            app=row[0] if row else ""
            bindings=db.execute("""SELECT b.identity,b.employee,u.name,u.account FROM fs_binding b JOIN users u ON b.employee=u.id
                WHERE b.app=? ORDER BY u.name""",(app,))
            return dict(app=app,bindings=[dict(r) for r in bindings],callback=str(request.url_for("feishu_callback")))

    @api.post("/api/feishu")
    def save(data:Settings,request:Request):
        with admin(request) as db:
            row=db.execute("SELECT * FROM fs_app").fetchone()
            key=data.secret.get_secret_value().strip()
            if not key and (not row or row["app"]!=data.app):raise HTTPException(400,"首次配置或更换应用时请填写密钥")
            if row and row["app"]!=data.app and db.execute("SELECT 1 FROM fs_binding WHERE app=?",(row["app"],)).fetchone():
                raise HTTPException(409,"请先解除原应用的身份绑定")
            secret=protect(key.encode()) if key else row["secret"]
            db.execute("INSERT OR REPLACE INTO fs_app VALUES(1,?,?)",(data.app,secret))
            db.execute("DELETE FROM fs_flow")
            return {"ok":True}

    @api.post("/api/feishu/bind")
    def bind(data:Binding,request:Request):
        with admin(request) as db:
            app=config(db)["app"]
            if not db.execute("SELECT 1 FROM users WHERE id=? AND enabled=1",(data.employee,)).fetchone():raise HTTPException(400,"请选择已启用的员工")
            try:db.execute("INSERT INTO fs_binding VALUES(?,?,?)",(app,data.identity,data.employee))
            except sqlite3.IntegrityError:raise HTTPException(409,"身份或员工已有绑定，请先核实并解除原绑定")
            return {"ok":True}

    @api.post("/api/feishu/unbind")
    def unbind(data:Binding,request:Request):
        with admin(request) as db:
            app=config(db)["app"]
            if not db.execute("DELETE FROM fs_binding WHERE app=? AND identity=? AND employee=?",(app,data.identity,data.employee)).rowcount:
                raise HTTPException(409,"绑定已变化，请刷新")
            db.execute("DELETE FROM sessions WHERE token IN (SELECT token FROM fs_sessions WHERE app=? AND identity=?)",(app,data.identity))
            db.execute("DELETE FROM fs_sessions WHERE app=? AND identity=?",(app,data.identity))
            return {"ok":True}

    @api.get("/feishu")
    def start(request:Request):
        with closing(connect()) as db,db:
            row=db.execute("SELECT app FROM fs_app").fetchone()
            if not row:return HTMLResponse('<meta charset=utf-8><p>飞书接入尚未配置，请联系系统管理员。</p><a href="/">返回门户首页</a>')
            state=secrets.token_urlsafe(32)
            browser=secrets.token_urlsafe(32)
            db.execute("DELETE FROM fs_flow WHERE expires<=?",(time.time(),))
            db.execute("INSERT INTO fs_flow VALUES(?,?,?,?)",(state,browser,row[0],int(time.time())+300))
            query=urlencode(dict(client_id=row[0],response_type="code",redirect_uri=str(request.url_for("feishu_callback")),state=state))
            response=RedirectResponse("https://accounts.feishu.cn/open-apis/authen/v1/authorize?"+query)
            response.set_cookie("fs_browser",browser,httponly=True,samesite="lax",max_age=300,path="/feishu")
            return response

    @api.get("/feishu/callback")
    def feishu_callback(request:Request,state:str="",code:str=""):
        with closing(connect()) as db:
            with db:
                row=config(db)
                if not code or not db.execute("DELETE FROM fs_flow WHERE state=? AND browser=? AND app=? AND expires>?",
                    (state,request.cookies.get("fs_browser",""),row["app"],time.time())).rowcount:
                    raise HTTPException(403,"授权已失效，请重新从登录页进入")
            identity=verified_identity(row,code,str(request.url_for("feishu_callback")))
            with db:
                db.execute("BEGIN IMMEDIATE")
                if dict(config(db))!=dict(row):raise HTTPException(409,"应用配置已变化，请重新登录")
                user=db.execute("""SELECT u.id FROM users u JOIN fs_binding b ON b.employee=u.id
                    WHERE b.app=? AND b.identity=? AND u.enabled=1""",(row["app"],identity)).fetchone()
                if not user:raise HTTPException(403,"此飞书身份未绑定启用的员工账号，请联系系统管理员")
                response=RedirectResponse("/",status_code=303)
                session=login_session(db,user["id"],response=response,feishu_identity=(row["app"],identity))
                session.delete_cookie("fs_browser",path="/feishu")
                return session
    return api
