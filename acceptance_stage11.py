"""阶段 11 发布门禁、真实入口、运营明细、冲突失效的隔离验收。"""
import base64
import json
import socket
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import uvicorn
import app
from acceptance_stage9 import Client


def verify(base):
    admin=Client(base).call
    password="temporary-stage11"
    admin("setup",dict(name="系统验收员",account="admin",password=password))
    def user(account,role):
        admin("employees",dict(name=account,account=account,password=password,role=role,department="技术部"))
        c=Client(base).call
        c("login",dict(account=account,password=password,management=role!="员工"))
        return c
    ops=user("运营","产品运营");hr=user("人事","HR 管理员");employee=user("员工甲","员工")
    employee("governance/analytics",status=403);hr("governance/releases",status=403);ops("governance/conflicts",status=403)
    def upload(version,text):
        pid=hr("policies",dict(title="住宿报销",category="报销制度",scope="全员",version=version,
            effective="2020-01-01",filename="demo.txt",content=base64.b64encode(text.encode()).decode()))["id"]
        for _ in range(100):
            if hr(f"policies/{pid}?manage=true")["status"]=="待发布":return pid
            time.sleep(.02)
        raise AssertionError("解析未完成")
    pid=upload("1","上海住宿报销上限为600元。");hr(f"policies/{pid}/publish",{})
    new=upload("2","上海住宿报销上限为800元。")
    assert "尚有 1 项" in hr(f"policies/{new}/publish",{},409)["detail"]
    path=f"governance/conflicts/{new}"
    candidate=hr(path)[0];assert candidate["kind"]=="金额不同" and candidate["old"]["title"]=="住宿报销"
    hr(path,dict(key=candidate["key"],verdict="确实冲突",reason="同一城市金额不同"))
    assert "先处理" in hr(f"policies/{new}/publish",{},409)["detail"]
    with closing(app.connect()) as db,db:db.execute("UPDATE policies SET body='上海住宿报销上限为900元。' WHERE id=?",(new,))
    changed=hr(path)[0];assert not changed["review"] and changed["key"]!=candidate["key"]
    hr(path,dict(key=candidate["key"],verdict="不冲突",reason="旧页面提交"),409)
    hr(path,dict(key=changed["key"],verdict="不冲突",reason="测试不同住宿情境"));hr(f"policies/{new}/publish",{})
    assert hr(f"policies/{pid}?manage=true")["status"]=="已替代"
    pid=new
    print("PASS overlapping policies, paired clauses, publication block and invalidated confirmations")

    old=ops("dev/prompts")[0]["content"]
    changed_prompt=dict(old,generate="发布验证 "+old["generate"])
    v=ops("dev/prompts",dict(content=changed_prompt,reason="测试员工入口启用发布分支"))["id"]
    did=ops("governance/releases")["drafts"][0]["id"]
    note=dict(confirmed=True,note="确认完成回归和核对")
    pub=lambda rid,status=200:ops(f"governance/publish/{did}",dict(note,run=rid),status)
    assert "本草稿" in pub(None,409)["detail"]
    assert ops(f"governance/diff/{did}")
    with closing(app.connect()) as db,db:
        db.execute("INSERT INTO model_settings VALUES(1,'','fixture',X'00',0,100,1,1)")
        spec=dict(name="上海住宿上限",question="上海住宿报销上限是多少",sources=["住宿报销"],keywords=["900"],department="技术部",refuse=False)
        db.execute("UPDATE dev_cases SET spec=?",(json.dumps(spec),))
    fail=False;calls=[]
    def fixture(settings,messages,structured):
        question=json.loads(messages[-1]["content"])
        if "sources" in question:
            active=messages[0]["content"].startswith("发布验证")
            calls.append(active)
            result={"claims":[] if active and fail else [{"i":0,"quote":"上海住宿报销上限为900元。"}]}
        else:result={"approved":[0],"complete":True,"conflict":[]}
        return {"answer":json.dumps(result),"model":"fixture"}
    def regress():
        rid=ops(f"governance/regress/{did}",{})["id"]
        for _ in range(300):
            record=ops(f"dev/runs/{rid}")
            if record["state"]!="运行中":break
            time.sleep(.02)
        assert record["state"]=="完成" and len(record["items"])==10
        assert all(len(i["outputs"])==2 for i in record["items"])
        return rid
    with patch("model_api.completion",side_effect=fixture):
        fail=True;rid=regress();assert "未全部通过" in pub(rid,409)["detail"]
        fail=False;rid=regress();ops("dev/cases/1",dict(spec,name="修改评测题"))
        assert "评测题已改变" in pub(rid,409)["detail"]
        rid=regress();hr(f"policies/{pid}/withdraw",{})
        assert "知识库" in pub(rid,409)["detail"];hr(f"policies/{pid}/publish",{})
        with closing(app.connect()) as db,db:
            db.execute("INSERT INTO dev_runs(config,versions,actor,state) VALUES('{}','[1]','验收','运行中')")
        assert "等待完成" in ops(f"governance/regress/{did}",{},409)["detail"]
        assert "等待完成" in ops("dev/runs",dict(cases=[1],versions=[1]),409)["detail"]
        with closing(app.connect()) as db,db:db.execute("UPDATE dev_runs SET state='已中断' WHERE state='运行中'")
        rid=regress()
        with closing(app.connect()) as db,db:db.execute("UPDATE model_settings SET temperature=0.2")
        assert "模型" in pub(rid,409)["detail"]
        rid=regress()
        ops(f"governance/publish/{did}",dict(run=rid,confirmed=False,note="未勾选"),400)
        assert pub(rid)["version"]==2 and ops("dev/overview")["live_prompt"]==v
        assert "已经发布" in pub(rid,409)["detail"]
        calls.clear()
        cid=employee("assistant/ask",dict(question=spec["question"]))["thread"]
        for _ in range(100):
            turn=employee(f"assistant/thread/{cid}")[0]
            if turn["state"]!="等待中":break
            time.sleep(.02)
        assert turn["result"]["claims"][0]["quote"]=="上海住宿报销上限为900元。" and calls==[True]
        restored=ops("governance/restore/1",{})["id"]
        assert ops("governance/releases")["live"]==2 and not ops("governance/releases")["drafts"][0]["published"]
        ops(f"governance/publish/{restored}",dict(note,run=rid),409)
        with closing(app.connect()) as db:
            assert "发布 v2" in db.execute("SELECT action FROM operation_audit ORDER BY id DESC LIMIT 1").fetchone()[0]
    print("PASS 10 paired cases, release gates, single job lock, actual live prompt, audited release and rollback draft")
    tid=employee(f"service/turn/{turn['id']}/ticket",dict(summary="测试转人工"))["id"]
    hr(f"service/tickets/{tid}",dict(reply="收到，正在核对"))
    with closing(app.connect()) as db,db:
        db.execute("UPDATE turns SET asked_at=strftime('%Y-%m-%dT%H:%M:%fZ','now','-8 days')")
    seven=ops("governance/analytics?days=7");month=ops("governance/analytics?days=30")
    assert seven["metrics"][0]["value"]==0 and month["metrics"][0]["value"]==1
    metrics=month["metrics"]
    assert len(metrics[2]["records"])==len(metrics[2]["base"])==1 and metrics[2]["value"]=="100.0%"
    assert len(metrics[3]["records"])==1 and len(month["topics"]["报销"])==1 and len(month["unresolved"])==1
    print("PASS range changes, metric numerators and denominators, reply hours and both chart drilldowns")


def main():
    with tempfile.TemporaryDirectory() as folder,patch.object(app,"DB",Path(folder)/"qa.sqlite"),patch("weknora_search.configured",return_value=False),socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        server=uvicorn.Server(uvicorn.Config(app.app,log_level="error"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            verify(f"http://127.0.0.1:{sock.getsockname()[1]}")
        finally:
            server.should_exit=True
            thread.join(10)


if __name__=="__main__":
    main()
