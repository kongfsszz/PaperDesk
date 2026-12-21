# PaperDesk · 个人论文工作台

> **这个项目完全由 AI 制作。** 人提出需求、试用并反馈，OpenAI Codex 编写了 PaperDesk 的程序代码、界面、测试、项目介绍和使用说明。第三方软件与依赖由各自的作者维护。

写论文时，记得某篇文章用过一个参数，却想不起原句在哪里？PaperDesk 能从你电脑上的论文里找出候选数值、单位和出处。点击页码可以回看上下文，再打开 PDF 核对实验条件。

[下载 Windows 版](https://github.com/kongfsszz/PaperDesk/releases/latest/download/PaperDesk-Windows-x64.zip) · [安装与使用说明（PDF）](https://github.com/kongfsszz/PaperDesk/releases/latest/download/PaperDesk-Guide-zh-CN.pdf) · [版本记录](CHANGELOG.md) · [反馈问题](https://github.com/kongfsszz/PaperDesk/issues)

![Windows 自动测试](https://github.com/kongfsszz/PaperDesk/actions/workflows/windows.yml/badge.svg?branch=main)

## 先试一次

1. 准备 Windows 10 或 11 x64、Edge 或 Chrome，以及带 pip 和 venv 的 [64 位 Python](https://www.python.org/downloads/windows/)。本项目在 Python 3.10 和 3.11 上测试。
2. 下载上方 ZIP，**完整解压**到有写入权限的短路径，例如 `D:\PaperDesk`。首次双击 `01_安装环境.cmd`，联网安装 [依赖](requirements.txt)。
3. 双击 `02_启动工作台.cmd`。首页出现“正在监测”后，点击“打开收件箱”，放入一份有文字层的 PDF **副本**。处理成功后，程序会把该文件移到归档目录。
4. 等它出现在论文库中，输入题名或关键词，点击“查找全文和页码”。关闭网页后，托盘程序继续监测。要退出，请右键托盘图标，或运行 `03_停止工作台.cmd`。

首次打开是空库。默认只用本地规则，无需模型账户。没有现成论文时，可以先点击“查看试跑示例”。

## 从论文到证据

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 整理新下载的论文 | 放进 `app\00_收件箱`。程序会按研究方向、期刊或会议、发表年份分层归档。 |
| 增加自己的方向 | 进入“模型设置 → 自动归档 → 不使用大模型”，填写方向和关键词，试分类后保存。 |
| 处理疑似重复或题录缺失 | 进入“核对与查重”，对照原件确认。移入论文回收站的文件可以还原。 |
| 查跨论文证据 | 在“跨论文检索”输入问题，或在“参数证据库”按单位、参数类别和复核状态筛选。 |
| 阅读一篇论文 | “论文深读”按研究问题、创新点、方法、关键结论和局限性列出候选原句。 |

下图用**虚构论文和演示数据**展示如何对照两篇文章的参数。数值仅用于说明界面。

![参数证据库展示两个候选值、原文、页码和复核入口](docs/parameters.png)

文件页从 1 开始计数，可能与印刷页码不同。参数、用途和 AI 概述需要人工核实。扫描件、加密 PDF 和部分 CAJ 可能无法提取足够的正文。

## 两种可选的 Codex 连接

**让工作台调用模型。** 安装 [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) 并使用自己的账户登录。点击首页“Codex 连接”刷新账户、选择模型，再到“自动归档”启用模型。也可以在“模型服务”中配置自己的外部 API。

**让 Codex 查询论文库。** 安装并初始化后，运行 `04_连接Codex.cmd`，确认注册本地 `paperdesk` MCP 服务。新开一个 Codex 对话，试着问下面这个问题。

> 查我的论文库，比较几篇论文中同一实验参数的取值。请逐篇列出原题、原句、数值、单位、适用条件和文件页码，区分仿真设定与实测结果。

服务提供六个只读工具，涵盖题录、原句、参数、分项摘录、文件页和库状态。它只返回已归档的论文，排除待确认、重复下载及回收站里的记录。

## 数据与更新

- 收件箱只监测顶层文件。原文在 `app\论文库`，索引、人工复核和配置在 `app\运行数据`。不要把使用后的目录或运行日志直接上传到公开仓库。
- 本地归档和检索可以离线使用。启用模型后，题名、摘要或所选正文会发给选定的服务，可能消耗额度。Codex 查证返回的片段和路径会进入发起查询的对话。
- 更新前先退出工作台，备份整个 `app` 目录。下载新版本后参照[升级说明](docs/maintenance.md#更新自己的安装)。分享给别人时请发[最新发行版](https://github.com/kongfsszz/PaperDesk/releases/latest)。
- 开发、测试和发布步骤见[维护说明](docs/maintenance.md)。若发现问题，提交反馈前请替换真实题名、账户、路径和密钥。
