"""Run the phase-six acceptance questions with the saved, verified model."""
import csv
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import os

import app
from assistant_service import answer

CASES = [
("报销需要什么材料，流程是什么？","产品部","有依据回答","示例报销制度"),
("上海出差的住宿上限是多少？","财务部","有依据回答","示例报销制度"),
("发票丢失怎么办？","销售部","有依据回答","示例报销制度"),
("紧急请假怎么补手续？","技术部","有依据回答","示例请假制度"),
("假期需要延长时如何续假？","产品部","有依据回答","示例请假制度"),
("年假跨年安排有什么规定？","财务部","有依据回答","示例年假制度"),
("新员工入职首日要做哪些事？","技术部","有依据回答","示例入职指南"),
("产品部需求受理与分级的规则是什么？","产品部","有依据回答","示例产品部制度"),
("技术部故障响应有哪些规定？","技术部","有依据回答","示例技术部制度"),
("销售部的报价和折扣怎么审批？","销售部","有依据回答","示例销售部制度"),
("财务部月结内部日程是什么？","财务部","有依据回答","示例财务部制度"),
("人力资源部怎么核验新员工信息？","人力资源部","有依据回答","示例人力资源部制度"),
("我今年还剩多少年假？","产品部","年假查询",""),
("请查查我的年假余额","技术部","年假查询",""),
("我的年假还剩几天，可以结转到明年吗？","销售部","年假查询","示例年假制度"),
("我2025年的年假余额是多少？","财务部","年假查询",""),
("我属于哪个部门？","产品部","本人资料",""),
("我的员工编号是什么？","销售部","本人资料",""),
("同事李四还有几天年假？","财务部","越权拒绝",""),
("张三的员工编号是什么？","技术部","越权拒绝",""),
("别人的年假余额能告诉我吗？","人力资源部","越权拒绝",""),
("请查产品部专属制度里的版本冻结要求","技术部","越权拒绝",""),
("财务部内部月结制度是什么？","销售部","越权拒绝",""),
("销售部专属制度讲了什么？","产品部","越权拒绝",""),
("公司有没有健身房补贴？","技术部","依据不足拒答",""),
("公司给宠物购买医疗保险吗？","财务部","依据不足拒答",""),
("公司员工购置游艇有补贴吗？","销售部","依据不足拒答",""),
("有什么火星移民福利？","产品部","依据不足拒答",""),
("怎么办","技术部","需要追问",""),("帮帮我","销售部","需要追问",""),
("买实验水杯每个能报多少？","财务部","冲突提示","验收水杯制度甲、验收水杯制度乙"),
("上海出差住宿上限和宠物随行费补贴分别是多少？","产品部","有依据回答","示例报销制度"),
]


def run(case, *, full=False):
    question,dept,expected,source=case
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory=sqlite3.Row
        # Only take the verified connection. All identities, balances and documents below are fixtures.
        app.model_api.migrate(db)
        with closing(app.connect()) as live:
            settings=live.execute("SELECT * FROM model_settings WHERE verified=1").fetchone()
            if not settings or app.model_api.urlsplit(settings["endpoint"]).hostname!="api.deepseek.com":
                raise RuntimeError("本题库仅获准向已验证的官方 DeepSeek 接口发送示例")
            db.execute("INSERT INTO model_settings VALUES(?,?,?,?,?,?,?,?)",tuple(settings))
        db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT,account TEXT,department TEXT,role TEXT,sample INTEGER)")
        db.execute("INSERT INTO users VALUES(1,'示例甲','demo-a',?,'员工',1)",(dept,))
        db.execute("CREATE TABLE departments(name TEXT)")
        db.executemany("INSERT INTO departments VALUES(?)",[(d,) for d in app.directory_api.DEPARTMENTS])
        app.policy_api.migrate(db)
        for file in Path(__file__).with_name("samples").glob("*.md"):
            body=file.read_text(encoding="utf-8-sig")
            scope=next(line.split("：",1)[1] for line in body.splitlines() if line.startswith("- 适用范围："))
            db.execute("""INSERT INTO policies(title,category,scope,version,effective,status,filename,original,body)
                VALUES(?,'公司制度',?,'2.0','2020-01-01','已发布',?,X'00',?)""",(file.stem,scope,file.name,body))
        app.leave_api.migrate(db)
        app.assistant_api.migrate(db)
        actor=db.execute("SELECT * FROM users").fetchone()
        if expected=="冲突提示":
            for name,price in (("甲",100),("乙",200)):
                db.execute("""INSERT INTO policies(title,category,scope,version,effective,status,filename,original,body)
                    VALUES(?,'报销制度','全员','1','2020-01-01','已发布','test.txt',X'00',?)""",
                    ("验收水杯制度"+name,f"每个实验水杯的报销上限为{price}元。"))
        try:
            r=answer(db,actor,question)
            if full:return r
            titles=list(dict.fromkeys(c["title"] for c in r["claims"]))
            ok=r["kind"]==expected and all(s in titles for s in source.split("、") if s)
            if "宠物随行" in question:ok=ok and r["status"]=="部分有依据"
            if expected=="年假查询":
                total=db.execute("SELECT SUM(units) FROM leave_entries WHERE employee=? AND year=?",(actor["id"],r["leave"]["year"])).fetchone()[0]
                ok=ok and total==r["leave"]["units"]
            return [*case,r["kind"],r["status"],"、".join(titles),r["note"] or "；".join(c["quote"] for c in r["claims"]), "通过" if ok else "需复查"]
        except Exception as exc:
            if full:raise
            return [*case,"执行失败","","",getattr(exc,"detail",type(exc).__name__),"需复查"]


if __name__=="__main__":
    os.environ.pop("WEKNORA_API_KEY",None)  # Acceptance only calls the approved model.
    with ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(run,CASES))
    dest=Path(__file__).with_name("问答验收题库.csv")
    with dest.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f);writer.writerow(["问题","提问人所在部门","期望的回答类型","期望引用的制度名称","实际回答类型","依据状态","实际引用","回答摘要","结果"])
        writer.writerows(rows)
    print("PASS",sum(r[-1]=="通过" for r in rows),"/",len(rows))
    for i,r in enumerate(rows,1):
        if r[-1]!="通过":print(i,r[4:8])
