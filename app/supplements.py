"""Local inbox inspection and intentional attachment of supplementary PDFs."""
from contextlib import closing
import json
import os
from pathlib import Path

import explorer_window
import fitz
from archive import Archive, catalog_write, regular, snapshot
from duplicate_review import normalized, records, valid_path
from knowledge import safe_part
from paper_review import check, get_db, stamp
from providers import Problem
from source_probe import fingerprint, is_supplement, norm, SENSITIVE

JSON='application/json'


def inbox_file(state, name):
    from library_view import snapshot as read_snapshot
    check(isinstance(name,str) and name and Path(name).name==name and ':' not in name and
          not name.startswith(('.','~')) and Path(name).suffix.lower() in ('.pdf','.caj'), '收件箱文件名无效。')
    health=read_snapshot(state/'状态.js','libraryHealth',{})
    check(any(e.get('name')==name for e in health.get('errors',[])+health.get('mutedInbox',[])), '提示已更新，请刷新收件箱。')
    path=state.parent/'00_收件箱'/name
    check(path.is_file() and path.resolve()==path and regular(path),'文件已移走或不可用，请刷新收件箱。')
    return path


def match_main(state, source):
    check(source.suffix.lower()=='.pdf', '仅可关联 PDF 补充材料。')
    check(not any(source.with_name(source.name+ext).exists() for ext in ('.part','.crdownload','.download','.tmp')),
          '下载尚未完成，请稍后再试。')
    before=snapshot(source)
    try:
        with fitz.open(str(source),filetype='pdf') as pdf:
            check(pdf.page_count and not pdf.needs_pass,'文件受保护或无法读取。')
            first=norm(pdf[0].get_text())[:12000]
            count=pdf.page_count
    except (ValueError,RuntimeError) as exc:
        raise Problem('无法核实补充材料首页，文件已留在收件箱。') from exc
    check(is_supplement(source.name,first) and not SENSITIVE.search(source.name+' '+first[:360]),
          '没有识别到明确的补充材料标识，文件留在收件箱。')
    text=normalized(first)
    with closing(get_db(state)) as db:
        docs=records(db)
    candidates=[]
    for d in docs.values():
        if d['pending'] or d['m'].get('status')!='已归档':continue
        title=normalized(d['m'].get('title',''))
        if len(title)>=10 and title in text:candidates.append(d)
    check(len(candidates)==1, '未找到唯一匹配的已归档主论文。请先完成主论文的核对，并确认补充材料首页包含完整原题。文件仍在收件箱。')
    d=candidates[0]
    main=valid_path(state.parent,d)
    check(fingerprint(main)==d['digest'],'主论文文件已变动，请先核对原件。')
    digest=fingerprint(source)
    check(snapshot(source)==before and digest!=d['digest'], '文件已变化或与主论文完全相同，请重新核对。')
    check(not any(s['digest']==digest for s in d['m'].get('supplements',[])), '相同的补充材料已关联，本次下载保留在收件箱。')
    folder=main.parent/'补充材料'
    stem=safe_part(source.stem,130) or '补充材料'
    while stem and len(str(folder/(stem+'.pdf')).encode('utf-16-le'))>460:stem=stem[:-1]
    check(bool(stem.strip(' .')), '路径过长，请缩短论文库路径。')
    dest=folder/(stem.rstrip(' .')+'.pdf')
    if os.path.lexists(dest):
        dest=folder/(stem.rstrip(' .')+'_'+digest[:10]+'.pdf')
    check(not os.path.lexists(dest),'补充材料目录已有同名文件，未覆盖。')
    preview=dict(id=d['id'],rev=d['rev'],title=d['m']['title'],zh=d['m']['zh'],pages=count,
                 name=source.name,digest=digest,path=dest.relative_to(state.parent).as_posix())
    return d,preview


def attach(state,data):
    with catalog_write(state.parent):
        source=inbox_file(state,data.get('name'))
        doc,plan=match_main(state,source)
        check(data.get('confirm') is True and all(data.get(k)==plan[k] for k in ('id','rev','digest','path')),
              '主论文、附件或目标位置有变，请重新确认。')
        app=Archive(state.parent)
        with closing(app.db):
            dest=app.root/plan['path']
            app.checkdir(dest.parent)
            info=doc['m'].copy()
            item={k:plan[k] for k in ('name','path','pages','digest')}
            item['added']=stamp()
            info['supplements']=[*info.get('supplements',[]),item]
            moved=False
            try:
                app.db.execute('BEGIN IMMEDIATE')
                current=records(app.db).get(doc['id'])
                check(current and current['rev']==doc['rev'],'主论文已变更，请刷新。')
                check(os.name=='nt' and not os.path.lexists(dest) and regular(source)
                      and fingerprint(source)==plan['digest'],'文件已变动，未归档。')
                os.rename(source,dest)
                moved=True
                check(fingerprint(dest)==plan['digest'],'补充材料核验失败。')
                app.db.execute('UPDATE records SET info=? WHERE id=?',(json.dumps(info,ensure_ascii=False),doc['id']))
                app.db.commit()
            except Exception:
                app.db.rollback()
                if moved:
                    check(not os.path.lexists(source) and fingerprint(dest)==plan['digest'],
                          '退回遇到同名文件或内容变动，已保留补充材料，请核对目录。')
                    os.rename(dest,source)
                raise
            try:app.export()
            except Exception:
                return dict(**plan,warning='材料已保存。请重新启动 PaperDesk 刷新显示。')
        return plan


def dispatch(state,data):
    op=data['op']
    if op in ('supplement-open','supplement-show','supplement-path'):
        check(type(data.get('rid')) is int and data['rid']>0,'请先选择补充材料所属的论文。')
        with closing(get_db(state)) as db:
            doc=records(db).get(data.get('rid'))
        check(doc and not doc['pending'] and doc['m'].get('status')=='已归档','主论文已变动，请刷新。')
        main=valid_path(state.parent,doc)
        item=next((s for s in doc['m'].get('supplements',[]) if s['digest']==data.get('digest')),None)
        check(item,'未找到这份补充材料。')
        path=valid_path(state.parent,dict(path=item['path'],m=doc['m']))
        check(path.parent==main.parent/'补充材料' and path.suffix.lower()=='.pdf' and fingerprint(path)==item['digest'],
              '补充材料内容或位置已变动。')
        if op=='supplement-path':
            return dict(path=str(path)),JSON
        if op=='supplement-show':
            explorer_window.show(path,select=True)
            return dict(opened=True),JSON
        return path.read_bytes(),'application/pdf'
    if op=='supplement-attach':
        return attach(state,data),JSON
    path=inbox_file(state,data.get('name'))
    if op=='inbox-path':
        return dict(path=str(path)),JSON
    if op=='inbox-show':
        explorer_window.show(path,select=True)
        return dict(opened=True),JSON
    if op=='inbox-preview':
        check(path.suffix.lower()=='.pdf','请在文件夹中查看此格式。')
        return path.read_bytes(),'application/pdf'
    return match_main(state,path)[1],JSON
