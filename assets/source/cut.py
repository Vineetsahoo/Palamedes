# Draws the cutouts with a rough, photographed look: head, cloth, chess pieces, mountain, eye.
# Running it replaces the files in objects/. See "Drawing it again" in assets/README.md first.
import os,pathlib;os.chdir(pathlib.Path(__file__).resolve().parents[1])  # assets/
import numpy as np, cv2
from scipy.interpolate import PchipInterpolator as PI
R=np.random.default_rng(4)
def fbm(h,w,s=8,o=6,g=.5,ax=1.,ay=1.):
    a=np.zeros((h,w),np.float32);k=1.
    for i in range(o):
        n=R.standard_normal((max(2,int(h/w*s*ay)+3),max(2,int(s*ax)+3))).astype(np.float32);a+=k*cv2.resize(n,(w,h),interpolation=cv2.INTER_CUBIC);k*=g;s*=2
    return a/2
def blur(a,s):return cv2.GaussianBlur(a.astype(np.float32),(0,0),s)
def shade(Z,L=(-.55,-.5,.67),spec=.35,sh=22,amb=.1,ao=26,aok=.03):
    gy,gx=np.gradient(Z.astype(np.float32));n=np.dstack([-gx,-gy,np.ones_like(Z)]);n/=np.linalg.norm(n,axis=2,keepdims=True)
    l=np.array(L)/np.linalg.norm(L);d=np.clip(n@l,0,1);h=l+np.array([0,0,1.]);h/=np.linalg.norm(h);s=np.clip(n@h,0,1)**sh
    return amb+(1-amb)*d+spec*s-np.clip((blur(Z,ao)-Z)*aok,0,.5)
def tone(v,c=1.35,b=0.):v=np.clip(v+b,0,1);return np.clip((v-.5)*c+.5,0,1)
def save(n,g,a,col=None,grain=.07,q=86):
    h,w=g.shape;g=np.clip(g+R.standard_normal((h,w))*grain*(1-.4*np.abs(g-.5)),0,1).astype(np.float32)
    if col is None:c=np.dstack([g*.96,g*.985,g])        # bone-black, BGR
    else:
        lo,mi,hi=[np.array(x[::-1],np.float32)/255 for x in col];t=g[...,None];c=np.where(t<.55,lo+(mi-lo)*t/.55,mi+(hi-mi)*(t-.55)/.45)
    o=np.dstack([np.clip(c,0,1)*255,np.clip(a,0,1)*255]).astype(np.uint8)
    ys,xs=np.where(o[...,3]>4);o=o[ys.min():ys.max()+1,xs.min():xs.max()+1];cv2.imwrite(f'objects/{n}.webp',o,[cv2.IMWRITE_WEBP_QUALITY,q]);print(n,o.shape)
RED=((26,2,5),(178,14,20),(226,40,34));BLUE=((4,4,30),(26,34,226),(150,176,255))

def head():
    H,W=1500,1300;y,x=np.mgrid[0:H,0:W].astype(np.float32);x-=W/2;t=y/H
    P=[(0,.0),(.0299,.0),(.03,.012),(.045,.09),(.09,.165),(.17,.215),(.27,.232),(.36,.226),(.45,.208),(.53,.172),(.585,.128),(.615,.108),(.66,.104),(.72,.118),(.77,.19),(.82,.33),(.88,.425),(1,.47)]
    w=PI([p[0] for p in P],[p[1] for p in P])(np.linspace(0,1,H)).astype(np.float32)*W;w=np.maximum(w,.01)[:,None]
    q=np.clip(1-(x/w)**2,0,1);a=blur((np.abs(x)<w).astype(np.float32),1.2);z=np.sqrt(q)*np.minimum(w,W*.25)
    G=lambda cx,cy,sx,sy:np.exp(-((x-cx*W)/(sx*W))**2-((t-cy)/sy)**2)
    z+=46*G(0,.345,.03,.055)+40*G(0,.40,.043,.022)-40*G(-.095,.318,.052,.028)-40*G(.095,.318,.052,.028)+20*G(-.09,.272,.075,.018)+20*G(.09,.272,.075,.018)+15*G(-.115,.40,.05,.04)+15*G(.115,.40,.05,.04)+15*G(0,.478,.055,.011)+14*G(0,.505,.05,.012)-13*G(0,.4915,.06,.005)+18*G(0,.56,.05,.02)
    cur=np.sqrt(q);zz=z.copy();N=fbm(H,W,5,5)
    bands=[]
    for i,c in enumerate(np.linspace(.05,.63,23)):bands.append((c+R.uniform(-.01,.01),R.uniform(-.26,.26),R.uniform(.021,.033),R.uniform(-.05,.05)))
    for c in np.linspace(.66,1.02,11):bands.append((c,R.uniform(-.3,.3),R.uniform(.022,.036),R.uniform(-.09,.02)))
    R.shuffle(bands)
    for k,(c,tl,hw,cv) in enumerate(bands):
        v=(t-c-tl*x/W-cv*cur+.004*N)/hw;m=np.abs(v)<1;e=np.clip((1-np.abs(v))*9,0,1)
        fold=2.6*np.sin(v*7+N*2.4+k)+1.6*np.sin(v*17+N*5+k*2)
        zz=np.where(m,z+9+ (k%5)*2.2+7*np.sqrt(e)+fold,zz)
    zz+=1.1*fbm(H,W,150,3,.7)
    g=tone(shade(zz,(-.62,-.42,.6),.12,14,.05,30,.02)*(.55+.55*np.clip(.5-x/W*1.5,0,1)),1.55,-.03);save('head',g,a)
    # the blindfold is its own layer, so it can be pulled away later
    c=.312;v=(t-c-.02*x/W+.018*cur-.006*N)/.052;hw=w*1.035;q2=np.clip(1-(x/hw)**2,0,1);a2=((np.abs(v)<1+.05*N)&(np.abs(x)<hw)).astype(np.float32)
    f=np.sqrt(q2)*W*.25+12*np.sin(v*5.5+N*2+x/W*5)+6*np.sin(v*13+N*4-x/W*9)+30*G(0,.33,.04,.05)-16*G(-.095,.318,.06,.03)-16*G(.095,.318,.06,.03)
    g=tone(shade(f,(-.6,-.45,.62),.25,20,.08,20,.02)*(.7+.4*np.clip(.5-x/W*1.5,0,1)),1.35);full=np.zeros_like(a2)+blur(a2,1.1)
    o=full.copy();o[0,0]=o[-1,-1]=.05;ys,xs=np.where(a>.02)
    save('blind',g[ys.min():ys.max()+1,xs.min():xs.max()+1],np.maximum(full[ys.min():ys.max()+1,xs.min():xs.max()+1],0)+0,RED);print('blind offset',ys.min(),xs.min(),np.where(full>.02)[0].min(),np.where(full>.02)[1].min(),full.shape)

def cloth(n,H,W,cy,hw,ph,fr,col,taper=True,seed=0):
    y,x=np.mgrid[0:H,0:W].astype(np.float32);u=x/W;N=fbm(H,W,2,3)
    c=np.interp(u,np.linspace(0,1,len(cy)),cy).astype(np.float32);c=blur(c,W*.05)*H;h=np.interp(u,np.linspace(0,1,len(hw)),hw).astype(np.float32)*H;h=blur(h,W*.03)
    v=(y-c)/np.maximum(h,1);p=6.283*(fr*u*(1+.25*u)+ph+.30*v*(1-.3*u)+.10*np.sin(v*2.4+u*5))+N*.45
    edge=.05*np.sin(p*1.0)+.03*N;a=((np.abs(v)<1+edge)&(x>4)&(x<W-6-30*np.abs(np.sin(v*4+1)))).astype(np.float32)
    f=W*.034*np.sin(p)+W*.0085*np.sin(2.3*p+v*1.2+1)+W*.003*np.sin(5.1*p-v*2+N)
    g=tone(shade(f,(-.72,-.32,.6),.3,26,.05,24,.012),1.3,.03);save(n,g,blur(a,1.2),col)

def lathe(n,prof,H,W,top=None,tex=.05,cut=False):
    y,x=np.mgrid[0:H,0:W].astype(np.float32);x-=W/2;ys,rs=zip(*prof);r=PI(ys,rs)(np.linspace(0,1,H)).astype(np.float32)*W;r=np.maximum(r,.01)
    dr=np.gradient(r)[:,None];r=r[:,None];nx=np.clip(x/r,-1,1);nz=np.sqrt(1-nx**2);k=1/np.sqrt(1+dr**2);n_=np.dstack([nx*k,-dr*k*np.ones_like(x),nz*k])
    a=(np.abs(x)<r).astype(np.float32)
    def lit(L,p):l=np.array(L)/np.linalg.norm(L);return np.clip(n_@l,0,1)**p
    g=.06+.62*lit((-.72,-.42,.5),1.15)+.16*lit((.95,-.1,.12),3)+.5*lit((-.5,-.32,.86),46)
    ao=np.clip((blur(np.repeat(r,W,1),18)-r)/22,0,.75);g=g*(1-ao)+tex*fbm(H,W,14,6,.62)*.55
    if top is not None:
        m,z=top(x,y,H,W);gt=tone(shade(z,(-.6,-.5,.62),.4,20,.1,12,.02),1.2);g=np.where(m>.5,gt,g);a=np.maximum(a,m)
    save(n,tone(g,1.4,.0),blur(a,1.1))
def cross(x,y,H,W):
    def box(cx,cy,sx,sy,fl=0):
        ex=sx*(1+fl*np.abs((y-cy)/sy)**2);return np.minimum(1-np.abs(x-cx)/ex,1-np.abs(y-cy)/sy)
    cy=H*.075;b=np.maximum(box(0,cy,W*.034,H*.06,.55),np.where(np.abs(x)<W*.12,np.minimum(1-np.abs(x)/(W*.105),1-np.abs(y-cy+H*.006)/(H*.018*(1+.7*(x/(W*.105))**2))),-1));return (b>0).astype(np.float32),np.clip(b*3.2,0,1)*16
KING=[(0,.0),(.125,.0),(.131,.05),(.15,.07),(.165,.05),(.18,.13),(.205,.205),(.215,.21),(.23,.19),(.30,.155),(.355,.13),(.365,.19),(.385,.2),(.4,.165),(.41,.215),(.43,.225),(.445,.17),(.47,.135),(.56,.125),(.68,.145),(.78,.19),(.80,.25),(.82,.26),(.835,.235),(.845,.29),(.87,.32),(.9,.325),(.915,.3),(.925,.345),(.96,.36),(.995,.355),(1,.34)]
PAWN=[(0,.0),(.01,.06),(.05,.15),(.12,.2),(.19,.205),(.26,.17),(.3,.12),(.315,.115),(.325,.21),(.345,.225),(.365,.2),(.38,.12),(.48,.105),(.62,.13),(.74,.19),(.765,.26),(.79,.275),(.81,.24),(.83,.3),(.87,.335),(.91,.33),(.925,.36),(.97,.375),(1,.365)]

def mountain():
    H,W=1000,2200;y,x=np.mgrid[0:H,0:W].astype(np.float32);u=x/W
    env=np.interp(u,[0,.07,.13,.2,.27,.33,.4,.47,.535,.6,.655,.70,.75,.8,.86,.92,1],[.80,.76,.80,.755,.8,.77,.79,.74,.60,.40,.17,.035,.16,.27,.23,.42,.58]).astype(np.float32);env=blur(env,14)
    rl=np.zeros((1,W),np.float32);k=1.
    for s in(24,50,110,240,500):rl+=k*np.abs(cv2.resize(R.uniform(-1,1,(1,s)).astype(np.float32),(W,1),interpolation=cv2.INTER_LINEAR));k*=.52
    top=(env[0]+(rl[0]-rl.mean())*.045)*H
    wx=fbm(H,W,7,4)*70;d=np.maximum(y-top[None],0);rid=np.zeros((H,W),np.float32);k=1.
    for s in(9,19,40,84,170,330):
        n=cv2.resize(R.standard_normal((int(s*.42)+2,s+2)).astype(np.float32),(W,H),interpolation=cv2.INTER_CUBIC)
        n=cv2.remap(n,(x+wx+d*.22*np.tanh((.7-u)*14)).astype(np.float32),y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT);rid+=k*(1-np.abs(n));k*=.55
    Z=rid*52-np.abs(x-W*.70)*.0+0
    g=shade(Z,(-.8,-.45,.35),0,5,.02,16,.018);g=tone(g*1.15,2.1,-.02);fog=np.clip((y/H-.72)/.28+fbm(H,W,6,5)*.28,0,1);g=g*(1-fog)+fog*.93
    a=(y>top[None]).astype(np.float32);a=blur(a,1)*np.clip((1-y/H)*7+fbm(H,W,9,4)*.4,0,1);save('mountain',g,a,q=80)

def eye():
    H,W=900,1200;y,x=np.mgrid[0:H,0:W].astype(np.float32);x=(x-W/2)/(W/2);y=(y-H/2)/(W/2);N=fbm(H,W,6,6)
    up=-.40*np.clip(1-np.abs((x+.05)/.86)**2.1,0,1)+.05*x;lo=.27*np.clip(1-np.abs((x-.03)/.84)**2.2,0,1)+.05*x;ins=(y>up)&(y<lo)&(np.abs(x)<.85)
    s=.62+.1*N-.42*np.exp(-((y-up+.085)/.022)**2)*(np.abs(x)<.85)-.62*np.clip(np.exp(-((y+.60-.16*(x-.1)**2)/(.075*np.clip(1.15-.45*np.abs(x+.3),.3,1)))**2)*(.8+.35*np.sin(x*150+y*70+4*N))*np.clip((.95-np.abs(x))*9,0,1),0,1)-.25*np.exp(-((y-lo-.1)/.05)**2)*(np.abs(x)<.7)-.22*np.clip(np.abs(x)-.5,0,1)+.12*np.exp(-((y-.42)/.12)**2)
    r=np.hypot(x-.0,(y+.055));th=np.arctan2(y+.055,x);ir=.285
    fib=fbm(H,W,3,2)*0+np.sin(th*46+3*np.sin(th*7))*.5+np.sin(th*97+r*30)*.4;iris=.34+.17*fib*np.clip((r-.1)*8,0,1)+.38*np.exp(-((r-.17)/.045)**2)-.5*np.clip((r-ir+.05)/.05,0,1)
    b=.86-.35*np.abs(x)**1.6+.04*N-.55*np.exp(-np.abs(y-up)/.055);b=np.where(r<ir,iris-.3*np.exp(-np.abs(y-up)/.07),b);b=np.where(r<.115,.02,b);b=np.where(np.hypot(x-.09,y+.15)<.045,1,b);b=np.where(np.hypot(x+.08,y-.04)<.018,.85,b)
    g=np.where(ins,b,s);g=np.where(ins,g,np.where(np.abs(y-lo)<.012,.75,g)).astype(np.float32)
    img=(np.clip(g,0,1)*255).astype(np.uint8).copy()
    for i in range(70):
        u=-.8+1.62*i/69;yy=-.40*max(0,1-abs((u+.05)/.86)**2.1)+.05*u;L=.13+.05*R.random();dx=u*.22+R.uniform(-.02,.02);pts=[]
        for t in np.linspace(0,1,9):pts.append(((u+dx*t**1.3)*W/2+W/2,(yy-L*(t*1.35-.55*t*t)+.03*(1-t))*W/2+H/2))
        for j in range(8):cv2.line(img,tuple(int(v*8) for v in pts[j]),tuple(int(v*8) for v in pts[j+1]),8,max(1,int(6-j*.7)),cv2.LINE_AA,3)
    g=tone(blur(img/255.,1.1),1.5,.02)
    # printed-dot screen
    c,sn=np.cos(.6),np.sin(.6);Y,X=np.mgrid[0:H,0:W];p=9.;U=(X*c+Y*sn)/p*np.pi;V=(-X*sn+Y*c)/p*np.pi;sc=(np.cos(U)*np.cos(V))*.5+.5;ht=1/(1+np.exp(-(g*1.05-.02-sc)*13))
    save('eye',(.25*g+.75*ht).astype(np.float32),np.ones((H,W),np.float32),grain=.03)

def coins():
    im=cv2.imread('objects/archive/coins-photo.png',0);cs=cv2.HoughCircles(cv2.GaussianBlur(im,(0,0),1.6),cv2.HOUGH_GRADIENT,1,36,param1=110,param2=17,minRadius=17,maxRadius=32)[0];cs=[c for c in cs if c[2]<c[0]<384-c[2] and c[2]<c[1]<303-c[2]];cs.sort(key=lambda c:-c[2]*(1+im[int(c[1]),int(c[0])]/400));print(len(cs),'coins');k=0
    for cx,cy,r in cs[:9]:
        r*=.97;S=420;M=np.float32([[S/2/r*.98,0,S/2-cx*S/2/r*.98],[0,S/2/r*.98,S/2-cy*S/2/r*.98]]);p=cv2.warpAffine(im,M,(S,S),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE).astype(np.float32)/255
        yy,xx=np.mgrid[0:S,0:S];an=np.arctan2(yy-S/2,xx-S/2);rad=S*.485*(1+.012*np.sin(an*3+k)+.008*np.sin(an*7+k*2));a=cv2.GaussianBlur((np.hypot(xx-S/2,yy-S/2)<rad).astype(np.float32),(0,0),1.6)
        v=p[a>.5];p=np.clip((p-np.percentile(v,3))/(np.percentile(v,98)-np.percentile(v,3)),0,1);det=p-blur(p,9);Z=blur(p,2.2)*46+np.clip(cv2.distanceTransform((a>.5).astype(np.uint8),cv2.DIST_L2,5),0,14)*2.2
        g=tone(.5*p+.62*shade(Z,(-.6,-.55,.55),.4,18,.05,10,.02)+det*.7,1.35,-.08);save(f'archive/old-coin-{k}',g.astype(np.float32),a.astype(np.float32),grain=.08);k+=1
def grain():
    S=512;n=R.standard_normal((S,S)).astype(np.float32);f=np.fft.fft2(n);fy=np.fft.fftfreq(S)[:,None];fx=np.fft.fftfreq(S)[None];lo=np.real(np.fft.ifft2(f*np.exp(-(fx**2+fy**2)*2500)));lo/=lo.std();n=.75*n+.55*lo;a=np.clip(np.abs(n)*34,0,150);o=np.dstack([np.where(n>0,255,0)]*3+[a*.55]).astype(np.uint8);cv2.imwrite('elements/grain.png',o)
if __name__=='__main__':
    head();cloth('flag',760,1300,[.52,.46,.40,.36,.33],[.02,.17,.25,.30,.33],.0,1.55,RED);cloth('ribbon',520,1700,[.42,.62,.46,.6,.4],[.13,.14,.12,.1,.05],.3,3.1,RED)
    lathe('king',KING,1500,900,cross);lathe('pawn',PAWN,900,640);mountain();eye();coins();grain()
