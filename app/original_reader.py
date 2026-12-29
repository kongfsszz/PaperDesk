"""In-app original pages. Only accept catalog IDs or validated supplement/inbox requests."""
import base64
from contextlib import closing
import threading

from providers import Problem

_render_lock = threading.Lock()


def _image(page):
    import fitz
    scale = min(3, 2300/max(page.rect.width, page.rect.height, 1))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    return base64.b64encode(pix.tobytes('png')).decode('ascii')


def _decode(content, pdf, number):
    import fitz
    if pdf or content.startswith(b'%PDF-'):
        with fitz.open(stream=content,filetype='pdf') as doc:
            if doc.needs_pass:
                raise Problem('这份 PDF 需要密码，暂时无法在工作台预览。')
            if number > len(doc):
                raise Problem('页码超出原文范围。')
            page = doc[number-1]
            return dict(page=number,pages=len(doc),image=_image(page),text=page.get_text()[:60000],kind='PDF')
    from caj_reader import caj_pages, hn_pages
    if len(content)>120*1024*1024:
        raise Problem('这份 CAJ 超出本地预览大小限制。')
    result = dict(page=number,pages=0,image='',text='',kind='CAJ')
    def render(page):
        if page.number==number-1:
            result['image']=_image(page)
    if content.startswith(b'CAJ\x00'):
        pages=caj_pages(content,render)
    elif content.startswith(b'HN\x00'):
        pages=hn_pages(content)
    else:
        raise Problem('当前 CAJ 格式暂不支持预览。')
    with closing(pages):
        for i,text in enumerate(pages,1):
            result['pages']=i
            if i==number:
                result['text']=text[:60000]
    if not result['image'] and not result['text'].strip():
        raise Problem('这份 CAJ 无法提取该页的图像或文字。')
    return result


def read_page(state,data):
    from library_view import original
    from supplements import dispatch
    n=data.get('page',1)
    source=data.get('source','original')
    if type(n) is not int or n<1 or n>100000:
        raise Problem('请检查文件页码。')
    if source=='original':
        content,kind=original(state,data.get('rid'))
    elif source=='translation':
        from auto_translate import pdf_file
        content,kind=pdf_file(state,data.get('rid')).read_bytes(),'application/pdf'
    elif source in ('inbox-preview','supplement-open'):
        content,kind=dispatch(state,dict(data,op=source))
    else:
        raise Problem('不支持此预览来源。')
    try:
        with _render_lock:
            return _decode(content,kind=='application/pdf',n)
    except (RuntimeError,ValueError,IndexError,OverflowError) as exc:
        raise Problem('暂时无法解析此页，请检查原件格式。') from exc
