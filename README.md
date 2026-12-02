# 初见 Onboard

在 PyCharm 打开本目录，选择 Python 3.11 解释器。新建环境时先执行 `python -m pip install -r requirements.txt`。运行 app.py，浏览器会自动打开初见。默认地址为 http://127.0.0.1:8765，重复启动会打开已有实例；若该端口被其他程序占用，将使用 8768 至 8777 中可用的端口，实际地址见启动窗口 。使用系统 Python 3.11 时也可以双击“启动初见.cmd”。停止 PyCharm 的运行进程或关闭启动窗口即可停止服务。

首次打开创建管理员。以后管理员选择“管理后台”，员工选择“员工登录”。阶段 2 开始提供员工维护。账户和会话保存在 data/onboard.sqlite，备份业务数据时先停止服务，再单独复制 data 目录。

## 员工与组织架构

运行新版前先停止旧的初见进程，再运行 app.py。管理员进入「员工管理」可新增、编辑、停用员工或重置密码。HR 可维护普通员工，系统管理员可维护四种角色。批量导入请先下载四列 CSV 模板，上传后填写本批初始密码并检查逐行预览，点击确认后才保存。所有启用账号都可查看「组织架构」。

本机验收数据库已使用用户提供的登录清单导入 27 个示例账号。管理员继续使用首次创建工作空间时的凭据。新建空数据库时由管理员自行录入或导入员工。

## 阶段版本

`git switch -c review-stage-2 stage-2` 从阶段 2 标签创建验收分支。

`git switch -c review-stage-1 stage-1` 从阶段 1 标签创建验收分支。标签保存代码，业务数据库单独保存在本机。

## WeKnora

官方 main 源码快照在 vendor/WeKnora-main，提交 975b10c3df8b99c6ec0917fb034e5d4a6dadec71。全新检出本项目时可从 https://codeload.github.com/Tencent/WeKnora/zip/975b10c3df8b99c6ec0917fb034e5d4a6dadec71 获取并解压到该目录。第三方源码、本机凭据与数据库均排除在初见的 Git 历史之外。

本机已按该源码版本配置 v0.9.1 镜像。Windows 重启并启动 Docker Desktop 后，在 vendor/WeKnora-main 目录执行 `docker compose up -d --wait`，用 `docker compose ps` 检查服务，打开 http://127.0.0.1:8766 。API 使用回环端口 8767。停止使用 `docker compose down`。保留 .env 和 Docker 数据卷以供下次启动。模型配置和与初见的知识库联调在后续阶段进行。

