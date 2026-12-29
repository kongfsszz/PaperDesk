"""Typeset a searchable, reflowed Chinese reading copy from completed translations."""
import re

import fitz


WIDTH, HEIGHT = fitz.paper_size("a4")
LEFT, RIGHT = 48, WIDTH - 48
TOP, BOTTOM = 82, HEIGHT - 64
INK = (0.09, 0.18, 0.24)
MUTED = (0.29, 0.39, 0.44)
TEAL = (0.01, 0.41, 0.35)
RULE = (0.82, 0.88, 0.88)


def _lines(text, font, size):
    """Wrap by rendered width, keeping Latin words intact unless a token is too long."""
    for raw in text.splitlines():
        line = raw.expandtabs(4).strip()
        widths = font.char_lengths(line, fontsize=size)
        start = 0
        while start < len(line):
            end, used = start, 0
            while end < len(line) and used + widths[end] <= RIGHT - LEFT - 2:
                used += widths[end]
                end += 1
            if end < len(line):
                if line[end].isascii() and line[end].isalnum():
                    split = end
                    while split > start and line[split-1].isascii() and line[split-1].isalnum():
                        split -= 1
                    if split > start:
                        end = split
                while end > start+1 and (line[end] in '，。！？；：、”’）》】」…,.!?;:)]%'
                                         or line[end-1] in '“‘（《【「(['):
                    end -= 1
            end = max(start+1, end)
            yield line[start:end].rstrip()
            start = end
            while start < len(line) and line[start].isspace():
                start += 1


def _running_text(page, font, bold, number, total):
    """Draw consistent page furniture after pagination is known."""
    page.draw_rect((LEFT, 34, LEFT+4, 48), color=None, fill=TEAL)
    for y in (59, HEIGHT-49):
        page.draw_line((LEFT, y), (RIGHT, y), color=RULE, width=0.7)
    head = fitz.TextWriter(page.rect)
    head.append((LEFT+12, 45), "PaperDesk", font=bold, fontsize=12)
    head.append((RIGHT-42, 45), "中文译稿", font=font, fontsize=10.5)
    head.write_text(page, color=TEAL)
    foot = fitz.TextWriter(page.rect)
    foot.append((LEFT, HEIGHT-30), "机器翻译  ·  数值、公式与引文请核对原件", font=font, fontsize=9)
    label = f"{number:02d}  /  {total:02d}"
    foot.append((RIGHT-bold.text_length(label, 10), HEIGHT-30), label, font=bold, fontsize=10)
    foot.write_text(page, color=MUTED)


def render(document, results, model_label):
    """Return PDF bytes. Results are keyed by the integer block IDs of Reader.prepare."""
    pages = document["pages"]
    if not any(p["blocks"] for p in pages):
        raise ValueError("没有可生成中文译稿的正文。")
    for source in pages:
        for block in source["blocks"]:
            value = results.get(block["id"])
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"原文第 {source['page']} 页仍有段落未翻译。")
    title = str(document.get("title") or "未命名文献").strip()
    font, bold = fitz.Font("cjk"), fitz.Font("hebo")
    size, leading = 11.5, 20
    with fitz.open() as pdf:
        pdf.set_metadata({"title": title+" · 中文译稿", "creator": "PaperDesk",
                          "subject": "本地机器翻译 · "+str(model_label)})
        page = pdf.new_page(width=WIDTH, height=HEIGHT)
        writer = fitz.TextWriter(page.rect)
        y = TOP

        def advance():
            nonlocal page, writer, y
            writer.write_text(page, color=INK)
            page = pdf.new_page(width=WIDTH, height=HEIGHT)
            writer = fitz.TextWriter(page.rect)
            y = TOP

        def marker(source, continued=False):
            nonlocal y
            label = f"原文第 {source['page']} 页"
            if source.get("ocr"):
                label += "  ·  OCR 识别"
            if continued:
                label += "  ·  续"
            page.draw_rect((LEFT, y-10, RIGHT, y+12), color=None, fill=(0.92, 0.96, 0.95))
            page.draw_rect((LEFT, y-10, LEFT+3, y+12), color=None, fill=TEAL)
            writer.append((LEFT+11, y+4), label, font=font, fontsize=10)
            y += 33

        for line in _lines(title, bold, 19):
            if y+26 > BOTTOM:
                advance()
            writer.append((LEFT, y+9), line, font=bold, fontsize=19)
            y += 25
        info = f"原文共 {len(pages)} 页    ·    翻译模型  {model_label}"
        for line in _lines(info, font, 9.5):
            if y+16 > BOTTOM:
                advance()
            writer.append((LEFT, y+7), line, font=font, fontsize=9.5)
            y += 16
        y += 20
        for source in pages:
            if y+33+leading > BOTTOM:
                advance()
            marker(source)
            if not source["blocks"]:
                writer.append((LEFT, y), "此页没有可提取的文字，请查看原件。", font=font, fontsize=10.5)
                y += leading+7
            for block in source["blocks"]:
                text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", results[block["id"]])
                lines = list(_lines(text, font, size))
                for i, line in enumerate(lines):
                    if y > BOTTOM or (i == 0 and len(lines) > 1 and y+leading > BOTTOM):
                        advance()
                        marker(source, continued=True)
                    writer.append((LEFT, y), line, font=font, fontsize=size)
                    y += leading
                y += 7
            y += 6
        writer.write_text(page, color=INK)
        for i, sheet in enumerate(pdf, start=1):
            _running_text(sheet, font, bold, i, len(pdf))
        pdf.subset_fonts()
        return pdf.tobytes(garbage=3, deflate=True)
