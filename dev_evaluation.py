"""离线评测与配对运行；评测身份独立于真实员工台账。"""
import json
from contextlib import closing
from types import SimpleNamespace

from fastapi import HTTPException

import assistant_service as service
from dev_index import fingerprint, search


def evaluate(db,case,prompt,settings,references,published=False):
    models=[]
    def generate(settings,instruction,data):
        def observed(model):
            models.append(model)
        return service.model_json(settings,instruction,data,prompt["protocol"],observed)
    actor={"id":-1,"department":case["department"],"name":"评测员工","account":"offline-eval","role":"员工"}
    context=SimpleNamespace(references=references,settings=settings,prompts=prompt,generate=generate,published=published)
    answer=service.answer(db,actor,case["question"],experiment=context)
    titles=sorted({c["title"] for c in answer["claims"]})
    text="\n".join(filter(None,[answer["note"],*(c["quote"] for c in answer["claims"])]))
    if answer.get("leave"):
        balance=answer["leave"]["units"]
        text+="\n本人年假："+("尚未录入" if balance is None else f"{balance/100:g} 天")
    checks={"引用制度":all(t in titles for t in case["sources"]) if case["sources"] else None,
            "关键词":all(w in text for w in case["keywords"]) if case["keywords"] else None,
            "拒答符合预期":(answer["kind"] in ("越权拒绝","依据不足拒答"))==case["refuse"]}
    if case.get("kind"):checks["回答类型"]=answer["kind"]==case["kind"]
    counted=[v for v in checks.values() if v is not None]
    return dict(answer=text,status=answer["status"],titles=titles,checks=checks,passed=all(counted),
                score=round(100*sum(counted)/len(counted)),models=sorted(set(models)))


def run_cases(connect,rid):
    with closing(connect()) as db:
        try:
            run=db.execute("SELECT * FROM dev_runs WHERE id=?",(rid,)).fetchone()
            regression=db.execute("SELECT draft FROM release_runs WHERE run=?",(rid,)).fetchone()
            config=json.loads(run["config"])
            versions=json.loads(run["versions"])
            prompts=[json.loads(db.execute("SELECT content FROM dev_prompts WHERE id=?",(v,)).fetchone()[0]) for v in versions]
            settings=db.execute("SELECT * FROM model_settings WHERE id=1").fetchone()
            model={k:settings[k] for k in ("endpoint","model","version","temperature","max_tokens")} if settings else {}
            for row in db.execute("SELECT id,spec FROM dev_results WHERE run=? ORDER BY id",(rid,)).fetchall():
                case=json.loads(row["spec"]);results=[];refs=None
                def references():
                    nonlocal refs
                    if refs is None:
                        if config.get("legacy"):
                            refs=service.retrieve(db,{"department":case["department"]},case["question"])
                        else:
                            refs=search(db,case["department"],case["question"],config,regression[0] if regression else None)
                    return refs
                for prompt in prompts:
                    try:
                        result=evaluate(db,case,prompt,settings,references,bool(regression))
                    except Exception as exc:
                        result=dict(error=str(exc.detail) if isinstance(exc,HTTPException) else "本题执行失败",
                                    passed=False,score=0,models=[])
                    result["conditions"]=fingerprint([model,refs or [],result["models"]])
                    results.append(result)
                with db:
                    db.execute("UPDATE dev_results SET outputs=?,model=?,evidence=? WHERE id=?",
                        (json.dumps(results,ensure_ascii=False),json.dumps(model),json.dumps(refs or [],ensure_ascii=False),row["id"]))
            with db:db.execute("UPDATE dev_runs SET state='完成' WHERE id=?",(rid,))
        except Exception:
            with db:db.execute("UPDATE dev_runs SET state='失败' WHERE id=?",(rid,))
