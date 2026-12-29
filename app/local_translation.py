"""English ↔ Chinese via an optional local adapter or a loopback chat server."""
import http.client
import json
from pathlib import Path
import re

from providers import Problem

HERE = Path(__file__).resolve().parent
MAX_CHARS = 12000


def chunks(text, limit):
    # Preserve paragraph breaks. Prefer sentences to a hard cut, including for PDF text.
    for line in re.split(r"(\n+)", text):
        if not line.strip():
            if line:
                yield line
            continue
        line = line.strip()
        while len(line) > limit:
            boundaries = [m.end() for m in re.finditer(r"[。！？]|(?<=[.!?])\s+", line[:limit])]
            end = boundaries[-1] if boundaries else 0
            if end < limit // 3:
                end = max(line.rfind(c, 0, limit) + 1 for c in " \t，；,;")
            if end < limit // 3:
                end = limit
            yield line[:end].strip()
            line = line[end:].lstrip()
        if line:
            yield line


def chat(config, model, text, target):
    port = config.get("port")
    if type(port) is not int or not 1 <= port <= 65535:
        raise Problem("请在本地翻译配置中指定本机模型端口。")
    language = "中文" if target == "zh" else "英语"
    prompt = f"将以下文本翻译为{language}，注意只需要输出翻译后的结果，不要额外解释：\n\n{text}"
    payload = dict(model=model, messages=[dict(role="user", content=prompt)], stream=False,
                   max_tokens=1500, temperature=0.2)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=150)
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(payload).encode(),
                     {"Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status != 200:
            raise Problem("本机模型未接受请求，请核对模型名和服务状态。")
        item = json.loads(res.read(1024 * 1024))["choices"][0]
        if item.get("finish_reason") == "length":
            raise Problem("译文达到模型长度上限，请分段翻译。")
        return item["message"]["content"].strip()
    finally:
        conn.close()


def dispatch(folder, data):
    # A local install can supply an adapter for non-chat models. Never import from user data.
    if (HERE / "translation_adapter.py").is_file():
        from translation_adapter import models, translate
    else:
        config_file = Path(folder) / "本地翻译.json"
        config = json.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.is_file() else {}
        models = config.get("models", {})
        import vox_local
        installed = vox_local.available(Path(folder))
        if installed and isinstance(models,dict):
            models = {**models, "vox": "VoxNexus · 0.6B"}
        def translate(key, text, target):
            if installed and key == "vox":
                return vox_local.translate(Path(folder), text, target)
            return chat(config, key, text, target)
    if not isinstance(models, dict) or not all(isinstance(k,str) and isinstance(v,str)
                                               for k,v in models.items()):
        raise Problem("请检查本地翻译的模型列表。")
    if data.get("op") == "models":
        return {"models": models}
    key = data.get("model")
    target = data.get("target")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_CHARS:
        raise Problem("请输入 1 至 12000 个字符。")
    if key not in models or target not in ("zh", "en"):
        raise Problem("请重新选择翻译模型和语言。")
    parts = []
    try:
        for part in chunks(text.strip().replace("\r\n", "\n"), 320 if key == "vox" else 850):
            if not part.strip():
                parts.append(part)
                continue
            result = translate(key, part, target)
            if not isinstance(result, str) or not result.strip():
                raise Problem("本机模型返回了空译文，请缩短段落重试。")
            if parts and target == "en" and not parts[-1].endswith("\n"):
                parts.append(" ")
            parts.append(result.strip())
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, AttributeError):
        raise Problem("本地翻译服务未就绪。请检查本机模型或稍后重试。") from None
    return {"translation": "".join(parts)}
