"""制度原件、后台解析和制度可见范围。"""
import weknora_search
import base64
import binascii
import re
from contextlib import closing
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile, BadZipFile

from docx import Document
from docx.table import Table
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field
from pypdf import PdfReader

CATEGORIES = ("公司制度","入职指南","报销制度","请假制度","部门制度","福利保障")
MANAGERS = ("HR 管理员","系统管理员")
FIELDS = "id,title,category,scope,version,effective,expires,status,error,filename,replaced_by"


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS policies(
        id INTEGER PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
        scope TEXT NOT NULL, version TEXT NOT NULL, effective TEXT NOT NULL, expires TEXT,
        status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', filename TEXT NOT NULL,
        original BLOB NOT NULL, body TEXT NOT NULL DEFAULT '')""")
    db.execute("UPDATE policies SET status='排队中' WHERE status='解析中'")
    migrate_versions(db)


def migrate_versions(db):
    if "replaced_by" not in {r[1] for r in db.execute("PRAGMA table_info(policies)")}:
        db.execute("ALTER TABLE policies ADD COLUMN replaced_by INTEGER REFERENCES policies(id)")
    # Resolve legacy duplicates by effective date, then upload order for same-day revisions.
    active=list(db.execute("""SELECT id,title,scope,effective FROM policies WHERE status='已发布'
                              ORDER BY effective DESC,id DESC"""))
    latest={}
    for pid,title,scope,effective in active:
        if effective>date.today().isoformat():
            db.execute("UPDATE policies SET status='待生效' WHERE id=?",(pid,))
        elif (title,scope) in latest:
            db.execute("UPDATE policies SET status='已替代',replaced_by=? WHERE id=?",(latest[title,scope],pid))
        else:
            latest[title,scope]=pid
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS policy_one_active ON policies(title,scope)
                  WHERE status='已发布'""")


def activate(db,pid):
    row=db.execute("SELECT title,scope FROM policies WHERE id=?",(pid,)).fetchone()
    db.execute("UPDATE policies SET status='已替代',replaced_by=? WHERE title=? AND scope=? AND status='已发布' AND id<>?",
               (pid,*row,pid))
    db.execute("UPDATE policies SET status='已发布',replaced_by=NULL,error='' WHERE id=?",(pid,))


def activate_due(db):
    today=date.today().isoformat()
    sql="SELECT id FROM policies WHERE status='待生效' AND effective<=? ORDER BY effective,id"
    if not db.execute(sql,(today,)).fetchone():return []
    with db:
        db.execute("BEGIN IMMEDIATE")
        ids=[r[0] for r in db.execute(sql,(today,))]
        for pid in ids:activate(db,pid)
    return ids


def extract(filename, raw):
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        doc = PdfReader(BytesIO(raw))
        if doc.is_encrypted:
            raise ValueError("请先解除 PDF 密码保护")
        paragraphs = [p.extract_text(extraction_mode="layout") or "" for p in doc.pages]
    elif ext == ".docx":
        with ZipFile(BytesIO(raw)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 64*1024*1024:
                raise ValueError("Word 文件解压后过大，请拆分")
        paragraphs = []
        for block in Document(BytesIO(raw)).iter_inner_content():
            if isinstance(block, Table):
                paragraphs.extend(" | ".join(c.text for c in r.cells) for r in block.rows)
            else:
                paragraphs.append(block.text)
    else:
        encoding = "utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
        try:
            value = raw.decode(encoding)
        except UnicodeDecodeError:
            value = raw.decode("gb18030")
        if "\x00" in value:
            raise ValueError("文本含无法识别的字符，请另存为 UTF-8 文本")
        paragraphs = [value]
    body = "\n".join(paragraphs).strip()
    if not body:
        raise ValueError("未提取到文字；扫描件 PDF 请先做文字识别")
    return body


def parse(connect, uid):
    with closing(connect()) as db:
        with db:
            if not db.execute("UPDATE policies SET status='解析中' WHERE id=? AND status='排队中'",(uid,)).rowcount:
                return
        row = db.execute("SELECT filename,original FROM policies WHERE id=?",(uid,)).fetchone()
        try:
            body = extract(*row)
            status,error = "待发布",""
        except Exception as exc:
            status,body = "失败",""
            error = str(exc) if type(exc) is ValueError else "文件损坏或格式无法识别，请核对原件后重试"
        with db:
            db.execute("UPDATE policies SET status=?,error=?,body=? WHERE id=? AND status='解析中'",(status,error,body,uid))


def visibility(actor, manage):
    if not actor or (manage and actor["role"] not in MANAGERS):
        raise HTTPException(403,"当前账号无权访问")
    if manage:
        return "1",()
    today=date.today().isoformat()
    return "status='已发布' AND effective<=? AND (expires IS NULL OR expires>=?) AND scope IN ('全员',?)",(today,today,actor["department"])


class Metadata(BaseModel):
    title: str = Field(min_length=1,max_length=160)
    category: str
    scope: str
    version: str = Field(min_length=1,max_length=64)
    effective: date
    expires: date | None = None


class Upload(Metadata):
    filename: str = Field(min_length=1,max_length=200)
    content: str = Field(max_length=14_000_000)


def metadata(db,data):
    if not data.title.strip() or not data.version.strip() or data.category not in CATEGORIES:
        raise HTTPException(400,"请填写名称、分类和版本")
    if data.scope!="全员" and not db.execute("SELECT 1 FROM departments WHERE name=?",(data.scope,)).fetchone():
        raise HTTPException(400,"请选择有效部门")
    if data.expires and data.expires<data.effective:
        raise HTTPException(400,"截止日期必须在生效日期当天或以后")
    return (data.title.strip(),data.category,data.scope,data.version.strip(),data.effective.isoformat(),data.expires.isoformat() if data.expires else None)


def router(connect,current):
    api=APIRouter(prefix="/api/policies")

    def permitted(db,request,manage):
        return visibility(current(db,request),manage)

    def find(db,request,uid,manage,columns):
        rule,args=permitted(db,request,manage)
        row=db.execute(f"SELECT {columns} FROM policies WHERE id=? AND {rule}",(uid,*args)).fetchone()
        if not row:
            raise HTTPException(404,"找不到可查看的制度")
        return row

    @api.get("")
    def listing(request: Request, manage: bool=False):
        with closing(connect()) as db:
            rule,args=permitted(db,request,manage)
            return {"items":[dict(r) for r in db.execute(f"SELECT {FIELDS} FROM policies WHERE {rule} ORDER BY id DESC",args)],
                    "categories":CATEGORIES,"departments":[r[0] for r in db.execute("SELECT name FROM departments")]}

    @api.get("/{uid:int}")
    def detail(uid:int,request:Request,manage:bool=False):
        with closing(connect()) as db:
            row=dict(find(db,request,uid,manage,FIELDS+",body"))
            header=re.search(r"(?m)^-\s*版本[：:]\s*([^\r\n]+)",row["body"])
            row["source_version"]=header.group(1).strip() if header else None
            return row

    @api.get("/{uid:int}/download")
    def download(uid:int,request:Request,manage:bool=False):
        with closing(connect()) as db:
            row=find(db,request,uid,manage,"filename,original")
            return Response(row["original"],media_type="application/octet-stream",headers={
                "Content-Disposition":"attachment; filename*=UTF-8''"+quote(row["filename"],safe="")})

    @api.post("")
    def upload(data:Upload,request:Request,tasks:BackgroundTasks):
        with closing(connect()) as db,db:
            permitted(db,request,True)
            values=metadata(db,data)
            if Path(data.filename).suffix.lower() not in (".pdf",".docx",".md",".txt"):
                raise HTTPException(400,"请选择 PDF、DOCX 或文本文件")
            try:
                raw=base64.b64decode(data.content,validate=True)
            except binascii.Error:
                raise HTTPException(400,"文件编码无效")
            if not raw or len(raw)>10*1024*1024:
                raise HTTPException(400,"请选择 10 MB 以内的非空文件")
            uid=db.execute("""INSERT INTO policies(title,category,scope,version,effective,expires,status,filename,original)
                VALUES(?,?,?,?,?,?,'排队中',?,?)""",(*values,data.filename,raw)).lastrowid
            db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("上传制度",current(db,request)["name"],uid))
        tasks.add_task(parse,connect,uid)
        return {"id":uid,"status":"排队中"}

    @api.post("/{uid:int}/metadata")
    def update(uid:int,data:Metadata,request:Request):
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            old=find(db,request,uid,True,"id,status")
            if old["status"]=="已替代":raise HTTPException(409,"此版本已归档")
            if old["status"]=="已发布" and db.execute("SELECT 1 FROM policies WHERE title=? AND scope=? AND status='已发布' AND id<>?",(data.title.strip(),data.scope,uid)).fetchone():
                raise HTTPException(409,"目标名称和范围已有已发布版本，请通过新版发布完成替代")
            db.execute("UPDATE policies SET title=?,category=?,scope=?,version=?,effective=?,expires=? WHERE id=?",(*metadata(db,data),uid))
            return {"ok":True}

    @api.post("/{uid:int}/{operation}")
    def transition(uid:int,operation:str,request:Request,tasks:BackgroundTasks):
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=find(db,request,uid,True,"status,effective")
            rules={"publish":(("待发布","已下架"),"已发布"),"withdraw":(("已发布","待生效"),"已下架"),"retry":(("失败",),"排队中")}
            if operation not in rules or row["status"] not in rules[operation][0]:
                raise HTTPException(409,"当前状态无法执行此操作，请刷新")
            if operation=="publish":
                from policy_conflicts import guard
                guard(db,uid)
            if operation in ("publish","withdraw"):
                db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",({"publish":"发布制度","withdraw":"下架制度"}[operation],current(db,request)["name"],uid))
            status=rules[operation][1]
            if operation=="publish" and row["effective"]<=date.today().isoformat():
                activate(db,uid)
            else:
                if operation=="publish":status="待生效"
                db.execute("UPDATE policies SET status=?,error='' WHERE id=?",(status,uid))
        if operation=="retry":
            tasks.add_task(parse,connect,uid)
        if operation=="publish" and weknora_search.configured():
            tasks.add_task(weknora_search.after_publish,connect,uid)
        return {"status":status}
    return api
