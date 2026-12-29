// GitHub Pages uses only local sample files. All visitor input stays in memory.
const directoryUser = {name: "小林"};
const feed = document.querySelector(".chatFeed");
const composer = document.querySelector(".composer");
const input = composer.querySelector("textarea");
const send = composer.querySelector("button");
const dialog = document.getElementById("previewDialog");
const panel = document.getElementById("panelBody");
const tickets = [];
let lastTopic = "";

function node(tag, text, cls) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}

function action(label, run) {
  const button = node("button", label);
  button.type = "button";
  button.onclick = run;
  return button;
}

for (const slot of document.querySelectorAll("[data-icon]")) {
  slot.replaceWith(deskIcon(slot.dataset.icon));
}

const examples = {
  travel: {
    title: "示例报销制度", section: "三、差旅与日常费用标准",
    text: "北京、上海、广州、深圳的住宿费按每人每晚 600 元以内据实报销，其他中国大陆城市为 400 元。会议指定酒店或旺季超标需要另行审批。",
    follow: "那杭州呢？"
  },
  expense: {
    title: "示例报销制度", section: "四、报销材料与提交时限",
    text: "填好报销单，附上合规发票、付款凭证、支出明细和审批记录。差旅还要附出差申请、行程单和住宿明细。返程后 10 个工作日内提交，跨月时与次月第 3 个工作日取较早期限。",
    follow: "上海出差住宿上限是多少？"
  },
  onboarding: {
    title: "示例入职指南", section: "三、入职首日",
    text: "先到 HR 核对到岗信息、材料和合同，再和负责人确认导师及首周目标。领取设备后登录工作账号，核对所在部门和入职清单。"
  },
  leave: {
    title: "示例请假制度", section: "二、申请内容与审批",
    text: "一般计划性请假提前 3 个工作日申请，连续 5 个工作日及以上提前 10 个工作日。写明假别、起止时间、时长和交接安排，等负责人确认后再休假。",
    follow: "我的年假余额是多少？"
  },
  carry: {
    title: "示例年假制度", section: "五、跨年安排与额外福利假",
    text: "模拟公司会在每年 11 月核对未休情况。次年 3 月 31 日是内部复核节点，法定年休假不会在这天自动清零。具体安排可提交工单请 HR 核实。"
  },
  balance: {text: "这是你在示例台账中登记的可用余额。请假还需要提交申请并完成审批。", follow: "请假需要提前几天申请？"},
  private: {text: "你可以查询自己的年假余额。其他员工的个人台账仅限授权人员查看。"},
  unknown: {text: "这条问题超出了演示题目的范围。你可以转为模拟工单，体验 HR 如何接手处理。", follow: "出差怎么报销？"}
};

function classify(question) {
  if (/同事|别人|他人|其他人/.test(question)) return "private";
  if (/结转|跨年|清零/.test(question)) return "carry";
  if (/住宿|酒店/.test(question) || (lastTopic === "travel" && /北京|上海|杭州|深圳|广州/.test(question))) return "travel";
  if (/报销|发票|差旅|出差/.test(question)) return "expense";
  if (/入职|报到|新员工/.test(question)) return "onboarding";
  if (/请假|考勤|休假申请|审批/.test(question)) return "leave";
  if (/年假|年休假/.test(question)) return "balance";
  return "unknown";
}

function evidence(example) {
  const details = node("details");
  details.append(node("summary", example.title + " · 2.0 · " + example.section));
  const source = "samples/" + example.title + ".md";
  const link = node("a", "查看完整示例制度 ↗");
  link.href = "https://github.com/yanting-ZH/Firstmeet-ONBOARD/blob/main/" + source;
  link.target = "_blank";
  link.rel = "noopener";
  details.append(link);
  details.ontoggle = async () => {
    if (!details.open || details.querySelector("blockquote")) return;
    const quote = node("blockquote", "正在读取示例原文…");
    details.insertBefore(quote, link);
    try {
      const response = await fetch(source);
      if (!response.ok) throw Error();
      const sections = (await response.text()).split(/^## /m);
      const section = sections.find(part => part.startsWith(example.section));
      if (!section) throw Error();
      quote.textContent = section.slice(example.section.length).trim();
    } catch {
      quote.textContent = "暂时无法加载原文，请通过下方链接查看。";
    }
  };
  return details;
}

function ask(question) {
  if (!question) return;
  feed.querySelector(".conciergeGreeting")?.remove();
  const prompt = node("p", question, "question");
  const reply = node("article", undefined, "reply");
  lastTopic = classify(question);
  const example = examples[lastTopic];
  const signature = node("div", undefined, "botSignature");
  const avatar = node("img");
  avatar.src = "assets/xiaochu.svg";
  avatar.alt = "";
  signature.append(avatar, node("strong", "小初"), node("small", "示例回答"));
  reply.append(signature);
  if (lastTopic === "balance") {
    const card = node("section", undefined, "leaveCard");
    card.append(node("small", "小林 · 本年度年假余额"), node("strong", "7.5 天"));
    reply.append(card);
  }
  const city = lastTopic === "travel" && question.match(/北京|上海|杭州|深圳|广州/)?.[0];
  if (city) {
    const limit = city === "杭州" ? 400 : 600;
    reply.append(node("p", city + "出差的住宿费按每人每晚 " + limit + " 元以内据实报销。会议指定酒店或旺季超标需要另行审批。"));
  } else {
    reply.append(node("p", example.text));
  }
  if (example.title) reply.append(evidence(example));
  const actions = node("div", undefined, "previewActions");
  if (example.follow && example.follow !== question) {
    actions.append(action(example.follow, () => ask(example.follow)));
  }
  const transfer = action("转人工工单", () => {
    if (!ticket) {
      ticket = {id: tickets.length + 1, question, reply: ""};
      tickets.unshift(ticket);
      transfer.textContent = "查看工单 #" + ticket.id;
      updateTicketCount();
    }
    openTickets(ticket);
  });
  let ticket;
  actions.append(transfer);
  reply.append(actions);
  feed.append(prompt, reply);
  prompt.scrollIntoView({block: "start"});
}

function openPanel(title, movie = false) {
  document.getElementById("panelTitle").textContent = title;
  dialog.classList.toggle("movie", movie);
  panel.replaceChildren();
  dialog.showModal();
  panel.scrollTop = 0;
}

function updateTicketCount() {
  const count = tickets.filter(ticket => !ticket.reply).length;
  document.querySelector("#work span").textContent = count ? "我的工单 · " + count + " 待回复" : "我的工单";
}

function openTickets(selected) {
  openPanel("我的工单 · 模拟处理");
  if (!tickets.length) {
    panel.append(node("p", "还没有工单。在小初的回答下点击「转人工工单」，就能在这里跟进。"));
    return;
  }
  for (const ticket of selected ? [selected] : tickets) {
    const row = node("section", undefined, "ticket");
    const status = node("small");
    const body = node("div");
    function render() {
      status.textContent = "工单 #" + ticket.id + " · 小林 → HR 小周 · " + (ticket.reply ? "已回复" : "待回复");
      body.replaceChildren();
      if (ticket.reply) {
        body.append(node("strong", "HR 回复"), node("p", ticket.reply));
        return;
      }
      body.append(action("切换为 HR 回复", () => {
        const answer = node("textarea");
        answer.setAttribute("aria-label", "HR 回复内容");
        answer.rows = 3;
        answer.maxLength = 500;
        answer.value = "小林你好，已收到你的咨询。我会核对相关记录，并在工单中同步进展。";
        const submit = action("发送模拟回复", () => {
          ticket.reply = answer.value.trim();
          updateTicketCount();
          render();
        });
        submit.className = "primary";
        answer.oninput = () => { submit.disabled = !answer.value.trim(); };
        body.replaceChildren(node("p", "HR 小周 · 仅在当前页面模拟回复"), answer, submit);
        answer.focus();
      }));
    }
    row.append(status, node("p", ticket.question), body);
    panel.append(row);
    render();
  }
}

function startChat() {
  lastTopic = "";
  input.value = "";
  send.disabled = true;
  feed.replaceChildren(conciergeWelcome(ask));
  feed.scrollTop = 0;
}
composer.onsubmit = event => {
  event.preventDefault();
  ask(input.value.trim());
  input.value = "";
  send.disabled = true;
};
input.oninput = () => { send.disabled = !input.value.trim(); };
input.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!send.disabled) composer.requestSubmit();
  }
};
document.getElementById("watch").onclick = () => {
  openPanel("初见 · 三分钟演示", true);
  const video = node("video");
  video.src = "初见三分钟演示.mp4";
  video.controls = true;
  video.playsInline = true;
  panel.append(video);
  video.play().catch(() => { /* Playback is also available via native controls. */ });
};
dialog.querySelector(".dialogClose").onclick = () => dialog.close();
dialog.onclose = () => {
  // The close event may arrive after another panel has already opened.
  if (!dialog.open) panel.replaceChildren();
};
document.getElementById("work").onclick = () => openTickets();
document.getElementById("travel").onclick = () => ask("上海出差住宿上限是多少？");
document.getElementById("restart").onclick = startChat;
document.getElementById("reset").onclick = () => {
  tickets.length = 0;
  updateTicketCount();
  startChat();
};
startChat();
if (location.hash === "#video") document.getElementById("watch").click();
