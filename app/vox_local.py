"""Optional CPU-only translation from a pinned, separately authorized local download."""
import gc
import hashlib
from importlib.util import find_spec
import os
from pathlib import Path
import threading
import time

from providers import Problem

REPO = "voxnexusai/VoxNexus-MT-0.6B"
REV = "0f3bb0c06bba828f2fba129c598f95b76539ee19"
DIRECTORY = "VoxNexus-MT-0.6B"
MARKER = ".paperdesk-ready"
# LFS SHA-256 values and ordinary Git blob IDs at REV. Pin executable code by SHA-256 too.
FILES = {
    "model.safetensors": "97381c13abbfd9252c5961b6eef74f62a58c6c09ba7fe4155f323a2109a82a4a",
    "tokenizer.json": "140a2e2e8fb41d330eac5d4c5d9ebc6aa7cfee3d64451cffa88b9bc47e3f1f17",
    "config.json": "67c2253e97b90ff29d42b3c51b86fb1fa88d13a8",
    "generation_config.json": "96441e4ad14ccb07971ec89b458ea2df890e49e5",
    "tokenizer_config.json": "163a33d94d651337d981f9c86ebc69004b887eaa",
    "hf_textonly.py": "f3c540c34b77ae43b995bca7f87221030a74a7aa",
    "LICENSE": "315635eb988140fb5e85dbd3e6ffcdeb96f0ff00",
    "NOTICE": "3d290c022280dee25de97a12cbbbd9efc5ee6221",
    "GEMMA_TERMS": "baf3f676fc9419e323d71bd9f2654a7ae59af166",
}


def available(state: Path) -> bool:
    """Only inspect the marker, paths and module specs. No model imports or network."""
    root = Path(state) / DIRECTORY
    try:
        marker = root / MARKER
        return (marker.is_file() and marker.stat().st_size == len(REV)
                and marker.read_bytes() == REV.encode("ascii")
                and all((root / name).is_file() for name in FILES)
                and all(find_spec(name) is not None for name in ("torch", "transformers")))
    except (OSError, ImportError, ValueError):
        return False


def _verify(root):
    helper = bytearray()
    for name, expected in FILES.items():
        path = root / name
        if path.resolve(strict=True) != path.absolute() or not path.is_file():
            raise Problem("VoxNexus 文件路径异常，请重新安装。")
        digest = (hashlib.sha1(f"blob {path.stat().st_size}\0".encode("ascii"))
                  if len(expected) == 40 else hashlib.sha256())
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
                digest.update(chunk)
                if name == "hf_textonly.py":
                    helper.extend(chunk)
        if digest.hexdigest() != expected:
            raise Problem(f"VoxNexus 文件 {name} 校验失败，请重新安装。")
    return bytes(helper)


def load(root: Path):
    helper = _verify(root)
    if hashlib.sha256(helper).hexdigest() != "15c3dc3886f9ea6be215e2a46549eca4d0f76d40c18e2fcaa165471852560af6":
        raise Problem("VoxNexus 官方辅助脚本的 SHA-256 校验失败。")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_PROGRESS_BARS="1",
                      TOKENIZERS_PARALLELISM="false")
    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    torch.set_num_threads(min(4, os.cpu_count() or 1))
    # Execute exactly the verified upstream file, never a neighboring .pyc or import path.
    namespace = {"__name__": "hf_textonly"}
    exec(compile(helper, "hf_textonly.py", "exec"), namespace)
    namespace["register_t5gemma2_text_only"]()
    options = dict(local_files_only=True, token=False, trust_remote_code=False)
    tokenizer = AutoTokenizer.from_pretrained(root, **options)
    model = AutoModelForSeq2SeqLM.from_pretrained(
        root, **options, use_safetensors=True, dtype=torch.float32
    )
    # Nested encoder weights can remain BF16 after loading. Convert all shared layers.
    model = model.to("cpu").float().eval()

    def infer(text, target):
        source, dest = ("eng_Latn", "zho_Hans") if target == "zh" else ("zho_Hans", "eng_Latn")
        tags = tokenizer.convert_tokens_to_ids([f"<src={source}>", f"<tgt={dest}>"])
        if None in tags or tokenizer.unk_token_id in tags:
            raise Problem("VoxNexus 的语言标记不可用，请检查分词器。")
        ids = [tokenizer.bos_token_id, *tags,
               *tokenizer.encode(text, add_special_tokens=False), tokenizer.eos_token_id]
        with torch.inference_mode():
            output = model.generate(input_ids=torch.tensor([ids]), max_new_tokens=512, do_sample=False)[0]
        if len(output) > 512 and int(output[-1]) not in stop_ids:
            raise Problem("译文达到长度上限，请缩短原文。")
        result = tokenizer.decode(output, skip_special_tokens=True).strip()
        if not result:
            raise Problem("VoxNexus 返回空译文，请检查原文。")
        return result

    ends = model.generation_config.eos_token_id
    stop_ids = ends if isinstance(ends, list) else [ends]
    return infer


_lock = threading.Lock()
_engine = _root = _timer = None
_last = 0.0
_IDLE = 600


def _expire():
    global _engine, _root, _timer
    with _lock:
        remaining = _last + _IDLE - time.monotonic()
        if remaining > 0:
            _timer = threading.Timer(remaining, _expire)
            _timer.daemon = True
            _timer.start()
        else:
            _engine = _root = _timer = None
            gc.collect()


def translate(state: Path, text: str, target: str) -> str:
    """Share a single model across interactive requests and the archive worker."""
    global _engine, _root, _timer, _last
    if target not in ("zh", "en") or not isinstance(text, str) or not text.strip():
        raise Problem("VoxNexus 仅支持中英互译，请检查输入。")
    root = Path(state) / DIRECTORY
    with _lock:
        try:
            if _engine is None or root != _root:
                if not available(state):
                    raise Problem("请先安装本地 VoxNexus 模型。")
                _engine = None
                _engine = load(root)
                _root = root
            return _engine(text, target)
        except Problem:
            raise
        except Exception as exc:
            raise Problem(f"VoxNexus 无法完成翻译（{type(exc).__name__}），请检查依赖和模型文件。") from None
        finally:
            _last = time.monotonic()
            if _engine is not None and _timer is None:
                _timer = threading.Timer(_IDLE, _expire)
                _timer.daemon = True
                _timer.start()
