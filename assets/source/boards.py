# Puts the scenes together. Writes scenes/html, scenes, backgrounds and words.
# python3 source/boards.py          everything
# python3 source/boards.py S05 C01  only these
import os,pathlib;os.chdir(pathlib.Path(__file__).resolve().parents[1])  # assets/
import re,sys,cv2,numpy as np
BONE,INK,RED,BLUE='#EFE6DA','#0E0C0C','#C8151C','#1C22E6'
AN,SE,GO="Anton, Impact, sans-serif","'STIX Two Text', 'Times New Roman', serif","'Grenze Gotisch', 'UnifrakturCook', serif"
def im(n,x,y,w,rot=0,ex='',alt=''):
    return f'<img src="../../objects/{n}.webp" alt="{alt}" style="position: absolute; left: {x}px; top: {y}px; width: {w}px; height: auto; transform: rotate({rot}deg); {ex}">'
def big(t,x,y,s,c,k=1,ex='',tag='h1'):
    return f'<{tag} style="position: absolute; left: {x}px; top: {y}px; margin: 0; font-family: {AN}; font-weight: 400; font-size: {s}px; line-height: 1; letter-spacing: -0.012em; white-space: nowrap; color: {c}; transform: scaleY({k}); transform-origin: 0 0; {ex}">{t}</{tag}>'
def ser(t,x,y,s,c,w=360,ex=''):
    return f'<p style="position: absolute; left: {x}px; top: {y}px; width: {w}px; margin: 0; font-family: {SE}; font-size: {s}px; line-height: 1.12; letter-spacing: -0.01em; color: {c}; {ex}">{t}</p>'
def logo(c,x=44,y=36):
    return f'<div style="position: absolute; left: {x}px; top: {y}px; color: {c}"><span style="display: block; font-family: {AN}; font-size: 30px; line-height: 1; letter-spacing: 0.01em">PALAMEDES</span><span style="display: block; margin-top: 6px; font-family: {SE}; font-size: 16px; line-height: 1">Fraud alert diagnosis</span></div>'
def rect(x,y,w,h,c,ex=''):return f'<div style="position: absolute; left: {x}px; top: {y}px; width: {w}px; height: {h}px; background: {c}; {ex}"></div>'
def disc(x,y,d,c,ex=''):return rect(x,y,d,d,c,'border-radius: 50%; '+ex)
def marks(c,pts):
    return '<svg aria-hidden="true" width="1440" height="900" style="position: absolute; inset: 0">'+f'<path d="{"".join(f"M{x-9} {y}h18M{x} {y-9}v18" for x,y in pts)}" stroke="{c}" stroke-width="1.5" fill="none"/></svg>'
F={}
def board(n,title,bg,body,w=1440,h=900,g=.55):
    F[n]=(title,w,h,f'<div style="position: relative; width: {w}px; height: {h}px; overflow: hidden; background: {bg}">\n'+'\n'.join(body)+f'\n<div aria-hidden="true" class="grain" style="position: absolute; inset: 0; opacity: {g}; pointer-events: none"></div>\n</div>')
exec(open('source/scenes.py').read())

NAME=dict(S01='01-blindfold',S02='02-money',S03='03-spike',S04='04-clock',S05='05-attack',S06='06-sales-rush',S07='07-data-fault',S08='08-bad-release',S09='09-play-it-again',S10='10-still-caught',S11='11-look-twice',P01='phone-blindfold',P05='phone-attack',C01='console-incident',X1='plate-palette',X2='plate-type',X3='plate-layers',X4='plate-verdicts')
FONT=''.join(f"@font-face{{font-family:'{f}';font-weight:100 900;src:url(../../fonts/{p}.woff2) format('woff2')}}\n" for f,p in(('Anton','anton'),('STIX Two Text','stix-two-text'),('Grenze Gotisch','grenze-gotisch')))
for n,(t,w,h,b) in F.items():
    b=b.replace('C01.dc.html','console-incident.html')
    open(f'scenes/html/{NAME[n]}.html','w').write(f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>{t}</title>\n<style>\n{FONT}body{{margin:0}}\na{{color:#0E0C0C}}\n.grain{{background:url(../../elements/grain.png);mix-blend-mode:overlay}}\n</style>\n</head>\n<body>\n{b}\n</body>\n</html>\n')
if __name__=='__main__':
    from playwright.sync_api import sync_playwright
    want=sys.argv[1:]
    with sync_playwright() as p:
        g=p.chromium.launch().new_page(device_scale_factor=2)
        for n,(t,w,h,b) in F.items():
            if want and n not in want:continue
            g.set_viewport_size({'width':w,'height':h});g.goto(pathlib.Path(f'scenes/html/{NAME[n]}.html').resolve().as_uri());g.evaluate('document.fonts.ready');g.wait_for_timeout(500)
            g.screenshot(path=f'scenes/{NAME[n]}.jpg',type='jpeg',quality=86)
            if n[0]!='S':continue
            # the same scene taken apart: ground without objects or words, and each headline on its own
            g.evaluate("""()=>{const r=document.body.firstElementChild;r.querySelectorAll('img,h1,p,a').forEach(e=>{if(!e.hasAttribute('data-ground'))e.style.visibility='hidden'});
              r.querySelectorAll('div').forEach(e=>{if(e.querySelector('span')||/Anton/.test(e.style.fontFamily)||/rotate/.test(e.style.transform)||e.style.width=='30px')e.style.visibility='hidden'})}""")
            g.screenshot(path='/tmp/g.png');im=cv2.imread('/tmp/g.png');cv2.imwrite(f'backgrounds/{NAME[n]}.webp',im,[cv2.IMWRITE_WEBP_QUALITY,84])
            g.evaluate("""()=>{const r=document.body.firstElementChild;r.style.background='none';document.body.style.background='none';
              r.querySelectorAll('*').forEach(e=>e.style.visibility='hidden');
              r.querySelectorAll('h1,h1 *,div,p').forEach(e=>{const f=getComputedStyle(e).fontFamily,z=parseFloat(getComputedStyle(e).fontSize);if((/^Anton|^"?Grenze/.test(f))&&z>100&&!e.hasAttribute('data-ground')){e.style.visibility='visible';e.style.filter='none'}})}""")
            g.screenshot(path='/tmp/g.png',omit_background=True);im=cv2.imread('/tmp/g.png',-1);y,x=np.where(im[...,3]>3);cv2.imwrite(f'words/{NAME[n]}.webp',im[y.min():y.max()+1,x.min():x.max()+1],[cv2.IMWRITE_WEBP_QUALITY,92]);print(n)
