# Draws the Palamedes logo: python3 assets/source/logo.py
import os,pathlib;os.chdir(pathlib.Path(__file__).resolve().parents[1])
import math,io
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from PIL import Image
from playwright.sync_api import sync_playwright
BONE,INK,RED,BLUE='#EFE6DA','#0E0C0C','#C8151C','#1C22E6'
os.makedirs('logo',exist_ok=True)
AN=TTFont('fonts/anton.woff2')
def word(h,x,y,c):
    """PALAMEDES as outlines, with capitals h high, standing on y"""
    k=h/AN['OS/2'].sCapHeight if getattr(AN['OS/2'],'sCapHeight',0) else h/1434
    gs=AN.getGlyphSet();cm=AN.getBestCmap();p=SVGPathPen(gs,lambda v:f'{v:.1f}')
    for ch in 'PALAMEDES':g=gs[cm[ord(ch)]];g.draw(TransformPen(p,(k,0,0,-k,x,y)));x+=g.width*k-.0043*h
    return f'<path d="{p.getCommands()}" fill="{c}"/>',x
def mark(x,y,s,lens,top=RED,low=BLUE,d=62,pupil=36,mono=False):
    """s = height. Two circles of radius 132, centres 2d apart. The pupil is a real hole."""
    r=132;k=s/(2*r+2*d);cy=r+d;w=math.sqrt(r*r-d*d);a,b=r-w,r+w
    def hole(q):return f'M{r-q} {cy}a{q} {q} 0 1 0 {2*q} 0a{q} {q} 0 1 0 {-2*q} 0z'
    eye=f'M{a:.2f} {cy}A{r} {r} 0 0 1 {b:.2f} {cy}A{r} {r} 0 0 1 {a:.2f} {cy}z'
    up=f'M{a:.2f} {cy}A{r} {r} 0 1 1 {b:.2f} {cy}A{r} {r} 0 0 0 {a:.2f} {cy}z'
    dn=f'M{b:.2f} {cy}A{r} {r} 0 1 1 {a:.2f} {cy}A{r} {r} 0 0 0 {b:.2f} {cy}z'
    if mono:g=f'<path d="{up}{dn}" fill="{top}"/><circle cx="{r}" cy="{cy}" r="{pupil}" fill="{top}"/>'
    else:  # whole circles run under the eye, so no gap can show at its edge
        disc=lambda q:f'M0 {q}a{r} {r} 0 1 0 {2*r} 0a{r} {r} 0 1 0 {-2*r} 0z'+hole(pupil+3)
        g=f'<path d="{disc(r)}" fill="{top}" fill-rule="evenodd"/><path d="{disc(r+2*d)}" fill="{low}" fill-rule="evenodd"/><path d="{eye}{hole(pupil)}" fill="{lens}" fill-rule="evenodd"/>'
    return f'<g transform="translate({x:.2f} {y:.2f}) scale({k:.5f})">{g}</g>',2*r*k
def out(n,w,h,b,bg=None):
    r=f'<path d="M0 0h{w:.0f}v{h:.0f}H0z" fill="{bg}"/>' if bg else ''
    open(f'logo/{n}.svg','w').write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="Palamedes">{r}{b}</svg>\n')
small=dict(d=54,pupil=44)   # rounder, bigger pupil: under 48 px
for n,kw in(('light',dict(lens=INK)),('dark',dict(lens=BONE)),('mono-ink',dict(lens='',top=INK,low=INK,mono=True)),('mono-bone',dict(lens='',top=BONE,low=BONE,mono=True))):
    c=INK if n in('light','mono-ink') else BONE
    m,_=mark(4,4,388,**kw);out(f'mark-{n}',272,396,m)
    m,mw=mark(4,4,388,**kw);t,e=word(226,4+mw+72,4+194+113,c);out(f'logo-{n}',e+4,396,m+t)
    t,e=word(150,4,396+44+150,c);m,_=mark((e+4)/2-132,4,388,**kw);out(f'logo-stacked-{n}',e+4,396+44+150+6,m+t)
m,w=mark(0,0,700,BONE);m,_=mark(512-w/2,162,700,BONE);out('avatar',1024,1024,m,INK)
m,w=mark(0,0,60,INK,**small);m,_=mark(32-w/2,2,60,INK,**small);out('favicon',64,64,m)
s=open('logo/favicon.svg').read();a='<style>@media(prefers-color-scheme:dark){.e{fill:'+BONE+'}}</style>'
i=s.rindex(f'fill="{INK}"');s=s[:i]+f'class="e" '+s[i:];s=s.replace('aria-label="Palamedes">','aria-label="Palamedes">'+a);open('logo/favicon.svg','w').write(s)
m,mw=mark(106,130,380,INK);t,e=word(150,106+mw+56,395,INK);out('social-preview',1280,640,m+t,BONE)
with sync_playwright() as p:
    b=p.chromium.launch()
    def png(n,o,width):
        t=open(f'logo/{n}.svg').read();w,h=[float(t.split(k+'="')[1].split('"')[0]) for k in('width','height')]
        g=b.new_page(viewport={'width':width,'height':round(width*h/w)});g.set_content('<style>body{margin:0}svg{width:100vw;height:100vh;display:block}</style>'+t);d=g.screenshot(omit_background=True);g.close()
        if o:open(f'logo/{o}.png','wb').write(d)
        return Image.open(io.BytesIO(d))
    for n in('light','dark','mono-ink','mono-bone'):
        png(f'mark-{n}',f'mark-{n}',816);png(f'logo-{n}',f'logo-{n}',2000);png(f'logo-stacked-{n}',f'logo-stacked-{n}',1400)
    png('avatar','avatar',1024);png('avatar','apple-touch-icon',180);png('social-preview','social-preview',1280)
    im=[png('favicon',None,q) for q in(16,32,48)];im[2].save('logo/favicon.ico',sizes=[(q,q) for q in(16,32,48)],append_images=im[:2])
