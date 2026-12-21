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

源码位于 `app/`。测试只使用临时目录、虚构文献和模拟接口。Windows 开发环境可按下列步骤运行。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -B -X utf8 tools\check.py
.\.venv\Scripts\python.exe -B -X utf8 tools\package.py
```

在浏览器中检查改动时使用独立的演示库。程序默认只在本机监听 18741 端口，同一台电脑请避免同时启动两套工作台。需要重建说明书时，编辑 `tools/guide_data.py`，在有微软雅黑的 Windows 环境中另行安装 ReportLab，运行 `python -B tools/make_guide.py`。检查重新生成的 PDF 与 HTML 后一起提交。

## 提交与发布

先运行 `python -B -X utf8 tools/privacy.py` 检查已暂存的版本。加上 `--history` 可检查本地所有分支和标签能到达的提交。默认规则会检查可疑私人路径、文件类型和凭据格式。可以在本地临时环境变量 `PAPERDESK_REVIEW_TERMS` 中用竖线分隔需要额外核对的词。请勿把个人词表写入源码或公共工作流。检查程序不会识别截图和 PDF 的正文，发布前请人工查看二进制资料、内置示例与发行包。

- 每次修改都在 Git 仓库中进行。检查 `git status` 和 `git diff --cached`，只暂存属于本次改动的文件。普通更新推送至 `main`，GitHub Actions 会用两个 Python 版本运行测试并试打包。
- 发布时在 `CHANGELOG.md` 新增形如 `## v0.1.1` 的版本标题。先运行 `python -B tools/package.py --version v0.1.1` 验证对应条目，检查 `dist` 内的 ZIP 和校验清单。示例版本号需改为实际新版本号。
- 在通过检查的提交上创建新的带注释标签，如 `git tag -a v0.1.1 -m "PaperDesk v0.1.1"`，然后 `git push origin v0.1.1`。版本标签会触发测试和发版任务，上传 Windows ZIP、PDF 和 SHA-256 校验清单。核对发行页和下载文件，旧版本标签保持不动。
- 新增运行所需文件时同时更新 `tools/package.py` 的发布清单和 `.gitignore`。不要打包开发工作目录，不要使用带真实数据的截图。
