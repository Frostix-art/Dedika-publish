import sys
from PIL import Image, ImageDraw
out = sys.argv[1]
S = 1024
def lerp(a,b,t): return tuple(int(a[i]+(b[i]-a[i])*t) for i in range(3))
c1, c2 = (124,58,237), (6,182,212)
grad = Image.new("RGB",(S,S))
px = grad.load()
for y in range(S):
    for x in range(S):
        px[x,y] = lerp(c1,c2,(x+y)/(2*S-2))
mask = Image.new("L",(S,S),0)
ImageDraw.Draw(mask).rounded_rectangle([0,0,S-1,S-1],radius=int(S*0.227),fill=255)
img = Image.new("RGBA",(S,S),(0,0,0,0))
img.paste(grad,(0,0),mask)
k = S/256
def P(pts): return [(x*k,y*k) for x,y in pts]
ov = Image.new("RGBA",(S,S),(0,0,0,0))
d = ImageDraw.Draw(ov)
d.polygon(P([(70,122),(206,58),(150,200),(120,150)]), fill=(255,255,255,255))
d.polygon(P([(120,150),(206,58),(128,134)]), fill=(196,181,253,255))
for (cx,cy,r) in [(86,170,11),(60,196,8),(40,218,5)]:
    d.ellipse([(cx-r)*k,(cy-r)*k,(cx+r)*k,(cy+r)*k], fill=(255,255,255,235))
img = Image.alpha_composite(img, ov)
img.save(out.replace(".ico",".png"))
img.save(out, sizes=[(256,256),(128,128),(64,64),(48,48),(32,32),(16,16)])
