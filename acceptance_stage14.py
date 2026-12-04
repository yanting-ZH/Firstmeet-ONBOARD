"""阶段 14 隔离验收。固定模型响应覆盖登录边界与输出约束。"""
from urllib.request import urlopen
from unittest.mock import patch
import acceptance_stage11 as harness
from acceptance_stage9 import Client
from academy_api import SCENARIOS, CATALOG

def verify(base):
    guest=Client(base)
    for path in ("/academy","/learning"):
        with urlopen(base+path) as res:assert "产品学习后台" in res.read().decode()
    modules=[line.split("|") for line in CATALOG.read_text(encoding="utf-8-sig").splitlines()]
    assert len(modules)==24 and all(len(m)==10 and all(m) for m in modules) and len({m[0] for m in modules})==5
    endpoint="academy/coach"
    guest.call(endpoint,dict(mode="解释",material="证据核验"),401)
    client=Client(base)
    client.call("setup",dict(account="academy",name="学员",password="temporary-academy"))
    def call(mode,model,status=200,**params):
        with patch("academy_api.model_json",return_value=model):
            return client.call(endpoint,dict(mode=mode,material="虚构学习案例",**params),status)
    for scene,dims in SCENARIOS.items():
        data=dict(dimensions=[dict(dimension=d,score=3,quote="核对范围",strength="先核对",improvement="补充来源") for d in dims],question="如何验证？",reference="复核原文",modules=[modules[0][1]])
        call("点评",data,scenario=scene,answer="先核对范围")
        call("点评",data,502,scenario=scene,answer="联系经办人")
    step=dict(modules=[modules[0][1]],hours=1,reason="定位依据",deliverable="引用清单",acceptance="逐条核对")
    call("路线",dict(stages=[step]*3),hours=1,weeks=3)
    call("路线",dict(stages=[step]*3),502,hours=1,weeks=2)
    for kind in ("介绍","面试","复盘","解释","追问"):assert call(kind,{"text":"模拟内容"})["text"]=="模拟内容"
    print("PASS public academy, catalog, authentication, five rubrics, quote matching, time budget and coach modes")

if __name__=="__main__":
    with patch.object(harness,"verify",verify):harness.main()
