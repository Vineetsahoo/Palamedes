# Draws the objects that start as SVG: clock, television, door, parcels, dominoes, film and more.
import os,pathlib;os.chdir(pathlib.Path(__file__).resolve().parents[1])  # assets/
import re,math,random,cv2,numpy as np
from playwright.sync_api import sync_playwright
random.seed(3)
def P(p):return ' '.join(f'{x:.1f},{y:.1f}' for x,y in p)
O={}
G=lambda i,a,b,*s:f'<linearGradient id="{i}" x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}">'+''.join(f'<stop offset="{o}" stop-color="{c}"/>' for o,c in s)+'</linearGradient>'
NO='<filter id="n" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency=".012 .02" numOctaves="5" seed="4"/><feColorMatrix values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1.5 -.62"/><feComposite in2="SourceGraphic" operator="in"/><feMerge><feMergeNode in="SourceGraphic"/><feMergeNode/></feMerge></filter>'
# clock
t=''.join(f'<rect x="{-9 if i%5==0 else -3}" y="-455" width="{18 if i%5==0 else 6}" height="{78 if i%15==0 else 56 if i%5==0 else 26}" fill="#0E0C0C" transform="rotate({i*6})"/>' for i in range(60))
O['clock']=(1100,1100,f'''<defs><radialGradient id="f" cx=".35" cy=".28" r=".85"><stop offset="0" stop-color="#FFFBF2"/><stop offset=".6" stop-color="#D9D2C6"/><stop offset="1" stop-color="#5b554d"/></radialGradient>{G('r',(0,0),(1,1),(0,'#8d877e'),(.25,'#1b1919'),(.5,'#0b0a0a'),(.75,'#3a3735'),(1,'#050505'))}<filter id="s" x="-.3" y="-.3" width="1.6" height="1.6"><feGaussianBlur stdDeviation="12"/></filter></defs><g transform="translate(550,550)"><circle r="545" fill="url(#r)"/><circle r="505" fill="#080707"/><circle r="490" fill="url(#f)"/><path d="M-490 0A490 490 0 0 1 0-490A540 540 0 0 0-490 0" fill="#000" opacity=".25"/>{t}<g opacity=".4" filter="url(#s)" transform="translate(16,22)"><rect x="-15" y="-300" width="30" height="350" transform="rotate(305)"/><rect x="-10" y="-420" width="20" height="490" transform="rotate(84)"/></g><rect x="-15" y="-300" width="30" height="350" fill="#0E0C0C" transform="rotate(305)"/><rect x="-10" y="-420" width="20" height="490" fill="#0E0C0C" transform="rotate(84)"/><circle r="30" fill="#0E0C0C"/></g>''')
O['hand']=(1100,70,f'<defs>{G("h",(0,0),(0,1),(0,"#E2282A"),(.5,"#B80F16"),(1,"#5d050a"))}</defs><path d="M0 28H1090L1100 35L1090 42H0z" fill="url(#h)"/><rect x="0" y="10" width="170" height="50" fill="url(#h)"/>')
# television
O['tv']=(1500,1250,f'''<defs>{G('b',(0,0),(1,1),(0,'#C9C3B8'),(.4,'#8b867d'),(1,'#2c2927'))}{G('sd',(0,0),(1,0),(0,'#3d3a37'),(1,'#0c0b0b'))}{G('tp',(0,0),(0,1),(0,'#e8e2d6'),(1,'#9d978d'))}{G('in',(0,0),(1,1),(0,'#0b0a0a'),(1,'#4a4642'))}<radialGradient id="gl" cx=".28" cy=".2" r=".9"><stop offset="0" stop-color="#fff" stop-opacity=".42"/><stop offset=".35" stop-color="#fff" stop-opacity=".05"/><stop offset="1" stop-color="#000" stop-opacity=".62"/></radialGradient><clipPath id="c"><path d="M190 300Q560 270 1010 300Q1034 560 1010 850Q600 884 190 850Q166 580 190 300"/></clipPath>{NO}</defs>
<g filter="url(#n)"><path d="M1130 210L1360 320V950L1130 1090z" fill="url(#sd)"/><path d="M80 210L330 120H1200L1360 320L1130 210z" fill="url(#tp)"/><path d="M96 210H1114Q1134 210 1134 230V1070Q1134 1090 1114 1090H96Q76 1090 76 1070V230Q76 210 96 210z" fill="url(#b)"/><path d="M150 262Q560 232 1050 262Q1078 560 1050 888Q600 924 150 888Q122 580 150 262" fill="url(#in)"/>{''.join(f'<path d="M1180 {420+i*44}L1320 {470+i*36}" stroke="#000" stroke-width="14"/>' for i in range(10))}</g>
<g clip-path="url(#c)"><rect width="1500" height="1250" fill="#111"/>@EYE@<g fill="#000" opacity=".34">{''.join(f'<rect x="150" y="{270+i*9}" width="900" height="3.4"/>' for i in range(70))}</g><rect x="150" y="240" width="900" height="650" fill="url(#gl)"/></g>
<g>{''.join(f'<rect x="{690+i*62}" y="962" width="44" height="30" fill="#2b2826" stroke="#d8d2c6" stroke-width="2"/>' for i in range(5))}<circle cx="1052" cy="977" r="13" fill="#D01A20"/><rect x="130" y="955" width="300" height="46" fill="#1d1b1a"/>{''.join(f'<rect x="{140+i*14}" y="960" width="6" height="36" fill="#6d6861"/>' for i in range(20))}<path d="M250 1090H960L1010 1150H200z" fill="#171514"/><path d="M150 1150H1060V1180H150z" fill="#3a3734"/></g>''')
O['plug']=(1300,700,f'''<defs>{G('p',(0,0),(0,1),(0,'#6a645d'),(.4,'#1a1817'),(1,'#050505'))}</defs><path d="M0 60C260 40 330 330 120 360S-40 600 240 620S620 300 800 400S930 560 1010 520" fill="none" stroke="#0b0a0a" stroke-width="26"/><path d="M0 54C260 34 330 324 120 354S-40 594 240 614S620 294 800 394S930 554 1010 514" fill="none" stroke="#6b655e" stroke-width="5" opacity=".7"/><g transform="translate(1010,518) rotate(-16)"><path d="M0-34H70Q92-62 130-62H170V62H130Q92 62 70 34H0z" fill="url(#p)"/><rect x="170" y="-38" width="76" height="15" fill="#d9d3c7"/><rect x="170" y="23" width="76" height="15" fill="#d9d3c7"/></g>''')
# doorway and stairs
st=''
for i in range(9):
    y=1040-i*74;L=250-0+i*62;Rr=1500-i*30;L2=L+62;st+=f'<path d="M{L} {y}H{Rr}V{y+62}H{L}z" fill="url(#rs)"/><path d="M{L} {y}L{L2} {y-14}H{Rr-30}L{Rr} {y}z" fill="#EFE8DB"/><path d="M{L} {y}V{y+62}L{L-26} {y+76}V{y+8}z" fill="#121010"/>'
O['door']=(1500,1400,f'''<defs>{G('rs',(0,0),(1,0),(0,'#b9b2a6'),(.5,'#6d6760'),(1,'#25211f'))}{G('w',(0,0),(1,0),(0,'#D3181F'),(1,'#8E0B12'))}{G('jm',(0,0),(1,0),(0,'#5c0509'),(1,'#A50E15'))}<radialGradient id="lt" cx=".5" cy=".5" r=".75"><stop offset="0" stop-color="#FFFDF6"/><stop offset="1" stop-color="#F3E6CF"/></radialGradient>{NO}</defs><path d="M700 0H1500V1102H700z" fill="url(#w)"/><path d="M840 60H1290V448H840z" fill="url(#lt)"/><path d="M840 60L770 20V480L840 448z" fill="url(#jm)"/><path d="M840 60L770 20H1330L1290 60z" fill="#6d070c"/><path d="M840 448L250 1102H1500L1290 448z" fill="#FFF2D8" opacity=".10"/><g filter="url(#n)">{st}</g>''')
CB='<filter id="n" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency=".006 .22" numOctaves="3" seed="9"/><feColorMatrix values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 .75 -.24"/><feComposite in2="SourceGraphic" operator="in"/><feMerge><feMergeNode in="SourceGraphic"/><feMergeNode/></feMerge></filter>'
def box(w,h,d,seal):
    return f'''<defs>{G('a',(0,0),(1,1),(0,'#E9E1D3'),(1,'#8E877C'))}{G('b',(0,0),(1,0),(0,'#4a4540'),(1,'#141211'))}{CB}</defs><g filter="url(#n)"><path d="M0 {d}H{w}V{d+h}H0z" fill="url(#a)"/><path d="M{w} {d}L{w+d} 0V{h}L{w} {d+h}z" fill="url(#b)"/><path d="M0 {d}L{d} 0H{w+d}L{w} {d}z" fill="#FBF5E9"/></g><path d="M{w*.62} {d+h*.2}h{w*.3}v{h*.26}h-{w*.3}z" fill="#FBF6EA"/>{"".join(f'<path d="M{w*.645+k*w*.021:.1f} {d+h*.235:.1f}v{h*.13:.1f}" stroke="#0E0C0C" stroke-width="{[3,6,2,4,7,2,5,3,6,2,4,3][k]}"/>' for k in range(12))}<path d="M{w*.645} {d+h*.41}h{w*.2}" stroke="#0E0C0C" stroke-width="5"/><path d="M{w*.42} {d}H{w*.58}V{d+h*.36}H{w*.42}zM{w*.42} {d}L{w*.42+d} 0H{w*.58+d}L{w*.58} {d}z" fill="{seal}"/><path d="M{w*.09} {d+h*.9}v-{h*.17}m-{w*.035} {h*.055}l{w*.035}-{h*.055}l{w*.035} {h*.055}M{w*.2} {d+h*.9}v-{h*.17}m-{w*.035} {h*.055}l{w*.035}-{h*.055}l{w*.035} {h*.055}" stroke="#0E0C0C" stroke-width="7" fill="none"/>'''
O['box1']=(560,470,box(420,330,140,'#C9151C'));O['box2']=(500,600,box(360,460,140,'#0E0C0C'))
# dominoes: a run that has started to fall
def dom(ang,red,pip):
    f='#C9151C' if red else 'url(#dm)';k='#F5EEE2'if red or 1 else '';pp=[(-1,-1),(1,1),(0,0),(1,-1),(-1,1)][:pip]
    return f'<g transform="rotate({ang} 150 560)"><path d="M150 0L190-26V534L150 560z" fill="{"#5d060b" if red else "#080707"}" transform="translate(0,0)"/><path d="M0 0H150V560H0z" fill="{f}"/><path d="M0 0L40-26H190L150 0z" fill="{"#EE4A45" if red else "#8f8880"}"/><path d="M18 280H132" stroke="{k}" stroke-width="6"/>'+''.join(f'<circle cx="{75+a*36}" cy="{140+b*70}" r="17" fill="{k}"/><circle cx="{75+b*36}" cy="{420+a*70}" r="17" fill="{k}"/>' for a,b in pp)+'</g>'
O['dominoes']=(2300,900,f'<defs>{G("dm",(0,0),(1,1),(0,"#4c4743"),(.5,"#1b1918"),(1,"#060505"))}<filter id="b"><feGaussianBlur stdDeviation="16"/></filter></defs>'+''.join(f'<ellipse cx="{190+i*225}" cy="846" rx="190" ry="24" opacity=".42" filter="url(#b)"/>' for i in range(9))+''.join(f'<g transform="translate({60+i*225},280)">{dom([62,55,46,36,25,14,5,0,0][i],i==0,[1,3,5,2,4,5,3,1,4][i])}</g>' for i in range(8,-1,-1)))
# clapper and film
sq=lambda n,w:''.join(f'<path d="M{i*w} 0h{w*.5}l{-w*.3} 92h{-w*.5}z" fill="#F5EEE2"/>' for i in range(n))
O['clapper']=(1100,980,f'''<defs>{G('s',(0,0),(1,1),(0,'#3b3835'),(.5,'#171515'),(1,'#080707'))}<clipPath id="q"><rect width="960" height="92"/></clipPath>{NO}</defs><g transform="translate(60,250) rotate(-17 20 60)"><g clip-path="url(#q)"><rect width="960" height="92" fill="#0B0A0A"/>{sq(10,130)}</g></g><g transform="translate(60,300)"><g clip-path="url(#q)"><rect width="960" height="92" fill="#0B0A0A"/>{sq(10,130)}</g><g filter="url(#n)"><rect y="92" width="960" height="560" fill="url(#s)"/></g><g stroke="#F5EEE2" stroke-width="4" opacity=".75"><path d="M0 250H960M0 400H960M320 250V400M640 250V400"/></g><path d="M0 0L120 0L70 170L0 170z" fill="#8f8880"/><circle cx="46" cy="42" r="13" fill="#111"/><circle cx="40" cy="126" r="13" fill="#111"/></g>''')
import base64
FR=[]
for f in ('08-bad-release','07-data-fault','06-sales-rush','05-attack','04-clock','03-spike','02-money','01-blindfold'):
    im=cv2.imread(f'previews/{f}.jpg');im=cv2.resize(im,(480,300),interpolation=cv2.INTER_AREA);g=im.mean(2,keepdims=True)/255
    im=np.where(g<.5,np.array([60,8,6])+(np.array([225,60,40])-np.array([60,8,6]))*g*2,np.array([225,60,40])+(np.array([255,225,220])-np.array([225,60,40]))*(g-.5)*2)
    FR.append(base64.b64encode(cv2.imencode('.jpg',im.astype(np.uint8),[1,88])[1]).decode())
def film(W,H,f,hw,col,dk,n=46,pics=True):
    s=f'<defs>{G("fl",(0,0),(1,0),*[(i/8,[col,dk][i%2]) for i in range(9)])}</defs>';top=[];bot=[]
    N=lambda u:(u*W,f(u)*H)
    def fr(u):
        x,y=N(u);x2,y2=N(u+.002);a=math.atan2(y2-y,x2-x);return x,y,-math.sin(a),math.cos(a)
    for i in range(201):
        x,y,nx,ny=fr(i/200);top.append((x-nx*hw,y-ny*hw));bot.append((x+nx*hw,y+ny*hw))
    s+=f'<polygon points="{P(top+bot[::-1])}" fill="url(#fl)"/>'
    for i in range(n):
        for sg in(-1,1):
            q=[]
            for du,k in((0,.80),(.42/n,.80),(.42/n,.93),(0,.93)):x,y,nx,ny=fr((i+.3)/n+du);q.append((x+nx*hw*k*sg,y+ny*hw*k*sg))
            s+=f'<polygon points="{P(q)}" fill="#F4ECE0"/>'
    m=n//5
    for i in range(m):
        q=[]
        for j in range(9):x,y,nx,ny=fr((i+.08+.84*j/8)/m);q.append((x-nx*hw*.66,y-ny*hw*.66))
        for j in range(8,-1,-1):x,y,nx,ny=fr((i+.08+.84*j/8)/m);q.append((x+nx*hw*.66,y+ny*hw*.66))
        s+=f'<polygon points="{P(q)}" fill="#07060a" opacity=".82"/>'
        if pics:
            x,y,nx,ny=fr((i+.5)/m);an=math.degrees(math.atan2(-nx,ny));hh=hw*1.36;ww=hh*1.6;src=FR[i%len(FR)]
            s+=f'<clipPath id="k{i}"><polygon points="{P(q)}"/></clipPath><g clip-path="url(#k{i})"><image href="data:image/jpeg;base64,{src}" x="{-ww/2}" y="{-hh/2}" width="{ww}" height="{hh}" preserveAspectRatio="xMidYMid slice" transform="translate({x:.1f},{y:.1f}) rotate({an:.2f})"/></g>'
    return s
O['film']=(2600,900,film(2600,900,lambda u:.5+.28*math.sin(u*6.6+.4),130,'#2B33F0','#0A0B62'))
# glass case
O['caseback']=(900,1240,f'<defs>{G("k",(0,0),(1,1),(0,"#5660ff"),(1,"#0a0b3a"))}</defs><path d="M60 160L450 40L840 160V1040L450 930L60 1040z" fill="url(#k)" opacity=".32"/><path d="M450 40V930M60 1040L450 930L840 1040" stroke="#C9CEFF" stroke-width="3" fill="none" opacity=".6"/>')
O['casefront']=(900,1240,f'<defs>{G("k",(0,0),(1,1),(0,"#ffffff"),(.3,"#aab0ff"),(1,"#2a30c0"))}</defs><path d="M60 160L450 290V1200L60 1040z" fill="url(#k)" opacity=".20"/><path d="M450 290L840 160V1040L450 1200z" fill="url(#k)" opacity=".09"/><path d="M60 160L450 40L840 160L450 290z" fill="#fff" opacity=".12"/><path d="M110 240L230 280L150 980L110 964z" fill="#fff" opacity=".20"/><path d="M60 160L450 290L840 160M450 290V1200M60 160V1040L450 1200L840 1040V160L450 40z" stroke="#F1F2FF" stroke-width="5" fill="none"/>')
# dice, which Palamedes is said to have invented
def die(a,b,c):
    F=lambda m,n:f'<g transform="matrix({m})">'+f'<rect x="6" y="6" width="288" height="288" rx="46" fill="url(#d{m[-1] if 0 else ""})"/>'+'</g>'
    pip={1:[(0,0)],2:[(-1,-1),(1,1)],3:[(-1,-1),(0,0),(1,1)],5:[(-1,-1),(1,-1),(0,0),(-1,1),(1,1)],6:[(-1,-1),(-1,0),(-1,1),(1,-1),(1,0),(1,1)]}
    o=f'<defs>{G("t",(0,0),(1,1),(0,"#8d94ff"),(1,"#3a42f5"))}{G("l",(0,0),(1,1),(0,"#2a31e8"),(1,"#1217a0"))}{G("r",(0,0),(1,1),(0,"#11158c"),(1,"#05062e"))}</defs>'
    for m,g,n in((".866 .5 -.866 .5 300 20","t",a),(".866 .5 0 1 40 170","l",b),(".866 -.5 0 1 300 320","r",c)):
        m=m.replace(' ',',');o+=f'<g transform="matrix({m})"><rect width="300" height="300" rx="34" fill="url(#{g})"/>'+''.join(f'<circle cx="{150+x*82}" cy="{150+y*82}" r="29" fill="#F6F1E8"/>' for x,y in pip[n])+'</g>'
    return o
O['die']=(620,680,die(1,5,3))
eye=cv2.imread('objects/eye.webp');import base64;e=lambda i:base64.b64encode(cv2.imencode('.jpg',i,[1,90])[1]).decode()
sl='';y0=250;ys=[(0,.0),(.14,0),(.22,-70),(.31,40),(.40,0),(.55,120),(.62,-30),(.70,0),(1,0)]
for (a,dx),(b,_) in zip(ys,ys[1:]):
    h=660;sl+=f'<svg x="{140+dx}" y="{y0+a*h}" width="930" height="{(b-a)*h+1}" viewBox="0 {a*900:.1f} 1200 {(b-a)*900:.1f}" preserveAspectRatio="none"><image href="data:image/jpeg;base64,{e(eye)}" width="1200" height="900"/></svg>'
O['tv']=(O['tv'][0],O['tv'][1],O['tv'][2].replace('@EYE@',sl))
rng=np.random.default_rng(1)
with sync_playwright() as p:
    b=p.chromium.launch();g=b.new_page()
    for n,(w,h,s) in O.items():
        v=s;m=re.search(r'<image href="data:[^"]+" width="1200" height="900"/>',v)
        if m:v='<defs>'+m[0].replace('<image','<image id="eye"')+'</defs>'+v.replace(m[0],'<use href="#eye"/>')  # store the eye once
        open(f'objects/svg/{n}.svg','w').write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{v}</svg>')
        g.set_viewport_size({'width':w,'height':h});g.set_content(f'<body style="margin:0;background:transparent"><svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="display:block">{s}</svg>');g.wait_for_timeout(150);im=cv2.imdecode(np.frombuffer(g.screenshot(omit_background=True),np.uint8),-1).astype(np.float32)
        if n not in('casefront','caseback'):im[...,:3]=np.clip(im[...,:3]+rng.standard_normal((h,w,1))*15,0,255)
        yy,xx=np.where(im[...,3]>3);im=im[yy.min():yy.max()+1,xx.min():xx.max()+1];cv2.imwrite(f'objects/{n}.webp',im.astype(np.uint8),[cv2.IMWRITE_WEBP_QUALITY,86]);print(n,im.shape[1],im.shape[0])
