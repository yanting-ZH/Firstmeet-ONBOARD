"""Append-only annual leave ledger. Store days as integer hundredths."""
import csv
import io
import re
from contextlib import closing, contextmanager
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from directory_api import MANAGERS

HEADER = ["员工编号", "年度", "剩余年假（天）"]


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS leave_entries(
        id INTEGER PRIMARY KEY, employee INTEGER NOT NULL REFERENCES users(id),
        year INTEGER NOT NULL, units INTEGER NOT NULL, reason TEXT NOT NULL,
        stamp TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        actor INTEGER, request_id TEXT UNIQUE)""")
    db.execute("CREATE INDEX IF NOT EXISTS leave_by_employee ON leave_entries(employee, year)")
    for verb in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS leave_no_{verb} BEFORE {verb} ON leave_entries
                       BEGIN SELECT RAISE(ABORT,'流水不可修改'); END""")
    people = db.execute("SELECT id FROM users WHERE sample=1 ORDER BY id").fetchall()
    for index, person in enumerate(people):
        uid = person["id"]
        if db.execute("SELECT 1 FROM leave_entries WHERE employee=? AND year=2026",(uid,)).fetchone():
            continue
        balance = 250 + 50 * index
        db.executemany("INSERT INTO leave_entries(employee,year,units,reason,stamp) VALUES(?,2026,?,?,?)", [
            (uid,balance+100,"示例：年初发放","2026-01-01T01:00:00Z"),
            (uid,-100,"示例：已休 1 天","2026-04-08T02:00:00Z")])


def units(raw):
    if not re.fullmatch(r"[+-]?\d{1,7}(?:\.\d{1,2})?",raw.strip()):
        raise ValueError("天数请填写数字，最多保留两位小数")
    return int(Decimal(raw.strip())*100)


def year_number(raw):
    if not re.fullmatch(r"[1-9]\d{3}",raw.strip()):
        raise ValueError("年度应为四位数字")
    return int(raw)


class Adjustment(BaseModel):
    employee: int
    year: str
    days: str
    reason: str = Field(max_length=500)
    request_id: UUID


class ImportFile(BaseModel):
    text: str = Field(max_length=2_000_000)
    snapshot: dict[str,int] | None = None


def router(connect,current):
    api=APIRouter(prefix="/api/leave")

    @contextmanager
    def access(request, manage=False, write=False):
        with closing(connect()) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            actor=current(db,request)
            if not actor or (manage and actor["role"] not in MANAGERS):
                raise HTTPException(403,"无权查看或调整这份年假台账")
            yield db,actor

    @api.get("")
    def balances(request:Request,manage:bool=False):
        with access(request,manage) as (db,actor):
            where,args=("",()) if manage else ("WHERE u.id=?",(actor["id"],))
            rows=db.execute(f"""SELECT u.name,u.account,u.id AS employee,l.year,
                SUM(units) AS units,MAX(stamp) AS stamp,COUNT(*) AS entries
                FROM users u JOIN leave_entries l ON u.id=l.employee {where}
                GROUP BY u.id,l.year ORDER BY l.year DESC,u.id""",args)
            return {"rows":[dict(r) for r in rows],"people":[dict(r) for r in db.execute(
                "SELECT id,name,account FROM users ORDER BY id")] if manage else []}

    @api.get("/history/{employee}/{year}")
    def history(employee:int,year:int,request:Request):
        with access(request) as (db,actor):
            if actor["id"]!=employee and actor["role"] not in MANAGERS:
                raise HTTPException(403,"仅可查看本人流水")
            return [dict(r) for r in db.execute("""SELECT stamp,reason,units FROM leave_entries
                WHERE employee=? AND year=? ORDER BY stamp DESC,id DESC""",(employee,year))]

    @api.post("/adjust")
    def adjust(data:Adjustment,request:Request):
        with access(request,True,True) as (db,actor):
            try:
                amount,year=units(data.days),year_number(data.year)
            except ValueError as exc:
                raise HTTPException(400,str(exc))
            if not amount or not data.reason.strip():
                raise HTTPException(400,"请填写非零变动天数和调整原因")
            if not db.execute("SELECT id FROM users WHERE id=?",(data.employee,)).fetchone():
                raise HTTPException(400,"找不到该员工")
            values=(data.employee,year,amount,data.reason.strip(),actor["id"])
            key=str(data.request_id)
            previous=db.execute("SELECT employee,year,units,reason,actor FROM leave_entries WHERE request_id=?",(key,)).fetchone()
            if previous and tuple(previous)!=values:
                raise HTTPException(409,"本次调整已保存，请重新打开调整窗口")
            if not previous:
                db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("调整年假",actor["name"],f"{data.employee}/{year}"))
                db.execute("INSERT INTO leave_entries(employee,year,units,reason,actor,request_id) VALUES(?,?,?,?,?,?)",(*values,key))
        return {"ok":True}

    @api.get("/template")
    def template(request:Request):
        with access(request,True):
            return Response(("\ufeff"+",".join(HEADER)+"\r\n").encode(),media_type="text/csv",
                headers={"Content-Disposition":'attachment; filename="leave-balances.csv"'})

    @api.post("/import/{mode}")
    def reconcile(mode:str,data:ImportFile,request:Request):
        if mode not in ("preview","confirm"):
            raise HTTPException(404)
        confirm=mode=="confirm"
        with access(request,True,confirm) as (db,actor):
            people={r["account"]:r["id"] for r in db.execute("SELECT account,id FROM users")}
            results,snapshot,seen=[],{},set()
            reader=csv.reader(io.StringIO(data.text.lstrip("\ufeff")),strict=True)
            try:
                if next(reader,[])!=HEADER:
                    raise HTTPException(400,"请使用年假余额模板的三列表头")
                for line,cols in enumerate(reader,2):
                    if line>1001:
                        raise HTTPException(400,"每批最多 1000 行")
                    item={"line":line,"account":cols[0].strip() if cols else "","error":""}
                    results.append(item)
                    try:
                        if len(cols)!=3 or item["account"] not in people:
                            raise ValueError("列数有误或员工编号不存在")
                        employee=people[item["account"]]
                        year,target=year_number(cols[1]),units(cols[2])
                        key=(employee,year)
                        if key in seen:
                            raise ValueError("该员工年度重复")
                        seen.add(key)
                        old,last=db.execute("SELECT COALESCE(SUM(units),0),COALESCE(MAX(id),0) FROM leave_entries WHERE employee=? AND year=?",key).fetchone()
                        snapshot[str(line)]=last
                        item.update(year=year,old=old if last else None,target=target,delta=target-old)
                        if confirm and (target!=old or not last):
                            db.execute("INSERT INTO workspace_audit(action,actor,target) VALUES(?,?,?)",("导入年假",actor["name"],f"{employee}/{year}"))
                            db.execute("INSERT INTO leave_entries(employee,year,units,reason,actor) VALUES(?,?,?,?,?)",(*key,target-old,"对账调整",actor["id"]))
                    except ValueError as exc:
                        item["error"]=str(exc)
            except csv.Error:
                raise HTTPException(400,"CSV 格式无效")
            if not results:
                raise HTTPException(400,"表格没有数据")
            if confirm and data.snapshot!=snapshot:
                raise HTTPException(409,"台账已变化，请重新预览后确认")
            return {"rows":results,"snapshot":snapshot}
    return api
