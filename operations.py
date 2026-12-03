"""运营指标及其组成明细共享同一份查询快照。"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from service_api import rows

TOPICS={"年假":("年假","年休"),"报销":("报销","差旅","发票","报账"),"入职":("入职","报到","新人"),"请假":("请假","病假","事假"),"薪酬福利":("薪酬","福利","工资","补贴")}


def dashboard(db,days):
    cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat(timespec="milliseconds").replace("+00:00","Z")
    turns=rows(db,"""SELECT t.id,t.question AS title,t.asked_at AS stamp,t.state,u.name,f.helpful,k.id AS ticket,
        json_extract(t.result,'$.status') AS answer FROM turns t JOIN consultations c ON c.id=t.thread JOIN users u ON u.id=c.owner
        LEFT JOIN feedback f ON f.turn=t.id LEFT JOIN tickets k ON k.turn=t.id WHERE t.asked_at>=? ORDER BY t.id DESC""",(cutoff,))
    for t in turns:
        t["topic"]=next((k for k,v in TOPICS.items() if any(w in t["title"] for w in v)),"其他")
        t["unresolved"]=t["answer"]=="依据不足" or t["helpful"]==0 or t["ticket"] is not None or t["state"]=="失败"
        t["detail"]=" · ".join(filter(None,[t["answer"] or t["state"],"差评" if t["helpful"]==0 else "",
                                             f"工单 #{t['ticket']}" if t["ticket"] else ""]))
    responses=rows(db,"""SELECT t.id,t.summary title,u.name,t.stamp,min(e.stamp) first,
        max(0,(julianday(min(e.stamp))-julianday(t.stamp))*24) hours FROM tickets t JOIN users u ON u.id=t.owner
        JOIN ticket_events e ON e.ticket=t.id AND e.event_kind='回复' AND e.actor_id!=t.owner
        WHERE t.stamp>=? GROUP BY t.id ORDER BY t.id DESC""",(cutoff,))
    for r in responses:r["detail"]=f"首次回复 {r['first']} · {r['hours']:.2f} 小时"
    overdue=rows(db,"""SELECT t.id,t.name title,u.name,t.due stamp,'未完成' detail FROM employee_tasks t JOIN users u ON u.id=t.owner
        WHERE done=0 AND due<? ORDER BY due""",(date.today().isoformat(),))
    signs=rows(db,"""SELECT a.id,a.title,u.name,a.stamp,r.signed FROM recipients r JOIN receipts a ON a.id=r.activity
        JOIN users u ON u.id=r.owner ORDER BY a.id DESC""")
    for r in signs:r["detail"]=r["signed"] or "未签收"
    def metric(label,rule,data,value,base=None):
        return dict(label=label,rule=rule,records=data,value=value,base=base)
    def ratio(label,rule,group,base):
        value=f"{100*len(group)/len(base):.1f}%" if base else "—"
        return metric(label,rule,group,value,base)
    resolved=[t for t in turns if not t["unresolved"] and t["state"]=="完成"]
    failed=[t for t in turns if t["unresolved"]]
    metrics=[metric("咨询总数","所选时间内提交的问答条数",turns,len(turns)),
             ratio("已解决比例","已完成且未触发依据不足、差评、转人工或执行失败的代理口径",resolved,turns),
             ratio("转人工比例","有关联工单的咨询 / 全部咨询",[t for t in turns if t["ticket"]],turns),
             metric("平均首次响应时长","期间创建且有他人文字回复的工单，按首次回复计算",responses,
                    f"{sum(r['hours'] for r in responses)/len(responses):.2f} 小时" if responses else "—"),
             metric("入职任务逾期数","当前快照：截止日期已过且未完成",overdue,len(overdue)),
             ratio("制度签收完成率","累计已签收人次 / 应签收人次",[r for r in signs if r["signed"]],signs)]
    return dict(metrics=metrics,topics={k:[t for t in turns if t["topic"]==k] for k in (*TOPICS,"其他")},
                unresolved={q:[t for t in failed if t["title"]==q] for q,_ in Counter(t["title"] for t in failed).most_common(10)})
