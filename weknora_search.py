"""Local WeKnora v0.9.1 integration. Only indexed, visible IDs enter search."""
from contextlib import closing
from contextvars import ContextVar

retrieval_mode=ContextVar("retrieval_mode",default="本地关键词与业务同义词")
import logging
import json
import os
from http.client import HTTPConnection
from urllib.parse import quote

from fastapi import HTTPException


def configured():
    return bool(os.getenv("WEKNORA_KB_ID") and os.getenv("WEKNORA_API_KEY"))


def post(path, data):
    if not configured():
        raise HTTPException(400,"请在本机运行配置中填写 WEKNORA_KB_ID 和 WEKNORA_API_KEY")
    conn=HTTPConnection("127.0.0.1",8767,timeout=10)
    try:
        kb=quote(os.environ["WEKNORA_KB_ID"],safe="")
        conn.request("POST",f"/api/v1/knowledge-bases/{kb}/{path}",json.dumps(data).encode(),
                     {"X-API-Key":os.environ["WEKNORA_API_KEY"],"Content-Type":"application/json"})
        res=conn.getresponse()
        if res.status in (401,403):
            raise HTTPException(502,"WeKnora 拒绝访问，请检查 API Key 及该知识库的读写权限")
        if res.status==404:
            raise HTTPException(502,"WeKnora 找不到目标资源，请核对知识库 ID 和接口路径")
        if res.status//100!=2:
            raise HTTPException(502,f"WeKnora 请求失败（HTTP {res.status}），请检查知识库服务日志")
        return json.loads(res.read())["data"]
    except ConnectionRefusedError:
        raise HTTPException(503,"本机 WeKnora 未启动，请启动 Docker Desktop 和 WeKnora 容器后重新提问")
    except TimeoutError:
        raise HTTPException(504,"WeKnora 响应超时，请检查容器状态与向量模型连接后重试")
    except OSError:
        raise HTTPException(502,"无法访问本机 WeKnora，请检查 8767 端口和容器状态")
    except (ValueError,KeyError):
        raise HTTPException(502,"WeKnora 返回的数据格式异常，请检查服务版本")
    finally:conn.close()


def sync(db, uid=None):
    if not configured():raise HTTPException(400,"请先配置 WeKnora 知识库 ID 和 API Key")
    kb=os.environ["WEKNORA_KB_ID"]
    count=0
    for doc in db.execute("SELECT id,title,body FROM policies WHERE status='已发布' AND (? IS NULL OR id=?)",(uid,uid)).fetchall():
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM wk_documents WHERE kb=? AND policy=?",(kb,doc["id"])).fetchone():continue
            remote=post("knowledge/manual",{"title":doc["title"],"content":doc["body"],"status":"publish"})
            db.execute("INSERT INTO wk_documents VALUES(?,?,?)",(kb,doc["id"],remote["id"]))
            count+=1
    return {"count":count}


def boost(db,question,docs,passages,scores,limit=8):
    retrieval_mode.set("本地关键词与业务同义词")
    if not configured() or not docs:return
    allowed={d["id"] for d in docs}
    mapping={r["remote"]:r["policy"] for r in db.execute("SELECT remote,policy FROM wk_documents WHERE kb=?",
            (os.environ["WEKNORA_KB_ID"],)) if r["policy"] in allowed}
    ids=list(mapping)
    increments=[0.0]*len(scores)
    for offset in range(0,len(ids),20):
        batch=ids[offset:offset+20]
        try:
            hits=post("hybrid-search",{"query_text":question,"knowledge_ids":batch,"match_count":limit})
            if not isinstance(hits,list) or not all(isinstance(hit,dict) for hit in hits):raise ValueError()
        except (HTTPException,ValueError,OSError) as exc:
            retrieval_mode.set("WeKnora 不可用，已降级为本地检索")
            logging.warning("WeKnora retrieval unavailable (%s); using local authorized index",type(exc).__name__)
            return False
        for rank,hit in enumerate(hits or []):
            remote=hit.get("knowledge_id")
            if remote not in batch:continue
            text=hit.get("content","")
            for i,p in enumerate(passages):
                if p["policy"]==mapping[remote] and text and (p["text"] in text or text in p["text"]):
                    increments[i]+=20/(rank+1)
    for i,delta in enumerate(increments):scores[i]+=delta
    if ids:retrieval_mode.set("本地检索 + WeKnora 混合检索")
    return bool(ids)


def after_publish(connect,uid):
    try:
        with closing(connect()) as db:
            sync(db,uid)
    except Exception as exc:
        logging.warning("WeKnora sync pending for policy %s (%s)",uid,type(exc).__name__)
