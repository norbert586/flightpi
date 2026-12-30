import math, pickle, base64, sys
from shapely import affinity
from shapely.geometry import box as sbox, Point
from geo import nm
M=pickle.load(open('fine.pkl','rb'))
W,H=320,240; FS='node_modules/@fontsource'
FN={'Sr':('saira-condensed',(300,400,500,600)),'Ss':('saira-semi-condensed',(400,500,600)),'Pl':('ibm-plex-sans-condensed',(300,400,500,600)),'Bc':('barlow-condensed',(300,400,500,600))}
def css():
    o=''
    for f,(p,ws) in FN.items():
        for w in ws: o+=f"@font-face{{font-family:'{f}';font-weight:{w};src:url(data:font/woff2;base64,{base64.b64encode(open(f'{FS}/{p}/files/{p}-latin-{w}-normal.woff2','rb').read()).decode()})}}"
    return o
n=lambda v:f'{v:.2f}'.rstrip('0').rstrip('.')
def T(x,y,s,z,c,f='Sr',w=500,a='start',ls=0): return f'<text x="{n(x)}" y="{n(y)}" font-family="{f}" font-size="{z}" font-weight="{w}" fill="{c}" text-anchor="{a}" letter-spacing="{ls}">{s}</text>'
def R(x,y,w,h,c): return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{c}"/>'
def LN(x1,y1,x2,y2,c,w=1): return f'<path d="M{n(x1)} {n(y1)}L{n(x2)} {n(y2)}" stroke="{c}" stroke-width="{w}" fill="none"/>'
def hl(x1,x2,y,c): return R(x1,y,x2-x1,1,c)
def vl(x,y1,y2,c): return R(x,y1,1,y2-y1,c)
def pol(cx,cy,d,r): a=math.radians(d); return cx+math.sin(a)*r,cy-math.cos(a)*r
def CI(cx,cy,r,c,w=1,dash=''): return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{c}" stroke-width="{w}"'+(f' stroke-dasharray="{dash}"' if dash else '')+'/>'
SKY=[(318,8.4,258),(20,15,165),(196,24,95),(246,28,95),(97,25,200),(76,28,278)]
def d_of(g,k,cx,cy,clip,tol=.18):
    g=affinity.translate(affinity.scale(g,k,k,origin=(0,0)),cx,cy).intersection(clip).simplify(tol); o=''
    for q in getattr(g,'geoms',[g]):
        if q.is_empty: continue
        for r in ([q.exterior,*q.interiors] if q.geom_type=='Polygon' else [q] if q.geom_type=='LineString' else []):
            o+='M'+'L'.join(f'{n(round(x,1))} {n(round(y,1))}' for x,y in r.coords)+('Z' if q.geom_type=='Polygon' else '')
    return o
def chart(k,cx,cy,clip,c):
    s=f'<path d="{d_of(M["water"],k,cx,cy,clip)}" fill="{c["water"]}" stroke="{c["shore"]}" stroke-width=".8" stroke-linejoin="round"/>'
    L=lambda gs,col,w,dash='': (lambda d: f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linejoin="round"'+(f' stroke-dasharray="{dash}"' if dash else '')+'/>' if d else '')(''.join(d_of(g,k,cx,cy,clip) for g in gs))
    s+=L(M['riv'],c['river'],.8)+L(M['minor'],c['minor'],.6)+L(M['major'],c['major'],.9)
    if c.get('border'): s+=L(M['border'],c['border'],.7,'4 2 1 2')
    return s
def rose(cx,cy,r,c,num,step=5,ln=(3,5,8),face='Ss',size=9,inside=True,letters=False,halo=''):
    s=''
    for d in range(0,360,step):
        if letters and min(d%90,90-d%90)<6: continue
        l=ln[2] if d%30==0 else ln[1] if d%10==0 else ln[0]
        a,b=pol(cx,cy,d,r); e,f=pol(cx,cy,d,r-l if inside else r+l); s+=f'M{n(a)} {n(b)}L{n(e)} {n(f)}'
    s=f'<path d="{s}" stroke="{c}" stroke-width=".8" fill="none"/>'
    for d in range(0,360,30):
        if letters and d%90: continue
        x,y=pol(cx,cy,d,r-5.5 if letters else r-ln[2]-6.5 if inside else r+ln[2]+6); t={0:'N',90:'E',180:'S',270:'W'}.get(d,str(d//10)); q=(t,size,num[1] if d%90==0 else num[0]); s+=TH(x,y+size*.35,*q,halo,face,600 if d%90==0 else 500) if halo else T(x,y+size*.35,*q,face,600 if d%90==0 else 500,'middle')
    return s
def ac(x,y,t,c,s=1.0,vec=0,w=1):
    hx,hy=pol(0,0,t,1); o=''
    if vec: o+=LN(x+hx*5*s,y+hy*5*s,x+hx*(5*s+vec),y+hy*(5*s+vec),c,.7)
    return o+f'<path transform="translate({n(x)} {n(y)}) rotate({t}) scale({s})" d="M0 -5.2L3.5 4.2L0 2L-3.5 4.2Z" fill="{c}"/>'
def lock(x,y,r,c,a=3.5):
    o=''
    for sx in(-1,1):
        for sy in(-1,1): o+=f'M{n(x+sx*r)} {n(y+sy*(r-a))}V{n(y+sy*r)}H{n(x+sx*(r-a))}'
    return f'<path d="{o}" fill="none" stroke="{c}" stroke-width="1"/>'
def TH(x,y,s_,z,c,bg,f='Ss',w=500,a='middle'): return T(x,y,s_,z,c,f,w,a).replace('<text ',f'<text stroke="{bg}" stroke-width="3" stroke-linejoin="round" paint-order="stroke" ')
def svg(b,bg,name): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240" role="img" aria-label="{name}">{R(0,0,320,240,bg)}{b}</svg>'
def planes(cx,cy,k,r,c,vec=9,live=True):
    s=''
    for i,(b,d,t) in enumerate(SKY if live else []):
        if i and d*k>r-4: continue
        x,y=pol(cx,cy,b,d*k); s+=ac(x,y,t,c['near'] if i==0 else c['ac'],1.15 if i==0 else .85,14 if i==0 else vec)
        if i==0: s+=lock(round(x)+.5,round(y)+.5,9,c['near'])
    return s

# ---------- A: panel ----------
PA=dict(bg='#38465A',hi='#66788F',lo='#18202A',eng='#DCE1E6',engd='#93A2B4',glass='#05080C',val='#ECEDE8',num='#A9E6C1',near='#7BE0A6',ac='#E6E8E6',cy='#8CCBE2',amber='#F0A53C',
 water='#0D2433',shore='#33708F',river='#2C617C',minor='#19222C',major='#54472B',rwy='#9AA5AE',border='')
def well(x,y,w,h,c):  # a window let into the panel: dark edge above, light edge below
    return R(x-1,y-1,w+2,h+2,c['lo'])+hl(x-1,x+w+1,y+h,c['hi'])+vl(x+w,y-1,y+h+1,c['hi'])+R(x,y,w,h,c['glass'])
def legend(x1,x2,y,t,c):  # engraved title: the line runs into the word from both sides
    m=(x1+x2)/2; hw=len(t)*2.75+5
    return hl(x1,round(m-hw),y,c['engd'])+hl(round(m+hw),x2,y,c['engd'])+vl(x1,y,y+4,c['engd'])+vl(x2-1,y,y+4,c['engd'])+T(m+.4,y+3.6,t,10,c['eng'],'Ss',600,'middle',.8)
def panel(c=PA,face='Sr',state='live'):
    live=state=='live'; c=dict(c); fault=state=='fault'
    cx,cy,r=99.5,142.5,87; q=72; k=q/(40/1.15078)
    s=well(8,8,304,38,c)+T(17,38.5,{'live':'KLM611','clear':'CLEAR','fault':'NO DATA'}[state],34,c['amber'] if fault else c['val'],face,500,'start',.4)+vl(146,14,40,'#222C37')
    if not live: s+=T(156,24.5,'LAST SEEN' if not fault else 'WIFI OK',11,c['engd'],'Ss',500,'start',.2)+T(156,40,'KLM611' if not fault else 'RETRY IN',15 if not fault else 11,c['cy'] if not fault else c['engd'],face if not fault else 'Ss',500,'start',.3)+T(303,40,'21:58' if not fault else '24 S',15,c['cy'],face,500,'end',.3)
    else: s+=T(156,25.5,'AMS',16,c['cy'],face,500,'start',.4)+T(303,25.5,'ORD',16,c['cy'],face,500,'end',.4)
    a,b=189,267; m=a+round((b-a)*.93)
    if live: s+=hl(a,m,20,c['cy'])+hl(m,b,20,'#3A4856')+vl(a,18,23,c['cy'])+vl(b-1,18,23,'#6B7A89')+R(m,17,2,7,c['near'])
    if live: s+=T(156,40,'BOEING 787-9',11,c['engd'],'Ss',500,'start',.2)+T(303,40,'244 MI TO GO',11,c['engd'],'Ss',500,'end',.2)
    s+=well(8,54,183,178,c)+chart(k,cx,cy,Point(cx,cy).buffer(q,64),c)+CI(cx,cy,q,'#5D6E7F',.8)+CI(cx,cy,q/2,'#3B4957',.8,'1.5 3')
    s+=rose(cx,cy,r,'#A3AFBA',('#A3AFBA','#F0F1EE'),5,(4,6,10),'Ss',11,letters=True)
    s+=LN(cx-4,cy,cx+4,cy,c['val'],.9)+LN(cx,cy-4,cx,cy+4,c['val'],.9)+planes(cx,cy,k,q,c,7,live)
    s+=T(184,227,'40 MI',9.5,c['engd'],'Ss',500,'end',.2)
    for i,(t,v,u) in enumerate((('ALTITUDE','38,000','FT'),('DISTANCE','9.6','MI'),('SPEED','488','KT'))):
        y=58+i*62; s+=legend(201,312,y,t,c)+well(201,y+12,111,38,c)
        if live: s+=T(287,y+41,v,28,c['num'],face,500,'end',.2)+T(305,y+41,u,11,c['engd'],'Ss',500,'end')
    return svg(s,c['bg'],'Panel')

# ---------- B: glass ----------
GL=dict(bg='#070C13',val='#F1F0EA',num='#A9E6C1',near='#7BE0A6',ac='#F1F0EA',dim='#7E8C99',line='#26323E',cy='#86C5DE',amber='#F0A53C',
 water='#0D2636',shore='#3B7E9D',river='#3B7E9D',minor='#1E2A36',major='#6E5A33',rwy='#A9B5BF',border='#4A5866')
def glass(c=GL,face='Sr'):
    cx,cy,r=111.5,120.5,106; k=r/(40/1.15078); clip=sbox(0,0,222,240)
    s=chart(k,cx,cy,clip,c)
    s+=f'<path fill-rule="evenodd" fill="{c["bg"]}" fill-opacity=".62" d="M0 0H222V240H0ZM{cx-r} {cy}a{r} {r} 0 1 0 {2*r} 0a{r} {r} 0 1 0 {-2*r} 0Z"/>'
    s+=CI(cx,cy,r,'#7C8B98',.8)+CI(cx,cy,r/2,'#47555F',.8,'1.5 3')+rose(cx,cy,r,'#B4BEC6',('#A9B5BF','#F1F0EA'),5,(3,5,8),'Ss',10,halo=c['bg'])
    s+=TH(cx,cy+r/2+3.5,'20',9,'#8A97A3',c['bg'])
    s+=LN(cx-4.5,cy,cx+4.5,cy,c['val'],.9)+LN(cx,cy-4.5,cx,cy+4.5,c['val'],.9)+planes(cx,cy,k,r-10,c)
    s+=R(222,0,98,240,c['bg'])+vl(222,0,240,c['line']); x=232; e=311
    s+=T(x,34,'KLM611',29,c['val'],face,500,'start',.1)+T(x,52,'AMS',15,c['cy'],face,500)+T(e,52,'ORD',15,c['cy'],face,500,'end')+hl(x+27,e-28,46,c['dim'])+T(x,68,'787-9',12,c['dim'],'Ss',500)
    for i,(t,v,u) in enumerate((('ALTITUDE','38,000','ft'),('DISTANCE','9.6','mi'),('SPEED','488','kt'))):
        y=78+i*54; s+=hl(x,e,y,c['line'])+T(x,y+14,t,10,c['dim'],'Ss',500,'start',.4)+T(e-13,y+41,v,26,c['num'],face,500,'end')+T(e,y+41,u,11,c['dim'],'Ss',500,'end')
    return svg(s,c['bg'],'Glass')
if __name__=='__main__':
    from playwright.sync_api import sync_playwright
    A=[panel(),glass(),panel(state='clear'),panel(state='fault')]
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--no-sandbox'])
        for w,o,g in((960,'v2.png',12),(320,'v2lcd.png',6),(154,'v2true.png',6)):
            q=b.new_page(viewport={'width':w*2+g*3,'height':w*3//2+g*3}); q.set_content('<style>'+css()+f'body{{margin:0;background:#777;display:grid;grid-template-columns:repeat(2,{w}px);gap:{g}px;padding:{g}px}}svg{{width:{w}px;display:block}}</style>'+''.join(A)); q.wait_for_timeout(400); q.screenshot(path=o)
    print([len(a) for a in A])
