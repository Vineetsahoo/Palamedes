# Draws the two struck coins.
import os,pathlib;os.chdir(pathlib.Path(__file__).resolve().parents[1])  # assets/
import cv2,numpy as np,runpy
from playwright.sync_api import sync_playwright
m=runpy.run_path('source/cut.py');shade,tone,save,blur,fbm=[m[k] for k in('shade','tone','save','blur','fbm')]
S=900
prof='''<path d="M585 730C560 690 566 652 590 626C622 632 654 622 660 594C664 578 656 570 658 560C668 552 670 544 662 536C672 528 672 516 662 506C658 494 664 488 682 482C692 476 688 464 680 452L648 398C642 380 648 366 646 344C640 262 570 214 478 214C372 214 300 290 300 388C300 462 332 506 350 560C362 604 350 660 318 730Z" fill="#fff"/>
<path d="M298 366L650 350L660 412L302 432Z" fill="#000"/><path d="M296 374L652 358L658 404L300 424Z" fill="#fff"/><path d="M312 380C250 372 214 402 168 384L176 430C222 444 258 420 312 422Z" fill="#fff"/><path d="M312 408C262 430 240 470 196 476L214 512C262 500 286 462 322 428Z" fill="#ddd"/>
<g stroke="#000" stroke-width="7" fill="none" opacity=".8"><path d="M330 330C420 300 540 296 640 322"/><path d="M352 282C430 250 540 250 616 276"/><path d="M316 470C420 480 540 476 640 452"/><path d="M340 530C430 548 540 540 610 520"/><path d="M356 600C420 620 500 616 566 600"/><path d="M345 660C420 690 500 690 570 672"/></g>'''
pi='''<path d="M250 270H650V330H612V640H532V330H368V640H288V330H250z" fill="#fff"/>'''+''.join(f'<ellipse cx="{450+a*212}" cy="{470+b*190}" rx="40" ry="16" transform="rotate({r} {450+a*212} {470+b*190})" fill="#ddd"/>' for a,b,r in[(-1.05,.4,60),(-1.18,0,85),(-1.12,-.4,110),(1.05,.4,-60),(1.18,0,-85),(1.12,-.4,-110),(-.8,.8,40),(.8,.8,-40)])
beads=''.join(f'<circle cx="{450+404*np.cos(i*np.pi/36):.1f}" cy="{450+404*np.sin(i*np.pi/36):.1f}" r="11" fill="#fff"/>' for i in range(72))
def svg(c,t):return f'<svg xmlns="http://www.w3.org/2000/svg" width="{S}" height="{S}"><rect width="{S}" height="{S}"/><defs><path id="p" d="M450 450m-338 0a338 338 0 1 1 676 0"/></defs>{beads}{c}<text font-family="Georgia,DejaVu Serif" font-weight="700" font-size="60" fill="#fff" letter-spacing="19"><textPath href="#p" startOffset="50%" text-anchor="middle">{t}</textPath></text></svg>'
with sync_playwright() as p:
    g=p.chromium.launch().new_page(viewport={'width':S,'height':S})
    for n,c,t in(('coinA',prof,'ΠΑΛΑΜΗΔΗΣ'),('coinB',pi,'ΔΙΣ ΟΡΑ')):
        g.set_content('<body style="margin:0">'+svg(c,t));h=cv2.imdecode(np.frombuffer(g.screenshot(),np.uint8),0).astype(np.float32)/255
        d=cv2.distanceTransform((h>.5).astype(np.uint8),cv2.DIST_L2,5);y,x=np.mgrid[0:S,0:S].astype(np.float32);r=np.hypot(x-S/2,y-S/2);an=np.arctan2(y-S/2,x-S/2);N=fbm(S,S,6,6)
        R=S*.485*(1+.010*np.sin(an*3+1)+.006*np.sin(an*8));a=blur((r<R).astype(np.float32),1.4)
        Z=blur(np.minimum(d,46)**.62*3.6*np.clip(h*1.4,0,1),1.7)+np.clip((R-r),0,16)*0+13*np.exp(-((r-R+17)/11)**2)+N*3.4+fbm(S,S,90,3)*.7-14*np.clip((r-R+12)/12,0,1)
        g_=shade(Z,(-.6,-.62,.5),.55,22,.10,9,.055);patina=np.clip(.86+.2*N,.5,1.1);save(n,tone(g_*patina*(1.12-.34*((x+y)/S-.6)),1.45,.0),a,grain=.06)
