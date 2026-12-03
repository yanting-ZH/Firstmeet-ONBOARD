"""阶段 10 验收。临时数据库、示例制度与可控制的模型响应。"""
import base64
import json
import socket
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import uvicorn
import app
from acceptance_stage9 import Client
from assistant_service import retrieve


def verify(base):
    admin=Client(base).call
    password="isolated-stage10"
    admin("setup",dict(name="验收员",account="admin",password=password))
    def create(account,role):
        admin("employees",dict(name=account,account=account,password=password,role=role,department="技术部"))
        client=Client(base).call
        client("login",dict(account=account,password=password,management=role!="员工"))
        return client
    ops=create("ops","产品运营")
    for role in ("员工","HR 管理员"):
        denied=create(role,role)
        if role=="员工":employee=denied
        denied("dev/overview",status=403)
        denied("dev/runs",dict(cases=[1],versions=[1]),403)
    cases=ops("dev/cases")
    assert len(cases)>=32 and any(c["kind"]=="越权拒绝" for c in cases)
    thread=employee("assistant/ask",{"question":"怎么办"})["thread"]
    for _ in range(100):
        turn=employee(f"assistant/thread/{thread}")[0]
        if turn["state"]!="等待中":break
        time.sleep(.03)
    employee(f"service/turn/{turn['id']}/feedback",dict(helpful=False,reason="没有解决问题"))
    admin(f"service/feedback/{turn['id']}/evaluation",dict(confirmed=True,question="脱敏的测试问题"))
    source=ops("dev/imports")[0]
    assert source["question"]=="脱敏的测试问题"
    ops(f"dev/imports/{source['turn']}",dict(name="反馈题",question=source["question"],department="技术部",
                                            sources=[],keywords=[],refuse=False))
    assert not ops("dev/imports")
    def publish(title,body,scope):
        pid=admin("policies",dict(title=title,category="公司制度",scope=scope,version="1",
            effective="2020-01-01",filename="demo.txt",content=base64.b64encode(body.encode()).decode()))["id"]
        for _ in range(100):
            if admin(f"policies/{pid}?manage=true")["status"]=="待发布":break
            time.sleep(.03)
        admin(f"policies/{pid}/publish",{})
        return pid
    pid=publish("报销测试","\n".join(f"设备报销票据需要编号 {i}。" for i in range(12)),"全员")
    other=publish("部门专属测试","设备报销票据由产品组独立审批。","产品部")
    query=dict(department="技术部",question="设备报销票据")
    for count in (4,8):
        cfg=ops("dev/overview")["config"]
        ops("dev/config",dict(revision=cfg["revision"],top_k=count,candidates=18))
        hits=ops("dev/search",query)
        assert len(hits)==count and all(h["policy"]!=other for h in hits)
    view=ops(f"dev/chunks/{pid}")
    rev=dict(source=view["source"],revision=view["revision"])
    ops(f"dev/chunks/{pid}",dict(**rev,number=1,text="珊瑚凭条需要盖章。"))
    ops(f"dev/chunks/{pid}",dict(**rev,number=1,text="过期编辑"),409)
    view=ops(f"dev/chunks/{pid}")
    jid=ops(f"dev/chunks/{pid}/rebuild",dict(source=view["source"],revision=view["revision"],length=64))["id"]
    for _ in range(100):
        job=ops(f"dev/jobs/{jid}")
        if job["state"]!="运行中":break
        time.sleep(.04)
    assert job["state"]=="完成" and job["progress"]==100
    hit=ops("dev/search",dict(query,question="珊瑚凭条"))
    assert hit[0]["text"]=="珊瑚凭条需要盖章。"
    with closing(app.connect()) as db,db:
        online=retrieve(db,{"department":"技术部"},"设备报销票据")
        assert len(online)==9 and all("珊瑚" not in r["text"] for r in online)
        db.execute("INSERT INTO model_settings VALUES(1,'','fixture',X'00',0,256,1,1)")
    print("PASS permissions, seed cases, dual-lane top-k, editable draft chunks and isolated live retrieval")

    prompt=ops("dev/prompts")[0]["content"]
    draft=ops("dev/prompts",dict(content=dict(prompt,generate="B "+prompt["generate"]),reason="测试版本"))["id"]
    assert ops("dev/overview")["live_prompt"]==1
    spec=dict(name="草稿原文核对",question="珊瑚凭条怎么办",department="技术部",refuse=False,sources=["报销测试"],keywords=["盖章"])
    cid=ops("dev/cases",spec)["id"]
    ops(f"dev/cases/{cid}",dict(spec,name="草稿原文核验"))
    refs=[]
    def fixture(settings,messages,structured):
        data=json.loads(messages[-1]["content"])
        if "sources" in data:
            refs.append(data["sources"])
            output={"claims":[{"i":0,"quote":data["sources"][0]["text"]}]}
        else:output={"approved":[0],"complete":True,"conflict":[]}
        return {"answer":json.dumps(output),"model":"fixture"}

    def run(versions):
        rid=ops("dev/runs",dict(cases=[cid],versions=versions))["id"]
        for _ in range(100):
            d=ops(f"dev/runs/{rid}")
            if d["state"]!="运行中":break
            time.sleep(.05)
        assert d["state"]=="完成"
        return rid,d["items"][0]
    with patch("model_api.completion",side_effect=fixture):
        _,single=run([1])
        assert single["outputs"][0]["passed"]
        refs.clear()
        rid,item=run([1,draft])
    assert item["comparable"] and all(o["passed"] and o["score"]==100 for o in item["outputs"])
    assert len(refs)==2 and refs[0]==refs[1]
    ops(f"dev/results/{item['id']}/review",dict(verdict="通过",reason="已核对原文"))
    assert ops(f"dev/runs/{rid}")["items"][0]["reviewer"]=="ops"
    def changed(settings,messages,structured):
        response=fixture(settings,messages,structured)
        if messages[0]["content"].startswith("B "):response["model"]="alternate"
        return response
    with patch("model_api.completion",side_effect=changed):
        _,changed_item=run([1,draft])
    assert not changed_item["comparable"]
    ops(f"dev/cases/{cid}/delete",{})
    assert ops(f"dev/runs/{rid}")["items"][0]["spec"]["name"]=="草稿原文核验"
    print("PASS same-evidence A/B, model mismatch, actual rule scores, preserved review and run snapshots")


def main():
    with tempfile.TemporaryDirectory() as folder,patch.object(app,"DB",Path(folder)/"test.sqlite"),patch("weknora_search.configured",return_value=False),socket.socket() as sock:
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
