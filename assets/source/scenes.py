# The scenes themselves: words, positions and layers. Read by boards.py.
SH='filter: drop-shadow(26px 34px 26px rgba(0,0,0,.42)); '
def far(b):return f'filter: blur({b}px) brightness(.92); '
def light(x=22,y=8,a=.22,v=.34):
    return f'<div aria-hidden="true" style="position: absolute; inset: 0; background: radial-gradient(90% 90% at {x}% {y}%, rgba(255,255,255,{a}), rgba(255,255,255,0) 60%), radial-gradient(120% 120% at 45% 40%, rgba(0,0,0,0) 52%, rgba(0,0,0,{v}))"></div>'
def draft(c,d,o=.34,w=1440,h=900):
    return f'<svg aria-hidden="true" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="position: absolute; inset: 0; opacity: {o}"><path d="{d}" stroke="{c}" stroke-width="1.5" fill="none"/></svg>'
def ring(cx,cy,r):return f'M{cx-r} {cy}a{r} {r} 0 1 0 {2*r} 0a{r} {r} 0 1 0 {-2*r} 0'
def crop(x,y,w,h,s=26):return f'M{x} {y+s}V{y}h{s}M{x+w-s} {y}h{s}v{s}M{x+w} {y+h-s}v{s}h{-s}M{x+s} {y+h}h{-s}v{-s}'
def goth(t,x,y,s,c,ex=''):
    return f'<p aria-hidden="true" style="position: absolute; left: {x}px; top: {y}px; margin: 0; font-family: {GO}; font-weight: 800; font-size: {s}px; line-height: .78; letter-spacing: -0.03em; white-space: nowrap; color: {c}; {ex}">{t}</p>'
def wall(c,o):
    return goth('look twice look twice<br>twice look twice look<br>look twice look twice<br>twice look twice look<br>look twice look twice',-160,-90,300,c,f'opacity: {o}; transform: rotate(-9deg); ').replace('<p ','<p data-ground ')
def coin(c,x,y,w,r,s,ex=SH):
    return f'<img src="../../objects/{c}.webp" alt="" style="position: absolute; left: {x}px; top: {y}px; width: {w}px; height: auto; transform: rotate({r}deg) scaleX({s}); {ex}">'
# 1
hx,hw=440,640
board('S01','1. The blindfold',BONE,[light(20,5,.5,.22),draft(INK,ring(760,430,372)+ring(760,430,420)+'M0 430H1440M760 0V900'+crop(1070,690,330,120)),big('PALAMEDES',34,92,319,INK,1.5),
 im('ribbon',hx+hw*.70,96+hw*.36,760,-9),im('head',hx,150,hw,0,SH,'A head wrapped in cloth strips, blindfolded in red'),im('blind',hx+hw*.244-4,150+hw*1.224*.2395,hw*.522,0,''),
 im('ribbon',-240,800,900,-7,far(9)),
 ser('Your fraud alerts are blindfolded.',48,640,46,INK,360),ser('They count the spike. They cannot see the cause.',1096,716,26,INK,280)],g=.5)
# 2
board('S02','2. Money never stops',RED,[light(78,10,.24,.46),draft(BONE,ring(1050,450,300)+ring(1050,450,520)+ring(1050,450,740)),coin('coinB',1330,-40,120,20,.6,far(5)),coin('coinA',930,40,110,-30,.7,far(3)),
 big('MONEY<br>NEVER<br>STOPS',40,112,222,INK,1.04,'line-height: 1.02; '),
 coin('coinB',620,560,300,-22,.72),coin('coinA',700,170,360,-14,.94),coin('coinB',1120,130,230,34,.55),coin('coinA',1080,380,250,26,.8),coin('coinB',1330,330,170,-20,.85),coin('coinA',900,700,150,60,.5),
 coin('coinA',1010,640,560,18,.92,far(10)),
 ser('Every payment is read as it passes.',48,828,32,BONE,560),logo(BONE)],g=.6)
# 3
board('S03','3. The spike',BONE,[light(70,8,.45,.24),draft(INK,''.join(f'M0 {y}H1440' for y in(150,300,450,600))+''.join(f'M{x} 0V900' for x in(180,420,660,900,1140,1380)),.18),disc(790,70,560,RED),draft(INK,ring(1070,350,330)),big('5X',40,150,560,INK,1.12),im('mountain',-150,190,1660,0,'filter: contrast(1.08); ','A mountain range with one peak five times higher than the rest'),im('flag',1010,78,250,-6,'filter: drop-shadow(8px 12px 8px rgba(0,0,0,.35)); '),rect(1009,96,5,150,INK,'transform: rotate(2deg)'),
 ser('At 10:18, alerts jump to five times normal.',48,46,36,INK,400)],g=.5)
# 4
board('S04','4. Stop the clock',INK,[light(80,30,.10,.5),draft(BONE,ring(1097,455,610)+ring(1097,455,680)+ring(1097,455,760),.28),im('clock',560,-90,1080,-4,'filter: drop-shadow(-30px 40px 60px rgba(0,0,0,.8)); ','A station clock stopped at 10:14'),big('STOP<br>THE<br>CLOCK',40,118,204,BONE,1.04,'line-height: 1.04; '),rect(-20,449,1117,12,RED,'transform: rotate(-7deg); transform-origin: 100% 50%; box-shadow: 10px 22px 16px rgba(0,0,0,.35)'),disc(1082,440,30,RED),
 ser('What moved first?',48,804,44,BONE,400),logo(BONE)],g=.75)
# 5
pw=[(262,640,150),(1026,640,150),(130,600,190),(1118,600,190),(338,640,225),(876,640,225)]
board('S05','5. Attack',BONE,[light(50,0,.45,.26),disc(400,70,640,RED),draft(INK,ring(720,390,360)+ring(720,390,430)+'M720 0V900M0 390H1440'),big('ATTACK',36,190,440,INK,1.16,'letter-spacing: 0.032em; '),im('king',567,40,306,0,SH,'A chess king surrounded by pawns'),*[im('pawn',x,y,w,0,'filter: drop-shadow(14px 18px 14px rgba(0,0,0,.4)) brightness(.8); ') for x,y,w in pw],
 im('pawn',-150,560,420,0,far(8)+''),im('pawn',1190,560,420,0,far(8)),
 ser('Hundreds of accounts, one target.',48,44,34,INK,320),ser('Call the fraud team.',1150,44,34,INK,240)],g=.5)
# 6
board('S06','6. Sales rush',INK,[im('door',430,-90,1130,0,'','Stairs up to a bright doorway with parcels pouring out'),'<div aria-hidden="true" style="position: absolute; left: 540px; top: 0; width: 900px; height: 900px; background: radial-gradient(60% 60% at 62% 14%, rgba(255,244,220,.38), rgba(255,244,220,0))"></div>',
 im('box1',980,40,150,16,SH),im('box2',800,130,170,-24,SH),im('box1',1080,250,230,-12,SH),im('box2',690,330,250,14,SH),im('box1',930,440,340,8,SH),im('box1',560,610,400,-9,SH),im('box2',1130,640,520,12,far(9)),
 light(60,0,.0,.42),big('SALES<br>RUSH',40,170,290,BONE,1.0,'line-height: 1.02; '),ser('More of everything, in the usual shape. Block nobody.',48,786,30,BONE,400),logo(BONE)],g=.75)
# 7
def cut(t,x,y,s,c,k,bands):
    return ''.join(big(t,x+dx,y,s,c,k,f'clip-path: inset({a}% -20% {100-b}% -20%); ','h1' if i==0 else 'div') for i,(a,b,dx) in enumerate(bands))
board('S07','7. Data fault',RED,[light(70,20,.22,.5),''.join(rect(x,y,w,h,INK if i%3 else BONE,'opacity: .9') for i,(x,y,w,h) in enumerate([(300,62,120,8),(560,92,60,14),(1340,60,100,12),(1290,86,60,8),(600,820,90,10),(700,838,40,16)])),
 cut('DATA<br>FAULT',44,130,276,INK,1.16,[(0,30,0),(30,50,16),(50,80,0),(80,100,-14)]).replace('<div ','<div aria-hidden="true" '),im('plug',-120,590,700,4,'filter: drop-shadow(14px 22px 12px rgba(0,0,0,.4)); '),im('tv',650,80,800,7,SH,'An old television showing a broken picture of an eye'),
 ser('The data broke before the model could see it.',930,804,32,BONE,470),logo(BONE)],g=.6)
# 8
L=[('B',84,96,-14,RED),('A',222,80,-8,INK),('D',346,70,-3,INK)];L2=[('R',528,68,0,INK),('E',661,68,0,INK),('L',770,68,0,INK),('E',874,68,0,INK),('A',978,68,0,INK),('S',1108,68,0,INK),('E',1240,68,0,INK)]
board('S08','8. Bad release',BONE,[light(75,5,.45,.26),draft(INK,'M0 836H1440'+''.join(f'M{120+i*147} 836A{330-i*22} {330-i*22} 0 0 1 {430+i*120} {620-i*22}' for i in range(5))),f'<h1 aria-label="Bad release" style="margin: 0">'+''.join(big(a,x,y,280,c,1.2,f'transform: rotate({r}deg) scaleY(1.2); transform-origin: 0 100%; ','span') for a,x,y,r,c in L+L2)+'</h1>',im('dominoes',-30,440,1500,0,'','A row of dominoes falling, the first one red'),
 ser('One change went live. Everything after it fell.',48,424,34,INK,350)],g=.5)
# 9
board('S09','9. Play it again',BLUE,[wall('#0B0E9A',.30),light(80,10,.22,.5),big('PLAY IT',40,40,380,BONE,1.1),im('film',-420,250,2300,-4,SH),im('clapper',800,300,570,-7,SH+'','A film clapperboard on a blue strip of film'),
 goth('again',36,520,330,BONE,'line-height: 1; filter: drop-shadow(10px 16px 10px rgba(0,0,0,.45)); ').replace(' aria-hidden="true"',''),ser('Same hour, same payments, with the fix in place.',1070,48,34,BONE,330)],g=.7)
# 10
cx,cw=900,440
bar=''.join(rect(1290+x,716,w,96,BONE) for x,w in[(0,4),(8,9),(21,3),(28,6),(40,12),(56,3),(63,8),(76,4),(84,3),(91,10)])
board('S10','10. Attacker still caught',INK,[rect(0,0,1440,900,'radial-gradient(circle at 78% 46%, #2D35F5 0, #10137E 36%, #0E0C0C 70%)'),wall('#2A31F0',.20),'<div aria-hidden="true" style="position: absolute; left: 780px; top: 0; width: 680px; height: 900px; background: linear-gradient(180deg, rgba(200,206,255,.34), rgba(200,206,255,0) 78%); clip-path: polygon(44% 0, 56% 0, 88% 100%, 12% 100%)"></div>',
 big('STILL<br>CAUGHT',34,110,344,BONE,1.04,'line-height: 1.0; '),im('caseback',cx,90,cw),im('kingred',cx+121,214,cw*.48,0,'filter: drop-shadow(0 26px 24px rgba(0,0,0,.6)); ','A red chess king locked in a glass case'),im('casefront',cx,90,cw),bar,draft(BONE,crop(864,60,512,686),.5),
 ser('The false alerts are gone. The attacker is not.',640,150,32,BONE,220),logo(BONE)],g=.75)
# 11
h2,x2=620,440
board('S11','11. Look twice',BLUE,[wall('#0B0E9A',.26),rect(0,0,750,900,BONE),light(20,5,.35,.40),draft(INK,ring(750,430,360)+'M750 0V900',.3),
 f'<h1 aria-label="Look twice" style="margin: 0"><span style="position: absolute; left: 36px; top: 60px; font-family: {GO}; font-weight: 800; font-size: 270px; line-height: 1; letter-spacing: -0.02em; color: {BLUE}">Look</span><span style="position: absolute; left: 900px; top: 560px; font-family: {GO}; font-weight: 800; font-size: 250px; line-height: 1; letter-spacing: -0.02em; color: {BONE}">twice</span></h1>',
 im('ribbon',960,60,560,18,'filter: drop-shadow(14px 24px 16px rgba(0,0,0,.4)); '),
 im('head',x2,150,h2,0,SH,'The same wrapped head, now with open eyes'),f'<img src="../../objects/eyes.webp" alt="" style="position: absolute; left: {x2+h2*.5-235:.0f}px; top: {150+h2*.285:.0f}px; width: 470px; height: 92px; object-fit: cover; transform: rotate(-3deg); box-shadow: 0 14px 22px rgba(0,0,0,.45)">',
 im('die',1200,270,150,22,SH),im('die',60,560,170,-18,SH),im('die',-120,720,330,14,far(9)),ser('Named after the Greek who saw through a lie.',1040,450,32,BONE,350),
 f'<a href="C01.dc.html" style="position: absolute; left: 250px; top: 800px; display: flex; align-items: center; height: 56px; padding: 0 28px; background: {INK}; color: {BONE}; font-family: {SE}; font-size: 24px; text-decoration: none">Open the console</a>'],g=.55)
# phones
board('P01','Phone, the blindfold',BONE,[light(20,5,.5,.2),draft(INK,ring(200,470,190)+ring(200,470,220),.3,390,844),big('PALA<br>MEDES',14,70,150,INK,1.36,'line-height: 1; '),im('ribbon',210,430,330,-9),im('head',-34,300,470,0,SH,'A head wrapped in cloth strips, blindfolded in red'),im('blind',-34+470*.244-3,300+470*1.224*.2395,470*.522),
 ser('Your fraud alerts are blindfolded.',20,18,25,INK,300),rect(0,764,390,80,INK),f'<p style="position: absolute; left: 20px; top: 786px; margin: 0; color: {BONE}; font-family: {SE}; font-size: 21px; line-height: 1.6">Scroll to take it off</p>'],390,844,.5)
board('P05','Phone, attack',BONE,[light(50,0,.45,.2),disc(-30,170,450,RED),draft(INK,ring(195,395,240)+'M195 0V844',.3,390,844),big('ATTACK',14,130,131,INK,2.1),im('king',92,250,206,0,SH,'A chess king surrounded by pawns'),*[im('pawn',x,y,w,0,'filter: drop-shadow(8px 10px 8px rgba(0,0,0,.4)) brightness(.8); ') for x,y,w in((20,600,110),(262,600,110),(66,640,140),(188,640,140))],im('pawn',-110,600,220,0,far(4)),im('pawn',280,600,220,0,far(4)),
 ser('Hundreds of accounts, one target. Call the fraud team.',20,22,26,INK,340)],390,844,.5)
# console
import math
def sp(at,dx,W,H,c,w=4,seed=1):
    d=''
    for i in range(0,121):
        u=i/120;up=1/(1+math.exp(-(u-at-.02)*150)) if at<1 else 0;d+=('L' if i else 'M')+f'{u*W:.0f} {H*.80-up*H*.56+math.sin(u*70+seed*2)*1.8+math.sin(u*31+seed)*1.4:.1f}'
    return f'<svg aria-hidden="true" viewBox="0 0 {W} {H}" preserveAspectRatio="none" style="display: block; width: 100%; height: {H}px"><path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>'
ROWS=[('Invalid payments','Validator','31%','0.1%',.23,'10:14',INK),('Alert rate','Scorer','5.2x','1.0x',.30,'10:18',RED),('Top ten accounts','Alerts','44%','6%',.42,'10:25',RED),('Failed data tests','dbt','2','0',.55,'10:33',INK),('Error logs','Elasticsearch','Missing','1.0x',None,'','')]
def row(n,s,v,no,at,wh,c,first):
    mid=(f'<div style="position: relative">{sp(at,0,700,64,c,5 if first else 4,len(n))}<span style="position: absolute; top: 2px; right: {100-at*100:.0f}%; padding: 2px 8px; margin-right: 10px; background: {RED if first else "transparent"}; color: {BONE if first else INK}; font-size: 17px; white-space: nowrap">{"First, " if first else ""}{wh}</span></div>' if at is not None else '<div style="font-size: 19px; color: #5A524A">Elasticsearch did not answer</div>')
    return f'<div style="display: grid; grid-template-columns: 220px minmax(0, 1fr) 130px 90px; gap: 24px; align-items: center; min-height: 78px; border-bottom: 1px solid #CFC4B4"><div style="font-size: 21px; line-height: 1.15">{n}<span style="display: block; font-size: 16px; color: #5A524A">{s}</span></div>{mid}<div style="text-align: right; font-family: {AN if at is not None else SE}; font-size: {38 if at is not None else 21}px; line-height: 1; color: {c or "#5A524A"}">{v}</div><div style="text-align: right; font-size: 17px; color: #5A524A">{no}</div></div>'
bt=lambda t,bg,fg,b='':f'<button type="button" style="min-height: 54px; padding: 0 26px; border: {b or "0"}; background: {bg}; color: {fg}; font-family: {SE}; font-size: 21px">{t}</button>'
F['C01']=('Console: incident',1440,1080,f'''<div style="position: relative; min-height: 1080px; background: {BONE}; color: {INK}; font-family: {SE}; overflow: hidden">
<header style="display: flex; flex-wrap: wrap; align-items: center; gap: 8px 36px; padding: 14px 44px; border-bottom: 2px solid {INK}"><span style="font-family: {AN}; font-size: 30px; line-height: 1.2">PALAMEDES</span><nav aria-label="Console" style="display: flex; gap: 28px; font-size: 20px; flex: 1"><a href="#incidents" aria-current="page" style="color: {INK}; padding: 10px 0; text-decoration-thickness: 3px; text-underline-offset: 8px">Incidents</a><a href="#system" style="color: {INK}; padding: 10px 0; text-decoration: none">System</a></nav><span style="font-size: 17px; color: #5A524A">Sample data, replay time</span></header>
<main>
<section style="display: flex; flex-wrap: wrap; min-height: 330px">
<div style="position: relative; flex: 3 1 560px; overflow: hidden; background: {INK}; color: {BONE}; min-height: 330px"><img src="../../objects/tv.webp" alt="" style="position: absolute; right: -40px; top: 20px; width: 430px; height: auto; transform: rotate(7deg)"><div style="position: relative; padding: 40px 44px 34px"><h1 data-testid="verdict" style="margin: 0; font-family: {AN}; font-weight: 400; font-size: 148px; line-height: .98; letter-spacing: -0.01em">PIPELINE<br>FAULT</h1></div></div>
<div data-testid="possible-attack" style="position: relative; flex: 1 1 340px; overflow: hidden; background: {RED}; color: {BONE}; min-height: 330px"><img src="../../objects/king.webp" alt="" style="position: absolute; right: -6px; top: 34px; width: 190px; height: auto"><div style="position: relative; padding: 40px 32px"><h2 style="margin: 0; font-family: {AN}; font-weight: 400; font-size: 66px; line-height: 1">POSSIBLE<br>ATTACK</h2><p style="margin: 18px 0 0; max-width: 210px; font-size: 21px; line-height: 1.25">44% of alerts hit the same ten accounts. A person must check.</p></div></div>
</section>
<p data-testid="stage" style="margin: 0; padding: 20px 44px; font-size: 24px; line-height: 1.3; border-bottom: 2px solid {INK}">Final since 10:34. Invalid payments moved first, and two data tests agree.</p>
<section aria-label="Evidence" data-testid="evidence-table" style="padding: 10px 44px 0">{"".join(row(*r,i==0) for i,r in enumerate(ROWS))}</section>
<section style="display: flex; flex-wrap: wrap; align-items: center; gap: 14px; padding: 26px 44px 40px"><p data-testid="alert-status" style="margin: 0; flex: 1 1 320px; font-size: 21px; line-height: 1.3">P1 alert, sent once. You accepted it at 10:21.</p>{bt("Mark verdict wrong","transparent",INK,"2px solid "+INK)}{bt("Open logs in Kibana","transparent",INK,"2px solid "+INK)}{bt("Review the replay",BLUE,BONE)}</section>
</main><div aria-hidden="true" class="grain" style="position: absolute; inset: 0; opacity: .35; pointer-events: none"></div></div>''')

# plates for the document
t=lambda x,y,w,s,c,a,b,bs=22:big(a,x,y,s,c,1,'','div')+ser(b,x,y+s*1.14,bs,c,w)
board('X1','Palette',BONE,[rect(0,0,470,760,BONE),rect(470,0,330,760,INK),rect(800,0,330,760,RED),rect(1130,0,310,760,BLUE),
 im('head',40,250,430,0,SH),im('blind',40+430*.244-3,250+430*1.224*.2395,430*.522),im('king',540,300,230,0,'filter: drop-shadow(0 0 40px rgba(239,230,218,.25)) brightness(1.5); '),coin('coinA',850,400,250,-14,1),im('die',1190,420,200,12,SH+'saturate(1.2)'),
 t(36,40,380,84,INK,'BONE','#EFE6DA<br>Paper. The default ground.'),t(506,40,270,84,BONE,'INK','#0E0C0C<br>Words, frames, night.'),t(836,40,270,84,BONE,'RED','#C8151C<br>Something is wrong.'),t(1166,40,250,84,BONE,'BLUE','#1C22E6<br>We looked again.')],1440,760,.5)
board('X2','Type',BONE,[rect(0,0,760,860,INK),rect(760,430,680,430,BLUE),big('LOUD',36,44,390,BONE,1.4,'','div'),ser('Anton. One to three words. It names the thing.',44,690,34,BONE,560),
 ser('The quiet voice explains it in one short sentence.',806,56,62,INK,580,'line-height: 1.05; '),ser('STIX Two Text. Captions, labels, tables, buttons.',808,350,28,INK,600),
 goth('twice',790,520,300,BONE),ser('Grenze Gotisch. Only after the replay.',808,790,28,BONE,600)],1440,860,.5)
S5=[light(50,0,.45,.26)+draft(INK,ring(720,390,360)+ring(720,390,430)+'M720 0V900M0 390H1440'),disc(400,70,640,RED),big('ATTACK',36,190,440,INK,1.16,'letter-spacing: 0.032em; ','div'),im('king',567,40,306,0,SH)+''.join(im('pawn',x,y,w,0,'filter: drop-shadow(14px 18px 14px rgba(0,0,0,.4)) brightness(.8); ') for x,y,w in pw),im('pawn',-150,560,420,0,far(8))+im('pawn',1190,560,420,0,far(8))+ser('Hundreds of accounts, one target.',48,44,34,INK,320)+ser('Call the fraud team.',1150,44,34,INK,240)+'<div class="grain" style="position: absolute; inset: 0; opacity: .5"></div>']
CAP=['1. Paper and drafting lines','2. One flat shape','3. One huge word','4. One object, casting a shadow','5. Something close and blurred, then grain']
pan=''
for i in range(5):
    x,y=[(30,30),(495,30),(960,30),(30,400),(495,400)][i]
    pan+=f'<div style="position: absolute; left: {x}px; top: {y}px; width: 450px; height: 281px; overflow: hidden; background: {BONE}"><div style="position: absolute; left: 0; top: 0; width: 1440px; height: 900px; transform: scale(.3125); transform-origin: 0 0">{"".join(S5[:i+1])}</div></div>'+ser(CAP[i],x,y+292,22,BONE,450)
board('X3','How a scene is built',INK,[pan,big('FIVE<br>LAYERS',960,412,142,BONE,1.0,'line-height: 1.02; ','div')],1440,760,.4)
cs=[('ATTACK',RED,'king',70,250,150,BONE),('SALES RUSH',BONE,'box1',30,330,240,INK),('PIPELINE FAULT',INK,'tv',4,320,284,BONE),('BAD RELEASE',BONE,'dominoes',16,390,520,INK),('UNDETERMINED','#CFC4B4','die',60,340,170,INK)]
board('X4','Five verdicts',INK,[''.join(f'<div style="position: absolute; left: {i*288}px; top: 0; width: 288px; height: 620px; overflow: hidden; background: {c}">'+big('<br>'.join(n.split(' ',1)),20,26,76 if o!='die' else 46,f,1.12 if o!='die' else 1.7,'line-height: 1.04; ','div')+im(o,x,y,w,0,SH if o!='die' else 'filter: grayscale(1) brightness(1.5) drop-shadow(26px 34px 26px rgba(0,0,0,.42)); ')+'</div>' for i,(n,c,o,x,y,w,f) in enumerate(cs))],1440,620,.5)
