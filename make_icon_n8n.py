import sys
from PIL import Image, ImageDraw
out = sys.argv[1]
S = 1024
def lerp(a,b,t): return tuple(int(a[i]+(b[i]-a[i])*t) for i in range(3))
c1, c2 = (251,146,60), (225,29,72)
grad = Image.new("RGB",(S,S)); px = grad.load()
for y in range(S):
    for x in range(S):
        px[x,y] = lerp(c1,c2,(x+y)/(2*S-2))
mask = Image.new("L",(S,S),0)
ImageDraw.Draw(mask).rounded_rectangle([0,0,S-1,S-1],radius=int(S*0.227),fill=255)
img = Image.new("RGBA",(S,S),(0,0,0,0)); img.paste(grad,(0,0),mask)
k = S/256
ov = Image.new("RGBA",(S,S),(0,0,0,0)); d = ImageDraw.Draw(ov)
W=(255,255,255,255)
def line(a,b,w=9):
    h=w/2
    d.rectangle([(min(a[0],b[0])-h)*k,(min(a[1],b[1])-h)*k,(max(a[0],b[0])+h)*k,(max(a[1],b[1])+h)*k],fill=W)
line((78,128),(118,128)); line((150,128),(166,128)); line((166,128),(166,78)); line((166,128),(166,178))
line((166,78),(180,78)); line((166,178),(180,178))
def sq(cx,cy,h,r=10,fill=W): d.rounded_rectangle([(cx-h)*k,(cy-h)*k,(cx+h)*k,(cy+h)*k],radius=r*k,fill=fill)
sq(58,128,24)
sq(134,128,18)
d.ellipse([180*k,58*k,224*k,102*k],fill=W)
d.polygon([(195*k,69*k),(195*k,91*k),(213*k,80*k)],fill=(225,29,72,255))
sq(202,178,22,8)
d.rectangle([194*k,170*k,210*k,186*k],fill=(244,63,94,255))
d.ellipse([50*k,120*k,66*k,136*k],fill=(251,113,60,255))
img = Image.alpha_composite(img, ov)
img.save(out.replace(".ico",".png"))
img.save(out, sizes=[(256,256),(128,128),(64,64),(48,48),(32,32),(16,16)])
