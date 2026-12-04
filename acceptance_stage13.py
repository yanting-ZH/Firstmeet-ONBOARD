"""阶段 13 本机隔离验收，以固定响应代替飞书服务。"""
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from urllib.parse import urlsplit, parse_qs
from unittest.mock import patch
from contextlib import closing

import app
import acceptance_stage11 as harness
from acceptance_stage9 import Client


def verify(base):
    admin=Client(base).call
    admin("setup",dict(account="admin",name="管理员",password="temporary-stage13"))
    admin("employees",dict(account="employee",name="员工甲",department="产品部",role="员工",password="temporary-employee"))
    eid=next(r["id"] for r in admin("employees")["people"] if r["account"]=="employee")
    settings=dict(app="cli_demo",secret="synthetic-key-13")
    admin("feishu",settings)
    assert settings["secret"] not in str(admin("feishu"))
    with closing(app.connect()) as db:
        assert settings["secret"].encode() not in db.execute("select secret from fs_app").fetchone()[0]
    def get(path,cookies=""):
        conn=HTTPConnection(urlsplit(base).netloc)
        try:
            conn.request("GET",path,headers={"Cookie":cookies})
            res=conn.getresponse()
            jar=SimpleCookie()
            for key,value in res.getheaders():
                if key.lower()=="set-cookie":jar.load(value)
            return res.status,res.getheader("Location"),res.read(),jar
        finally:conn.close()
    def authorize():
        status,url,_,cookies=get("/feishu")
        assert status==307
        state=parse_qs(urlsplit(url).query)["state"][0]
        callback="/feishu/callback?code=synthetic&state="+state
        return get(callback,"fs_browser="+cookies["fs_browser"].value)
    identity=dict(employee=eid,identity="ou_demo")
    def provider(path,payload=None,token=None):
        if payload:
            assert payload["client_secret"]==settings["secret"]
            return {"access_token":"sample-access"}
        assert token=="sample-access"
        return {"code":0,"data":{"open_id":identity["identity"]}}
    with patch("feishu_api.provider",side_effect=provider):
        assert authorize()[0]==403
        admin("feishu/bind",identity)
        status,url,_,cookies=authorize()
        assert status==303 and url=="/"
        sid="sid="+cookies["sid"].value
        assert get("/hr",sid)[0]==403 and get("/api/feishu",sid)[0]==403
        assert "员工甲" in get("/api/state",sid)[2].decode()
        admin("feishu/unbind",identity)
        assert authorize()[0]==403 and b'"user":null' in get("/api/state",sid)[2]
    print("PASS encrypted configuration, verified identity binding, employee permissions and session revocation")


if __name__=="__main__":
    with patch.object(harness,"verify",verify):
        harness.main()
