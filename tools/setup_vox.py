"""Optional installation after the operator has obtained model access and run hf auth login."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
from vox_local import DIRECTORY, FILES, MARKER, REPO, REV, load
from providers import Problem


def install():
    root = APP / "运行数据" / DIRECTORY
    if root.resolve() != root.absolute():
        raise Problem("模型目录不能指向其他位置。")
    root.mkdir(parents=True, exist_ok=True)
    for name in (*FILES, MARKER, ".cache"):
        path = root / name
        if path.resolve() != path.absolute():
            raise Problem(f"请先检查模型目录中的 {name} 是否为链接。")

    os.environ.update(HF_ENDPOINT="https://huggingface.co", HF_HUB_DISABLE_TELEMETRY="1")
    from huggingface_hub import snapshot_download
    print("正在通过 Hugging Face 下载指定版本的 9 个文件，首次约 1.28 GB。", flush=True)
    snapshot_download(repo_id=REPO, revision=REV, allow_patterns=list(FILES),
                      local_dir=root, token=True, max_workers=3)

    print("正在校验文件并使用 CPU 离线试译。", flush=True)
    translate = load(root)
    sample = translate("The network delay is 5 ms.", "zh")
    if "5" not in sample or not any("\u4e00" <= char <= "\u9fff" for char in sample):
        raise Problem("试译未通过，请检查依赖版本。")
    print("英译中试译：", sample)
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        tmp.write(REV.encode("ascii"))
    Path(tmp.name).replace(root / MARKER)
    print("VoxNexus 0.6B 已就绪。请重新打开工作台设置，选择是否启用新文献自动翻译。")


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(f"请先在 https://huggingface.co/{REPO} 阅读并接受许可、取得访问权限，再用同一账号登录 hf。")
    try:
        if input("已获授权并同意安装该版本的模型和官方推理辅助脚本，输入 y 继续：").strip().lower() != "y":
            print("已取消。")
            return 1
        install()
        return 0
    except (EOFError, KeyboardInterrupt):
        print("已取消。")
    except Problem as exc:
        print(exc)
    except ImportError as exc:
        print(f"缺少依赖或版本不兼容（{exc.name}）。请按教程在工作台虚拟环境中安装。")
    except Exception as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code in (401, 403) or type(exc).__name__ == "LocalTokenNotFoundError":
            print("请确认模型访问已获批准，并使用相同账号执行 hf auth login。")
        else:
            print(f"安装未完成（{type(exc).__name__}）。请检查本机环境、网络和剩余磁盘空间。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
