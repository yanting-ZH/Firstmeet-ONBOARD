if(window===window.top){
 const entry=document.createElement("a");entry.textContent="✦ 导航 / 学习模式";entry.href="/guide?from="+encodeURIComponent(location.pathname+location.search);entry.style.cssText="position:fixed;bottom:12px;right:16px;z-index:20;padding:7px 14px;background:#213f60;color:white;border-radius:22px;text-decoration:none;font:14px/1.5 system-ui";document.body.append(entry);
}
