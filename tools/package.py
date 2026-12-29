"""Build a public Windows ZIP from a fixed list, never from a running library tree."""
import argparse
import hashlib
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist"
NAME = "PaperDesk-Windows-x64.zip"
GUIDE = "PaperDesk-Guide-zh-CN.pdf"
APP = """abstract_layout.py abstracts.py archive.py author_index.py bibliography.py caj_reader.py codex_link.py desktop.py shortcuts.py duplicate_review.py
explorer_window.py knowledge.py library_view.py original_reader.py model_center.py paper_ai.py paper_review.py paper_tray.py paperdesk_mcp.py
providers.py reading_extract.py reminder_prefs.py research.py research_index.py retrieval.py review_assist.py source_probe.py supplements.py topic_rules.py
appearance.css appearance.js library.css library.js library_examples.js navigation.css navigation.js research.css research.html research.js
paper.css paper.html paper.js
local_translation.py translate.html translate.css translate.js bilingual.py bilingual.html bilingual.css bilingual.js
auto_translate.py chinese_pdf.py vox_local.py translation_guide.html translation_guide.css
layout_jobs.py layout_pdf.py layout_flow.py prose_math.py display_context.py
review.css review.html review.js settings.html ui.css ui.js 待确认核对.html 模型设置.html 研究工作台.html 首页.html 论文库.html 论文写作.html
chatvault_link.py workspace.py workspace.html workspace.js workspace.css writing_match.py claim_review.py citations.py references.js"""
FILES = [
    "00_安装与使用说明.html", "00_安装与使用说明.pdf", "01_安装环境.cmd", "02_启动工作台.cmd",
    "03_停止工作台.cmd", "04_连接Codex.cmd", "05_桌面与自启.cmd", "requirements.txt", "README.md", "CHANGELOG.md",
    "LICENSE", "THIRD_PARTY_NOTICES.md", "tools/package.py", "tools/setup_vox.py",
    "docs/parameters.png", "docs/maintenance.md", "docs/workspace.md",
    *("app/" + n for n in APP.split()),
    *("app/托盘图标/" + n + ".ico" for n in ("watch", "busy", "warning", "stop")),
]


def read_source(name):
    path = ROOT / name
    if path.resolve(strict=True) != path or not path.is_file() or '..' in Path(name).parts:
        raise RuntimeError(f"Unexpected path: {name}")
    data = path.read_bytes()
    if not data:
        raise ValueError(f"Empty file: {name}")
    if path.suffix in {".ico", ".png", ".pdf"}:
        return data
    text = data.decode("utf8")
    if re.search(r'(?i)(?:[A-Z]:[/\\]Users[/\\]|wxid_[\w-]{5,}|sk-[a-z0-9_-]{24,}|gh[pousr]_\w{24,}|github_pat_\w{20,}|window\.paperdeskEntrance\s*=\s*["\x27][\w-]{20,})', text):
        raise ValueError(f"Possible account or personal data in {name}")
    if path.suffix == ".py":
        compile(text, name, "exec")
    if path.suffix == ".cmd":
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return data


def notes(version):
    if not re.fullmatch(r'v\d+\.\d+\.\d+', version):
        raise ValueError("Expected vMAJOR.MINOR.PATCH")
    chunks = (ROOT / "CHANGELOG.md").read_text(encoding="utf8").split("\n## ")
    for section in chunks[1:]:
        title, _, body = section.partition("\n")
        if title.strip() == version and body.strip():
            return body.strip() + "\n"
    raise ValueError(f"Missing CHANGELOG entry for {version}")


def build(version=None):
    if len(FILES) != len(set(FILES)):
        raise ValueError("Duplicate filename")
    contents = {name: read_source(name) for name in FILES}
    OUT.mkdir(exist_ok=True)
    target = OUT / NAME
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in contents.items():
            info = zipfile.ZipInfo("PaperDesk/" + name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() or len(archive.namelist()) != len(FILES):
            raise ValueError("Archive verification failed")
        for name, data in contents.items():
            if archive.read("PaperDesk/" + name) != data:
                raise ValueError(f"Archive mismatch: {name}")
    shutil.copyfile(ROOT / "00_安装与使用说明.pdf", OUT / GUIDE)
    lines = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name for p in (target, OUT / GUIDE)]
    (OUT / "SHA256SUMS.txt").write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    if version:
        (OUT / "release-notes.md").write_bytes(notes(version).encode("utf8"))
    print(f"Verified {len(FILES)} files in {target.name}")
    print("\n".join(lines))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", help="Generate release notes for a tag such as v0.1.0")
    build(parser.parse_args().version)
