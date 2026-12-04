"""阶段 12 的入口、跨角色权限与审计验收，在临时数据库运行。"""
from urllib.error import HTTPError
from unittest.mock import patch
import acceptance_stage11 as harness
from acceptance_stage9 import Client


def verify(base):
    admin=Client(base)
    password="synthetic-stage12-only"
    admin.call("setup",dict(name="系统管理员",account="admin",password=password))
    def page(client,path,expected):
        try:
            response=client.session.open(base+path)
        except HTTPError as error:
            response=error
        with response:
            assert response.status==expected,(path,response.status)
    guest=Client(base)
    for path in ("/","/learning","/employee","/hr","/operations"):
        page(guest,path,200)
        page(admin,path,200)
    for role,hr,ops in (("员工",403,403),("HR 管理员",200,403),("产品运营",403,200)):
        admin.call("employees",dict(account=role,name=role,role=role,password=password,department="技术部"))
        client=Client(base)
        client.call("login",dict(account=role,password=password,management=role!="员工"))
        page(client,"/hr",hr)
        page(client,"/operations",ops)
        client.call("employees",status=hr)
        client.call("service/gaps",status=ops)
        client.call("governance/analytics",status=ops)
        client.call("audit",status=403)
    rows=admin.call("audit")
    assert len(rows)==3 and all(r["action"]=="创建员工" for r in rows)
    assert password not in str(rows)
    print("PASS workspace URLs, role boundaries, audit visibility and safe fields")


if __name__=="__main__":
    with patch.object(harness,"verify",verify):
        harness.main()
