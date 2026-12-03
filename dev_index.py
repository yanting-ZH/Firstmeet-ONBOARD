"""开发者草稿索引。来源限制先于原文加载及检索排序。"""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import math

from fastapi import HTTPException
from pypdf import PdfReader

import assistant_service as service
import weknora_search


def fingerprint(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def source_key(doc):
    return fingerprint([doc["title"],doc["version"],doc["body"]])


def source_lines(db,doc):
    if doc["filename"].lower().endswith(".pdf"):
        raw=db.execute("SELECT original FROM policies WHERE id=?",(doc["id"],)).fetchone()[0]
        reader=PdfReader(BytesIO(raw))
        pages=[p.extract_text(extraction_mode="layout") or "" for p in reader.pages]
    else:
        pages=[doc["body"]]
    lines=[]
    section=""
    for pg,page in enumerate(pages,1):
        for n,raw in enumerate(page.splitlines(),1):
            text=raw.strip()
            if not text:continue
            if text.startswith("#"):section=text.strip("# ")
            lines.append(dict(text=text,line=n,page=pg if doc["filename"].lower().endswith(".pdf") else None,section=section))
    return lines


def split_lines(doc,lines,length):
    chunks=[]
    for line in lines:
        location=" · ".join(filter(None,[line["section"],f"第 {line['page']} 页" if line["page"] else "",f"第 {line['line']} 行"]))
        for start in range(0,len(line["text"]),length):
            chunks.append(dict(policy=doc["id"],title=doc["title"],version=doc["version"],position=location,
                               page=line["page"],line=line["line"],start=start,text=line["text"][start:start+length]))
    return chunks


def index_view(db,doc):
    key=source_key(doc)
    row=db.execute("SELECT * FROM dev_indexes WHERE policy=? AND source=?",(doc["id"],key)).fetchone()
    if row:
        return dict(source=key,revision=row["revision"],length=row["length"],chunks=json.loads(row["chunks"]))
    return dict(source=key,revision=0,length=900,chunks=split_lines(doc,source_lines(db,doc),900))


def rebuild(connect,jid,pid,length,key,revision):
    with closing(connect()) as db:
        try:
            doc=db.execute("SELECT * FROM policies WHERE id=?",(pid,)).fetchone()
            if not doc or source_key(doc)!=key:raise ValueError("制度版本已变化")
            lines=source_lines(db,doc)
            edits=db.execute("SELECT edits FROM dev_indexes WHERE policy=? AND source=?",(pid,key)).fetchone()
            overrides=json.loads(edits[0]) if edits else {}
            for line in lines:
                line["text"]=overrides.get(f"{line['page']}/{line['line']}",line["text"])
            with db:db.execute("UPDATE dev_jobs SET progress=50 WHERE id=?",(jid,))
            chunks=split_lines(doc,lines,length)
            with db:
                db.execute("BEGIN IMMEDIATE")
                current=db.execute("SELECT * FROM policies WHERE id=?",(pid,)).fetchone()
                idx=db.execute("SELECT revision FROM dev_indexes WHERE policy=? AND source=?",(pid,key)).fetchone()
                if not current or source_key(current)!=key or (idx[0] if idx else 0)!=revision:
                    raise ValueError("草稿或制度已变化，请刷新后重建")
                db.execute("""INSERT OR REPLACE INTO dev_indexes VALUES(?,?,?,?,?,?)""",
                           (pid,key,revision+1,length,json.dumps(chunks,ensure_ascii=False),json.dumps(overrides,ensure_ascii=False)))
                db.execute("UPDATE dev_jobs SET progress=100,state='完成',note=? WHERE id=?",(f"已建立 {len(chunks)} 个切片",jid))
        except Exception as exc:
            with db:db.execute("UPDATE dev_jobs SET state='失败',note=? WHERE id=?",
                               (str(exc) if isinstance(exc,ValueError) else "索引重建失败，请检查原件",jid))


def edit(db,doc,data):
    view=index_view(db,doc)
    if (view["source"],view["revision"])!=(data.source,data.revision):raise HTTPException(409,"草稿已变化，请刷新")
    chunks=view["chunks"]
    if data.number>len(chunks) or not data.text.strip():raise HTTPException(400,"切片或内容无效")
    selected=chunks[data.number-1]
    siblings=[c for c in chunks if (c["page"],c["line"])==(selected["page"],selected["line"])]
    selected["text"]=data.text.strip()
    saved=db.execute("SELECT edits FROM dev_indexes WHERE policy=? AND source=?",(doc["id"],view["source"])).fetchone()
    edits=json.loads(saved[0]) if saved else {}
    edits[f"{selected['page']}/{selected['line']}"]="".join(c["text"] for c in siblings)
    db.execute("INSERT OR REPLACE INTO dev_indexes VALUES(?,?,?,?,?,?)",(doc["id"],view["source"],data.revision+1,
               view["length"],json.dumps(chunks,ensure_ascii=False),json.dumps(edits,ensure_ascii=False)))


def search(db,department,question,config,release=None):
    rule,args=service.visibility({"department":department},False)
    docs=db.execute(f"SELECT id,title,version,body,filename FROM policies WHERE {rule}",args).fetchall()
    parts=[]
    for doc in docs:
        if release is None:
            parts.extend(index_view(db,doc)["chunks"])
        else:
            row=db.execute("SELECT chunks FROM release_indexes WHERE draft=? AND policy=? AND source=?",
                           (release,doc["id"],source_key(doc))).fetchone()
            chunks=json.loads(row[0]) if row else split_lines(doc,source_lines(db,doc),900)
            parts.extend(chunks)

    query=service.tokens(question)
    vectors=[service.tokens(p["title"]+p["position"]+p["text"]) for p in parts]
    counts=Counter(t for v in vectors for t in v)
    lexical=[sum(math.log1p((len(parts)+1)/(counts[t]+1)) for t in query & v) for v in vectors]
    concepts=[g for g in service.CONCEPTS if any(w in question for w in g)]
    semantic=[sum(any(w in p["text"] for w in g) for g in concepts) for p in parts]
    weknora_search.boost(db,question,docs,parts,semantic,config["candidates"])
    scores=Counter()
    for lane in (lexical,semantic):
        ranked=sorted((i for i,v in enumerate(lane) if v>0),key=lane.__getitem__,reverse=True)
        for rank,i in enumerate(ranked[:config["candidates"]],1):
            scores[i]+=1/(60+rank)
    return [dict(parts[i],score=score) for i,score in scores.most_common(config["top_k"])]
