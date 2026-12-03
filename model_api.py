"""Saved chat-model settings and a server-side connection check."""
import ctypes
from ctypes import wintypes
from contextlib import closing
from decimal import Decimal
from http.client import HTTPConnection, HTTPSConnection, HTTPException as ProtocolError
import json
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, ValidationError


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(value, decrypt=False):
    """Windows DPAPI binds the ciphertext to the signed-in Windows user."""
    buf = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    source, output = Blob(len(value), buf), Blob()
    crypt = ctypes.windll.crypt32
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise HTTPException(400, "无法读取或保存本机凭据，请使用原 Windows 用户或重新填写密钥")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


class Settings(BaseModel):
    endpoint: str = Field(max_length=2048)
    model: str = Field(max_length=200)
    key: SecretStr = SecretStr("")
    temperature: Decimal = Field(ge=0, le=1, multiple_of=Decimal("0.1"))
    max_tokens: int = Field(ge=512, le=6000)


def address(value):
    value = value.strip().rstrip("/")
    parts = urlsplit(value)
    if (not parts.hostname or parts.username is not None or parts.password is not None or
            parts.query or parts.fragment or any(ord(c) < 33 for c in value) or
            not (parts.scheme == "https" or (parts.scheme == "http" and
                 parts.hostname in ("localhost", "127.0.0.1", "::1")))):
        raise ValueError
    if parts.port == 0:
        raise ValueError
    return value


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS model_settings(
        id INTEGER PRIMARY KEY CHECK(id=1), endpoint TEXT NOT NULL, model TEXT NOT NULL,
        credential BLOB NOT NULL, temperature REAL NOT NULL, max_tokens INTEGER NOT NULL,
        version INTEGER NOT NULL, verified INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS operation_audit(
        id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL, actor_name TEXT NOT NULL,
        action TEXT NOT NULL, version INTEGER NOT NULL,
        stamp TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')))""")


def public(db):
    row = db.execute("""SELECT endpoint,model,temperature,max_tokens,version,verified
                         FROM model_settings WHERE id=1""").fetchone()
    return dict(row) if row else dict(endpoint="", model="", temperature=0.2,
                                      max_tokens=1024, version=0, verified=0)


def completion(row, messages, *, structured=False):
    parts = urlsplit(row["endpoint"])
    path = parts.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    connection = (HTTPSConnection if parts.scheme=="https" else HTTPConnection)(
        parts.hostname, parts.port, timeout=90 if structured else 25)
    payload = {"model":row["model"], "temperature":row["temperature"],
               "max_tokens":row["max_tokens"], "stream":False,
               "messages":messages}
    if structured:
        payload["response_format"]={"type":"json_object"}
        if parts.hostname=="api.deepseek.com":
            payload["thinking"]={"type":"disabled"}
    started = time.monotonic()
    key = protect(row["credential"], decrypt=True).decode()
    try:
        connection.request("POST", path, json.dumps(payload).encode(), {
            "Content-Type":"application/json","Authorization":"Bearer "+key})
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            message = {401:"密钥无效，请检查模型服务密钥",403:"访问被拒绝，请检查密钥及模型权限",
                       404:"未找到接口或模型，请核对接口地址和模型名称",
                       400:"模型服务拒绝请求，请核对模型名称、随机度及长度参数",
                       429:"模型服务限流或额度不足，请检查额度后重试"}
            raise HTTPException(400,message.get(response.status,"模型服务返回异常，请检查服务状态和接口地址"))
        raw = response.read(1_048_577)
        if len(raw)>1_048_576:
            raise ValueError
        result = json.loads(raw)
        answer = result["choices"][0]["message"]["content"]
        if not isinstance(answer,str) or not answer.strip():
            raise ValueError
        usage = (result.get("usage") or {}).get("total_tokens")
        return {"answer":answer,"model":result.get("model") or row["model"],"milliseconds":round((time.monotonic()-started)*1000),
                "tokens":usage if type(usage) is int and usage>=0 else None}
    except (OSError,ProtocolError):
        raise HTTPException(400,"无法连接模型服务，请检查地址、网络、证书和服务状态")
    except (ValueError,KeyError,IndexError,TypeError,AttributeError):
        raise HTTPException(400,"模型服务未返回有效的对话结果，请检查接口兼容性")
    finally:
        connection.close()


def probe(row):
    result=completion(row,[{"role":"user","content":"连接测试，请只回复 OK。"}])
    return {k:result[k] for k in ("milliseconds","tokens")}


def router(connect,current):
    api = APIRouter(prefix="/api/model")

    def admin(db,request):
        actor = current(db,request)
        if not actor or actor["role"]!="系统管理员":
            raise HTTPException(403,"仅系统管理员可管理模型连接")
        return actor

    @api.get("")
    def read(request:Request):
        with closing(connect()) as db:
            admin(db,request)
            return public(db)

    @api.post("")
    async def save(request:Request):
        with closing(connect()) as db:
            admin(db,request)
        try:
            data = Settings(**await request.json())
            endpoint = address(data.endpoint)
            key = data.key.get_secret_value().strip()
            if not data.model.strip() or (key and (not key.isascii() or not key.isprintable())):
                raise ValueError
        except (ValidationError,TypeError,ValueError):
            raise HTTPException(400,"请检查接口地址、模型名称、密钥、随机度和回答长度。远程接口须使用 HTTPS。")
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            actor = admin(db,request)
            old = db.execute("SELECT * FROM model_settings WHERE id=1").fetchone()
            if not key and (not old or urlsplit(old["endpoint"]).netloc!=urlsplit(endpoint).netloc or
                            urlsplit(old["endpoint"]).scheme!=urlsplit(endpoint).scheme):
                raise HTTPException(400,"首次配置或更换服务地址时，请填写该服务的密钥")
            encrypted = protect(key.encode()) if key else old["credential"]
            version = old["version"]+1 if old else 1
            db.execute("INSERT OR REPLACE INTO model_settings VALUES(1,?,?,?,?,?,?,0)",
                       (endpoint,data.model.strip(),encrypted,float(data.temperature),data.max_tokens,version))
            db.execute("INSERT INTO operation_audit(actor_id,actor_name,action,version) VALUES(?,?,?,?)",
                       (actor["id"],actor["name"],"保存模型配置",version))
            return public(db)

    @api.post("/test")
    def test(request:Request):
        with closing(connect()) as db:
            admin(db,request)
            row = db.execute("SELECT * FROM model_settings WHERE id=1").fetchone()
            if not row:
                raise HTTPException(400,"请先保存模型配置")
            try:
                result = probe(row)
            except HTTPException:
                with db:
                    db.execute("UPDATE model_settings SET verified=0 WHERE version=?",(row["version"],))
                raise
            with db:
                if not db.execute("UPDATE model_settings SET verified=1 WHERE version=?",(row["version"],)).rowcount:
                    raise HTTPException(409,"配置已更新，请测试最新版本")
            return {**result,"version":row["version"]}
    return api
