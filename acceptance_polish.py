"""在内存库验证版本替代、离线检索与同一咨询内的追问。"""
import json
import os
import sqlite3
import unittest
from unittest.mock import patch

import assistant_api
import assistant_service
import policy_api
import weknora_search


class WorkspaceRegression(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        policy_api.migrate(self.db)

    def test_current_sources_during_outage(self):
        self.db.execute("DROP INDEX policy_one_active")
        for scope, version in [("全员", "1.0"), ("全员", "2.0"), ("财务部", "1.0")]:
            self.db.execute("""INSERT INTO policies(title,scope,version,status,effective,
                category,filename,original,body) VALUES('住宿',?,?,'已发布','2020-01-01',
                '报销制度','policy.txt',X'00','上海住宿按每人每晚据实报销。')""", (scope, version))
        policy_api.migrate_versions(self.db)
        policy_api.migrate_versions(self.db)
        archived = self.db.execute("SELECT status,replaced_by FROM policies WHERE id=1").fetchone()
        self.assertEqual(tuple(archived), ("已替代", 2))
        self.db.execute("CREATE TABLE wk_documents(kb,policy,remote)")
        self.db.executemany("INSERT INTO wk_documents VALUES('fixture',?,?)", [(1,"old"),(2,"current"),(3,"finance")])
        with patch.dict(os.environ, {"WEKNORA_KB_ID":"fixture"}), patch.object(weknora_search,"configured",return_value=True), patch.object(weknora_search,"post",side_effect=OSError()) as remote:
            refs = assistant_service.retrieve(self.db, {"department":"产品部","role":"员工"}, "上海住宿")
            self.assertEqual(remote.call_args.args[1]["knowledge_ids"], ["current"])
            self.assertIn("降级", weknora_search.retrieval_mode.get())
            self.assertEqual([(r["policy"],r["version"]) for r in refs], [(2,"2.0")])

    def test_follow_up_stays_in_thread(self):
        assistant_api.migrate(self.db)
        self.db.execute("INSERT INTO consultations(id,owner,title) VALUES(1,1,'上海'),(2,2,'其他')")
        self.db.execute("INSERT INTO turns(id,thread,question,result) VALUES(1,1,?,?)",
                        ("上海出差住宿上限",json.dumps({"kind":"有依据回答"})))
        self.db.execute("INSERT INTO turns(id,thread,question) VALUES(2,1,'那北京呢？'),(3,2,'那北京呢？')")
        self.assertEqual(assistant_api.standalone_question(self.db,2,1),"北京出差住宿上限")
        self.assertEqual(assistant_api.standalone_question(self.db,3,2),"那北京呢？")


if __name__ == "__main__":
    unittest.main()
