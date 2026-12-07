"""独立演示入口。每次启动新建临时数据库，关闭后重置。"""
import argparse
import ipaddress
import os
import secrets
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from fastapi import HTTPException
from pydantic import BaseModel
import app

ACCOUNTS={"employee":("小林","员工"),"hr":("小周","HR 管理员"),"operations":("小陈","产品运营")}
class Entry(BaseModel):
    space:str

def build(folder):
    app.DB=Path(folder)/"demo.sqlite"
    if app.DB.exists():raise RuntimeError("演示环境需要新的临时目录")
    os.environ.pop("WEKNORA_API_KEY",None)
    app.app.state.demo=True
    original=app.app.router.lifespan_context
    from contextlib import asynccontextmanager
    @asynccontextmanager
    async def lifespan(application):
        async with original(application):
            with closing(app.connect()) as db,db:
                for space,(name,role) in ACCOUNTS.items():
                    person=app.directory_api.Employee(name=name,role=role,department="产品部",account="demo-"+space,password=secrets.token_urlsafe(24))
                    app.directory_api.insert(db,person,app.derive,True)
                uid=db.execute("SELECT id FROM users WHERE account='demo-employee'").fetchone()[0]
                db.execute("INSERT INTO leave_entries(employee,year,units,reason) VALUES(?,?,?,?)",(uid,date.today().year,750,"演示期初余额"))
                for file in sorted((app.ROOT/"samples").glob("*.md")):
                    raw=file.read_bytes();body=raw.decode("utf-8-sig")
                    scope=next(s.split("：",1)[1] for s in body.splitlines() if s.startswith("- 适用范围："))
                    db.execute("""INSERT INTO policies(title,scope,category,version,effective,status,filename,original,body)
                        VALUES(?,?,?,'2.0','2020-01-01','已发布',?,?,?)""",(file.stem,scope,"公司制度",file.name,raw,body))
            yield
    app.app.router.lifespan_context=lifespan
    @app.app.post("/api/demo/enter")
    def enter(data:Entry):
        if data.space not in ACCOUNTS:raise HTTPException(400,"无此演示角色")
        with closing(app.connect()) as db,db:
            row=db.execute("SELECT id FROM users WHERE account=? AND role=? AND enabled=1",("demo-"+data.space,ACCOUNTS[data.space][1])).fetchone()
            if not row:raise HTTPException(403,"演示账号已停用，请重新启动演示")
            return app.login_session(db,row["id"])
    return app.app

if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("--host",default="127.0.0.1",help="如需同网段访问，指定本机的局域网 IPv4 地址")
    args.add_argument("--port",default=8779,type=int)
    options=args.parse_args();ip=ipaddress.IPv4Address(options.host)
    if not (ip.is_loopback or ip.is_private) or ip.is_unspecified:args.error("请选择具体的本机内网地址")
    with TemporaryDirectory(prefix="firstmeet-demo-") as folder:
        demo=build(folder);demo.state.demo_host=str(ip)
        print(f"初见演示 http://{ip}:{options.port}/employee · 关闭并重新启动即可重置",flush=True)
        uvicorn.run(demo,host=str(ip),port=options.port)
