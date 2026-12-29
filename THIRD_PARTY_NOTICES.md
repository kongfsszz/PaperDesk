# PaperDesk 第三方组件与源码

PaperDesk 采用 [GNU AGPL 第 3 版](LICENSE)（`AGPL-3.0-only`）。第三方组件由各自的权利人授权。下表链接指向对应版本的项目说明、许可信息和源代码下载。

## Windows 安装依赖

官方 Windows ZIP 以源码形式提供 PaperDesk。首次运行 `01_安装环境.cmd` 时，安装程序在本地创建 `.venv`，通过 pip 按 [requirements.txt](requirements.txt) 安装以下依赖。ZIP 不包含这套环境或依赖的二进制包。

| 组件及源码 | 用途 | 上游许可 |
| --- | --- | --- |
| [PyMuPDF 1.28.0](https://pypi.org/project/PyMuPDF/1.28.0/#files) 和 [MuPDF](https://github.com/ArtifexSoftware/mupdf) | 读取 PDF、提取文字和渲染页面 | 本项目使用 GNU AGPL 第 3 版授权，Artifex 另有商业授权 |
| [Requests 2.34.2](https://pypi.org/project/requests/2.34.2/#files) | 发送 HTTP 请求 | Apache-2.0 |
| [certifi 2026.11.20](https://pypi.org/project/certifi/2026.11.20/#files) | 提供根证书集合 | MPL-2.0 |
| [charset-normalizer 3.5.3](https://pypi.org/project/charset-normalizer/3.5.3/#files) | 检测字符编码 | MIT |
| [idna 3.22](https://pypi.org/project/idna/3.22/#files) | 处理国际化域名 | BSD-3-Clause |
| [urllib3 2.8.1](https://pypi.org/project/urllib3/2.8.1/#files) | 处理 HTTP 连接与传输 | MIT |

PyMuPDF 和 MuPDF 的授权选项见 [Artifex 的说明](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)。安装后可在 `.venv\Lib\site-packages` 下查看各组件的发行元数据和随附许可文件。如自行打包这些组件，请保留上游声明，并按各自许可提供相应文件和源码。

## 运行环境与可选工具

用户自行安装 [CPython](https://docs.python.org/3/license.html) 和浏览器。可选的 Codex CLI、外部模型服务由用户另行配置。维护者仅在重新生成说明书时需要 [ReportLab](https://pypi.org/project/reportlab/)。这些工具均未打入 PaperDesk Windows ZIP。

## 可选的本地翻译模型

VoxNexus 适配器使用用户另行安装的 [PyTorch](https://github.com/pytorch/pytorch)、[Transformers](https://github.com/huggingface/transformers)、[Hugging Face Hub](https://github.com/huggingface/huggingface_hub)、[safetensors](https://github.com/huggingface/safetensors) 和 [tokenizers](https://github.com/huggingface/tokenizers)。Windows ZIP 不含这些依赖、模型权重或上游推理辅助脚本。

用户可自行在 [VoxNexus-MT-0.6B 模型页](https://huggingface.co/voxnexusai/VoxNexus-MT-0.6B) 阅读模型条款并申请权限。可选安装工具下载和核验指定版本的模型文件、推理辅助脚本和随附的 `LICENSE`、`NOTICE`、`GEMMA_TERMS`，保存在本机模型目录。模型和依赖遵循各自的许可条件。

## 获取与重建 PaperDesk

在[发行页](https://github.com/kongfsszz/PaperDesk/releases)选择与所用版本相同的标签，下载 **Source code (zip)**。解压后，在项目根目录运行 `python -B -X utf8 tools/package.py` 即可生成 Windows ZIP。安装与构建步骤见[维护说明](docs/maintenance.md)。
