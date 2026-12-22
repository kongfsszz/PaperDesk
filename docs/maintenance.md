# 安装更新与项目维护

PaperDesk 是使用 AI 编写的个人论文工作台，本说明也由 AI 生成。用户数据只属于各自的本地安装。GitHub 用于维护程序和分发版本。

## 更新自己的安装

从 v0.4.0 起，内置备份与恢复入口及接口已移除。旧备份文件不会被自动删除。如需使用旧备份，请保留相应版本的程序，在原版本中还原。操作前先退出托盘并将整个旧安装目录另存到安全位置。

如果要移动安装路径，先在旧位置运行 `05_桌面与自启.cmd`，输入 3 和 4 取消旧的登录自启和桌面图标。安装到新位置后再次运行 05，按需输入 1 和 2 重新设置。在 Windows 设置中手动禁用过启动项时，还需在“应用 → 启动”中检查 PaperDesk 是否允许启动。同名快捷方式属于其他安装时，程序不会覆盖或移除它。

1. 右键托盘退出或双击 `03_停止工作台.cmd`，等监测停止。备份旧版本整个 `app` 文件夹，特别是 `运行数据`、`论文库`、`00_收件箱`、`重复下载` 和可能存在的 `论文回收站`。
2. 阅读目标版本的[更新记录](https://github.com/kongfsszz/PaperDesk/releases)，下载 `PaperDesk-Windows-x64.zip` 并解压到临时目录。确认没有单独的迁移要求后，把里面的程序文件合并到原安装目录，覆盖同名程序文件，保留自己的数据文件夹。请勿用空目录替换原有的整个 `app` 目录。
3. 再运行 `01_安装环境.cmd` 和 `02_启动工作台.cmd`。确认论文数量和几篇原文能正常打开后再整理备份。换电脑时请重新安装 Python 依赖，按需登录自己的账户。
4. 如果安装路径改变，先检查 `codex mcp get paperdesk`。确认它指向不再使用的旧安装后，才用 `codex mcp remove paperdesk` 解除旧路径，再在新位置运行 `04_连接Codex.cmd`。

## 开发和测试

源码位于 `app/`。日常修改在本机跑通本次改动涉及的操作，或运行一项相关测试即可。已经验证过的改动可以直接复用结果。涉及文件移动、删除或恢复时使用临时样本。

需要完整回归或排查打包问题时，可在 GitHub Actions 手动运行 Windows 工作流，也可在 Windows 本机使用以下命令。完整测试使用临时目录、虚构文献和模拟接口。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -B -X utf8 tools\check.py
.\.venv\Scripts\python.exe -B -X utf8 tools\package.py
```

在浏览器中检查改动时使用独立的演示库。程序默认只在本机监听 18741 端口，同一台电脑请避免同时启动两套工作台。需要重建说明书时，编辑 `tools/guide_data.py`，在有微软雅黑的 Windows 环境中另行安装 ReportLab，运行 `python -B tools/make_guide.py`。检查重新生成的 PDF 与 HTML 后一起提交。

## 提交与发布

公开前对本次暂存内容运行一次 `python -B -X utf8 tools/privacy.py`。新增或修改截图、PDF 时另行查看其中的内容，防止公开个人资料。只有排查历史泄露时才需加 `--history`。个人审查词表可在本机用临时环境变量 `PAPERDESK_REVIEW_TERMS` 设置，请勿提交到仓库。

- 每批公开源码更新同步发布一个 GitHub Release。多个相关提交共用一个版本，在该批最后一个提交上创建标签。完整测试仅在拉取请求或手动触发时运行。
- 发布前在 `CHANGELOG.md` 写入版本号和面向使用者的更新说明，创建同名带注释标签，例如 `## v1.0.0` 和 `git tag -a v1.0.0 -m "PaperDesk v1.0.0"`。使用实际的新版本号，保留已有标签。一起推送 `main` 和新标签，单独推送分支不会触发打包。
- 推送新标签后，GitHub 直接打包一次并上传 Windows ZIP、PDF 和 SHA-256 清单。确认发行页及附件生成即可。遇到打包或下载异常时再做本地构建和下载比对。
- 新增运行所需文件时同时更新 `tools/package.py` 的发布清单和 `.gitignore`。不要打包开发工作目录，不要使用带真实数据的截图。
- 变更依赖时同步更新 [第三方组件与源码](../THIRD_PARTY_NOTICES.md) 中的版本、许可和源码链接。Windows ZIP 保留 [LICENSE](../LICENSE)、第三方说明、程序源码、安装与打包脚本。分享时请提供同一标签的发行页。
