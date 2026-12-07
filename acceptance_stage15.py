"""阶段 15 的四区、交互隔离、真实轨迹、离线对比与角色路线验收。"""
import subprocess
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import acceptance_stage11 as harness
from acceptance_stage9 import Client

def verify(base):
    admin=Client(base)
    admin.call("setup",dict(account="admin",password="temporary-stage15",name="隔离验收"))
    guest=Client(base)
    guest.call("guide/compare",dict(question="差旅报销材料"),401)
    def generate(settings,instruction,data):
        if "sources" in data:return {"claims":[{"i":i,"quote":x["text"]} for i,x in enumerate(data["sources"][:6])]}
        return {"approved":list(range(len(data["candidates"]))),"complete":True}
    import app
    with closing(app.connect()) as db,db:
        db.execute("INSERT INTO model_settings VALUES(1,'https://example.invalid','模拟模型',X'00',0.2,512,1,1)")
    with patch("assistant_service.model_json",side_effect=generate):
        runs=admin.call("guide/compare",dict(question="差旅报销需要哪些材料？"))
    assert [x["count"] for x in runs]==[4,8] and all(len(x["steps"])==6 for x in runs)
    assert runs[0]["answer"]!=runs[1]["answer"]
    admin.call("employees",dict(name="学习员工",account="employee",password="temporary-stage15",department="产品部",role="员工"))
    subprocess.run(["node",str(Path(__file__).with_suffix(".cjs")),base],check=True,timeout=75)

if __name__=="__main__":
    with patch.object(harness,"verify",verify):harness.main()
