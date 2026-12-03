"""阶段 9 隔离验收。使用临时 SQLite 和固定模型返回值，无需模型密钥。"""
import base64
import json
import socket
import tempfile
import threading
import time
from uuid import uuid4
from contextlib import closing
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request
from unittest.mock import patch

import uvicorn
import app


class Client:
    def __init__(self, base):
        self.base=base
        self.session=build_opener(HTTPCookieProcessor(CookieJar()))

    def call(self,path,data=None,status=200):
        req=Request(self.base+"/api/"+path,None if data is None else json.dumps(data).encode(),
                    headers={"Content-Type":"application/json"})
        try:
            response=self.session.open(req,timeout=10)
        except HTTPError as exc:
            response=exc
        with response:
            body=json.load(response)
            assert response.status==status,(path,response.status,body)
            return body


def verify(base):
    admin=Client(base).call
    auth={"account":"admin","password":"stage9-example"}
    admin("setup",dict(auth,name="管理员"))
    def employee(name,role="员工",dept="测试组"):
        person=dict(auth,account=name,name=name,department=dept,role=role)
        admin("employees",person)
        call=Client(base).call
        call("login",dict(auth,account=name,management=role!="员工"))
        return call
    alice=employee("甲");bob=employee("乙",dept="其他组");ops=employee("运营","产品运营","运营组")
    def publish(version,body):
        pid=admin("policies",dict(title="测试规范",category="公司制度",scope="全员",version=version,
            effective="2020-01-01",filename="test.txt",content=base64.b64encode(body.encode()).decode()))["id"]
        for _ in range(100):
            if admin(f"policies/{pid}?manage=true")["status"]=="待发布":break
            time.sleep(.03)
        admin(f"policies/{pid}/publish",{})
        return pid
    def ask(question):
        cid=alice("assistant/ask",{"question":question})["thread"]
        for _ in range(100):
            t=alice("assistant/thread/"+str(cid))[0]
            if t["state"]!="等待中":
                assert t["state"]=="完成",t["error"]
                return t["id"]
            time.sleep(.03)
        raise AssertionError("回答超时")

    t=ask("有没有火星福利");ask("有没有火星福利")
    alice(f"service/turn/{t}/feedback",dict(helpful=False,reason="没有解决问题"))
    ticket=alice(f"service/turn/{t}/ticket",dict(summary="请协助核实"))["id"]
    admin(f"service/tickets/{ticket}",dict(state="处理中",reply="已收到"))
    admin(f"service/feedback/{t}",dict(state="已处理",reply="已复核"))
    aid=next(u["id"] for u in admin("employees")["people"] if u["name"]=="甲")
    admin("service/assign",dict(owner=aid,start="2026-12-01",templates=[1]))
    messages=alice("service/inbox")
    assert any(m["detail"].endswith("已收到") for m in messages)
    assert any(m["detail"]=="已复核" for m in messages)
    assert not bob("service/inbox")
    alice("service/inbox/read/all",{})
    assert all(m["read"] for m in alice("service/inbox"))
    task=next(m for m in messages if m["kind"]=="入职任务")
    assert task["state"]=="未完成"
    alice(f"service/tasks/{task['target']}/complete",{})
    assert any(m["state"]=="已完成" for m in alice("service/inbox"))
    gap,=ops("service/gaps")
    assert gap["total"]==2
    ops(f"service/gaps/{gap['id']}",dict(state="处理中",handler=aid,note="核对范围"))
    assert ops("service/gaps")[0]["note"]=="核对范围"
    path=f"service/gaps/{gap['id']}/evaluation"
    ops(path,dict(confirmed=False,question="福利范围"),400)
    ops(path,dict(confirmed=True,question="福利范围"))
    assert ops("service/gaps")[0]["reviewed"]
    alice("service/gaps",status=403)
    print("PASS inbox, independent read/completion, gap grouping, assignment and evaluation")

    publish("1","设备由前台发放。")
    source="设备由服务台发放。"
    pid=publish("2",source)
    preview=admin(f"service/publications/{pid}/preview")
    assert preview["before"]=="1" and preview["changes"][0]["kind"]=="replace"
    activity=admin(f"service/publications/{pid}/launch",dict(request_id=str(uuid4()),scope="测试组",revision=preview["revision"],previous=preview["previous"]))["id"]
    assert any(m["kind"]=="制度签收" for m in alice("service/inbox"))
    bob(f"service/receipts/{activity}",status=404)
    late=employee("新同事")
    assert not late("service/receipts")
    alice(f"service/receipts/{activity}",{})
    signed=alice("service/receipts")[0]["signed"]
    alice(f"service/receipts/{activity}",{})
    assert signed and alice("service/receipts")[0]["signed"]==signed
    campaign=admin("service/campaigns")[0]
    assert campaign["signed"]==campaign["total"]==1
    assert admin(f"service/campaigns/{activity}")[0]["signed"]==signed
    print("PASS publication diff, recipient snapshot, signature time and HR progress")

    with closing(app.connect()) as db,db:
        db.execute("INSERT INTO model_settings VALUES(1,'','模型验收',X'00',0,100,1,1)")
    def fixture(settings,instruction,data):
        if "sources" in data:
            i=next(s["i"] for s in data["sources"] if s["text"]==source)
            return {"claims":[{"i":i,"quote":source}]}
        return {"approved":[0],"complete":True,"conflict":[]}
    with patch("assistant_service.model_json",side_effect=fixture):
        tid=ask("设备由服务台发放吗")
    route=f"service/traces/{tid}"
    steps=alice(route)["steps"]
    assert len(steps)==6 and all(s["status"]=="通过" and s["ms"]>=0 for s in steps)
    assert not any(r["changed"] for r in steps[1]["refs"])
    bob(route,status=404);bob(route+"?manage=true",status=403)
    assert admin(route+"?manage=true")["steps"]
    admin(f"policies/{pid}/withdraw",{})
    assert any(r["changed"] and "text" not in r for r in alice(route)["steps"][1]["refs"])
    publish("3","最新正文。")
    assert alice(f"service/receipts/{activity}")["body"]==source
    print("PASS measured six-step trace, ownership, withdrawn evidence and immutable signed text")


def main():
    with tempfile.TemporaryDirectory() as folder,patch.object(app,"DB",Path(folder)/"test.sqlite"),patch("weknora_search.configured",return_value=False):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
            server=uvicorn.Server(uvicorn.Config(app.app,log_level="error"))
            thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:break
                    time.sleep(.05)
                verify(f"http://127.0.0.1:{port}")
            finally:
                server.should_exit=True
                thread.join(10)


if __name__=="__main__":
    main()
