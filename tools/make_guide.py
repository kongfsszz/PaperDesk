from pathlib import Path
import html,re
from guide_data import PAGES
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT=Path(__file__).resolve().parent.parent
STEM=ROOT/'00_安装与使用说明'
for key,face in [('Z','msyh.ttc'),('B','msyhbd.ttc')]:
    pdfmetrics.registerFont(TTFont(key,'C:/Windows/Fonts/'+face,subfontIndex=0))
w,h=A4
ink='#112F3B';body='#264552';teal='#007465';muted='#526D78';line='#D4E3E4'
C=canvas.Canvas(str(STEM.with_suffix('.pdf')),pagesize=A4,pageCompression=1,invariant=1)
C.setTitle('PaperDesk ｜ Windows 安装与使用说明')
C.setAuthor('PaperDesk')
C.setSubject('个人论文归档与检索工作台')
M=39;W=w-M*2

def rect(x,y,width,height,col,r=0):
    C.setFillColor(HexColor(col))
    C.roundRect(x,h-y-height,width,height,r,stroke=0,fill=1)

def label(x,y,s,fs=10.5,col=body,bold=False,right=False):
    C.setFillColor(HexColor(col));C.setFont('B' if bold else 'Z',fs)
    (C.drawRightString if right else C.drawString)(x,h-y-fs,s)

def wrap(s,width,size,font='Z'):
    parts=re.findall(r"[a-zA-Z0-9._\\:/-]+|.",s)
    rows=[];row=''
    for part in parts:
        if row and pdfmetrics.stringWidth(row+part,font,size)>width-5 and part not in '，。？！；、）”》':
            if row[-1] in '“（《':
                part=row[-1:]+part;row=row[:-1]
            rows.append(row.rstrip());row=''
        row+=part if row else part.lstrip()
    if row:rows.append(row)
    return rows

def para(x,y,rows,size=10.6,lh=16.6):
    for row in rows:label(x,y,row,size);y+=lh

def block(d,y,num,paint):
    kind,title,text=d[:3]
    if kind=='h':
        if paint:
            rect(M,y+4,3.4,14,teal,1)
            label(M+11,y,title,14,ink,True)
        return 23
    if kind=='row':
        lines=wrap(text,W-107,10.6)
        if paint:
            label(M,y+4,title,10.8,teal,True)
            para(M+105,y+4,lines)
            rect(M,y+8+len(lines)*16.6,W,.6,line)
        return 9+len(lines)*16.6
    if kind=='step':
        lines=wrap(text,W-37,10.6)
        if paint:
            rect(M,y+1,23,22,'#E1F3ED',6)
            label(M+5.5,y+5,str(num).zfill(2),9.3,teal,True)
            label(M+34,y,title,11.5,ink,True)
            para(M+34,y+18,lines)
        return 20+len(lines)*16.6
    if kind=='flow':
        if paint:
            for i,name in enumerate(d[1:]):
                bw=(W-30)/3;xx=M+(bw+15)*i
                rect(xx,y,bw,38,ink if i==2 else '#E9F4F3',6)
                label(xx+13,y+11,f'0{i+1}   '+name,11,'#FFFFFF' if i==2 else teal,True)
                if i<2:label(xx+bw+4,y+8,'›',14,teal,True)
        return 38
    if kind=='links':
        if paint:
            label(M,y+2,title,9.7,muted,True)
            x=M+105
            for a,u in text:
                tw=pdfmetrics.stringWidth(a,'Z',9.8)
                label(x,y+2,a,9.8,teal)
                rect(x,y+15,tw,.55,teal)
                C.linkURL(u,(x,h-y-18,x+tw,h-y+2),relative=0)
                x+=tw+28
        return 18
    if kind in ['warn','note','quote']:
        lines=wrap(text,W-32,10.6)
        bg,fg={'warn':('#FFF4E2','#865111'),'note':('#E8F6F2',teal),'quote':('#E9F1FB','#285171')}[kind]
        height=37+len(lines)*16.6
        if paint:
            rect(M,y,W,height,bg,8)
            label(M+14,y+9,title,11,fg,True)
            para(M+14,y+27,lines)
        return height
    raise ValueError(kind)

def render(page,data):
    short,title,subtitle,blocks=data
    rect(0,0,w,51,ink)
    C.setLineWidth(1.4);C.setStrokeColor(HexColor('#87DFC6'))
    for sign in (-1,1):
        x=M+10;yy=h-20
        C.lines([(x,yy,x+sign*10,yy+3),(x+sign*10,yy+3,x+sign*10,yy-11),
                 (x+sign*10,yy-11,x,yy-14),(x,yy-14,x,yy)])
    label(M+31,15,'PaperDesk',14,'#FFFFFF',True)
    label(w-M,18,'Windows x64     /     安装与使用说明',10,'#C6E9E5',False,True)
    label(M,71,title,23,ink,True)
    label(w-M,82,short,11,teal,True,True)
    label(M,109,subtitle,10.4,muted)
    rect(M,135,W,.85,line)
    y=151
    room=779-y
    heights=[block(b,y,0,False) for b in blocks]
    gap=min(21,(room-sum(heights))/(len(blocks)-1))
    assert gap>=5,(page,heights,gap)
    counter=0
    for desc in blocks:
        if desc[0]=='h':counter=0
        if desc[0]=='step':counter+=1
        y+=block(desc,y,counter,True)+gap
    print('Page',page,'end',round(y-gap),'gap',round(gap,1))
    rect(M,h-44,W,.6,line)
    label(M,h-32,'个人论文工作台     /     '+short,9.2,muted)
    label(w-M,h-32,f'{page:02d}    /    {len(PAGES):02d}',9.2,teal,True,True)
    C.showPage()

def webblock(d):
    kind,t,b=d[:3];t=html.escape(t)
    if kind=='h':return '<h2>'+t+'</h2>'
    if kind=='links':return '<div class="links"><strong>'+t+'</strong>'+''.join('<a href="'+html.escape(u)+'">'+html.escape(n)+'</a>' for n,u in b)+'</div>'
    if kind=='flow':return '<div class="flow">'+''.join('<span>0'+str(i+1)+'　'+html.escape(name)+'</span>' for i,name in enumerate(d[1:]))+'</div>'
    return '<div class="'+kind+'"><strong>'+t+'</strong><p>'+html.escape(b)+'</p></div>'

def web():
    out=['''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>PaperDesk · 安装与使用说明</title><style>
*{box-sizing:border-box}body{margin:0;background:#eef4f3;color:#25444d;font:16px/1.8 "Segoe UI","Microsoft YaHei UI",sans-serif}header{position:sticky;top:0;background:#102f3b;color:#fff}header div{margin:auto;max-width:960px;display:flex;align-items:center;justify-content:space-between;padding:12px 20px;gap:5px;flex-wrap:wrap}header b{font-size:20px}header a{color:#b2eadb;text-decoration:none;margin-left:22px;font-size:14px}main{max-width:940px;margin:24px auto;padding:0 14px}section{scroll-margin-top:104px;margin:0 0 22px;padding:34px 42px;background:white;border-radius:16px;border:1px solid #d9e6e6}
h1,h2,p{margin:0}h1,h2,strong{color:#112f3b}h1{font-size:27px}h2{font-size:21px;margin:22px 0 12px;border-left:4px solid #007465;padding-left:14px;line-height:1.3}small{font-size:14px;color:#007465;font-weight:700}.sub{color:#516f78;font-size:15px;margin:3px 0 18px;padding-bottom:15px;border-bottom:1px solid #dae5e5}.row{display:grid;grid-template-columns:150px 1fr;padding:12px 0;border-bottom:1px solid #e3ebec}.row strong{color:#007465}.step{margin:16px 0}.step p,.note p,.warn p,.quote p{margin-top:3px}.note,.warn,.quote{border-radius:9px;padding:15px 18px;margin:18px 0;background:#e8f6f2}.warn{background:#fff4e2}.warn strong{color:#865111}.quote{background:#e9f1fb}.links,.flow{display:flex;gap:18px;flex-wrap:wrap;align-items:center;font-size:14px;margin-top:20px}a{color:#006659;text-underline-offset:4px}.flow span{border-radius:6px;background:#e9f4f3;flex:1;padding:10px;color:#076c60;text-align:center;font-weight:600}.flow span:last-child{background:#112f3b;color:white}p,strong{overflow-wrap:anywhere}
@media(max-width:650px){section{padding:19px 16px}header div{padding:8px 14px}header nav{width:100%;display:flex;justify-content:space-between}header a{margin:0}.row{grid-template-columns:1fr}.links,.flow{gap:8px}.flow span{min-width:120px}h1{font-size:24px}body{font-size:15px}}
@media print{header{display:none}body{background:white;font-size:10pt}section{padding:0;break-before:page;border:none}section:first-child{break-before:avoid}.step,.row,.note,.quote,.warn{break-inside:avoid}}
</style></head><body><header><div><b>PaperDesk</b><nav>''']
    for i,d in enumerate(PAGES,1):out.append(f'<a href="#p{i}">0{i} {d[0]}</a>')
    out.append('</nav></div></header><main>')
    for i,(short,title,subtitle,blocks) in enumerate(PAGES,1):
        out.append(f'<section id="p{i}"><small>0{i}　/　{short}</small><h1>{title}</h1><p class="sub">{subtitle}</p>')
        out.extend(webblock(b) for b in blocks)
        out.append('</section>')
    out.append('</main></body></html>')
    STEM.with_suffix('.html').write_text('\n'.join(out),encoding='utf-8',newline='\n')

for i,d in enumerate(PAGES,1):render(i,d)
C.save()
web()
