# Draws the small graphic parts as SVG: wordmarks, disc, drafting lines, crop marks, barcode and so on.
import os,pathlib;os.chdir(pathlib.Path(__file__).resolve().parents[1])  # assets/
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.varLib.instancer import instantiateVariableFont
BONE,INK,RED,BLUE='#EFE6DA','#0E0C0C','#C8151C','#1C22E6'
AN=TTFont('fonts/anton.woff2');ST=TTFont('fonts/stix-two-text.woff2');GO=instantiateVariableFont(TTFont('fonts/grenze-gotisch.woff2'),{'wght':800})
def text(f,t,size,x=0,y=0,sp=0):
    """Text as outlines, so the file looks the same without the font."""
    k=size/f['head'].unitsPerEm;gs=f.getGlyphSet();cm=f.getBestCmap();pen=SVGPathPen(gs,lambda v:f'{v:.1f}')
    for ch in t:g=cm[ord(ch)];gs[g].draw(TransformPen(pen,(k,0,0,-k,x,y)));x+=gs[g].width*k+sp*size
    return pen.getCommands(),x
def out(n,w,h,b):open(f'elements/{n}.svg','w').write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{b}</svg>\n')
def line(n,w,h,d,c=INK):out(n,w,h,f'<path d="{d}" stroke="{c}" stroke-width="1.5" fill="none"/>')
ring=lambda cx,cy,r:f'M{cx-r} {cy}a{r} {r} 0 1 0 {2*r} 0a{r} {r} 0 1 0 {-2*r} 0'
for n,c in(('ink',INK),('bone',BONE)):
    d,x=text(AN,'PALAMEDES',200,4,180,-.005);out(f'wordmark-{n}',x+4,190,f'<path d="{d}" fill="{c}"/>')
    d,x=text(AN,'PALAMEDES',120,2,108,.01);e,_=text(ST,'Fraud alert diagnosis',62,2,176);out(f'logo-{n}',max(x,_)+4,196,f'<path d="{d}{e}" fill="{c}"/>')
for n,t,c in(('look',"Look",BLUE),('twice','twice',BONE),('again','again',BONE)):
    d,x=text(GO,t,300,10,250,-.02);out(f'blackletter-{n}',x+16,340,f'<path d="{d}" fill="{c}"/>')
out('red-disc',640,640,f'<circle cx="320" cy="320" r="320" fill="{RED}"/>')
line('drafting-rings',880,880,ring(440,440,360)+ring(440,440,430)+'M440 0V880M0 440H880')
line('drafting-grid',1440,900,''.join(f'M0 {y}H1440' for y in(150,300,450,600,750))+''.join(f'M{x} 0V900' for x in(180,420,660,900,1140,1380)))
line('fall-arcs',900,560,'M0 540H900'+''.join(f'M{20+i*147} 540A{330-i*22} {330-i*22} 0 0 1 {330+i*120} {324-i*22}' for i in range(5)))
s=26;w,h=512,640;line('crop-marks',514,642,f'M1 {1+s}V1h{s}M{1+w-s} 1h{s}v{s}M{1+w} {1+h-s}v{s}h{-s}M{1+s} {1+h}h{-s}v{-s}')
line('registration-cross',20,20,'M1 10h18M10 1v18')
out('barcode',101,96,''.join(f'<rect x="{x}" width="{w}" height="96" fill="{INK}"/>' for x,w in[(0,4),(8,9),(21,3),(28,6),(40,12),(56,3),(63,8),(76,4),(84,3),(91,10)]))
out('glitch-bars',300,60,f'<path d="M0 0H120V8H0zM200 46H300V58H200z" fill="{BONE}"/><path d="M150 24H210V38H150z" fill="{INK}"/>')
out('light-beam',680,900,'<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="#C8CEFF" stop-opacity=".34"/><stop offset=".78" stop-color="#C8CEFF" stop-opacity="0"/></linearGradient></defs><path d="M299 0H381L598 900H82z" fill="url(#g)"/>')
