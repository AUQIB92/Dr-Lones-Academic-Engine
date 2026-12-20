import json, math
from film import *
# Coordinates are in a 680 x 425 reference space, with 2160 x 1350 source captures.
views={
22:('home','Instructor homepage','Explore my courses',(340,196,653),(340,211,556),(307,311)),
23:('courses','Course catalogue','Open course hub',(340,180,636),(507,221,413),(480,286)),
24:('os','CS502    /    Operating Systems','24 lectures published',(340,196,674),(340,194,524),(288,254)),
25:('lecture','Lecture 05    /    Process concept','Slides, notes and practice',(340,220,620),(343,226,520),(415,194)),
26:('calendar','Course calendar    /    CS401','Monday, June 22, 2026',(340,229,680),(511,248,361),(499,286))}
def init_site(i):
 n,t,desc,_,_,_=views[i]
 b=base.copy()
 label(b,960,98,t,43,white,'s','mm')
 label(b,1810,98,'MY COURSEWARE    /    '+str(i-21)+' OF 5',23,gold,'b','rm')
 label(b,104,990,'auqib92.github.io/Dr-Lones-Academic-Engine/',32,dim,'a')
 label(b,1816,990,desc,34,gold,'b','rm')
 rect(b,96,167,1728,750,'#277276',4)
 return b,Image.open(d/(n+'.jpg')).convert('RGB')
def siteframe(i,data,t,dur):
 b,p=data;f=b.copy()
 _,_,_,start,end,target=views[i]
 r=t/dur;v=min(1,max(0,(r-.22)/.42));v=v*v*(3-2*v)
 x,y,w=[a+(b-a)*v for a,b in zip(start,end)]
 h=w*740/1718
 left=max(0,min(680-w,x-w/2));top=max(0,min(425-h,y-h/2))
 region=tuple(q*p.width/680 for q in [left,top,left+w,top+h])
 f.paste(p.resize((1718,740),Image.Resampling.BILINEAR,box=region),(101,172))
 if r>.49:
  xx=101+(target[0]-left)*1718/w;yy=172+(target[1]-top)*1718/w
  u=ease((r-.49)/.26);xx+=120*(1-u);yy+=75*(1-u)
  dr=ImageDraw.Draw(f)
  if .74<r<.88:
   rr=16+(.14-abs(r-.81)*2)*230
   dr.ellipse((xx-rr,yy-rr,xx+rr,yy+rr),outline='#E99613',width=5)
  dr.polygon([(xx,yy),(xx+7,49+yy),(xx+20,yy+36),(xx+33,yy+58),(xx+45,yy+51),(xx+31,yy+30),(xx+50,yy+27)],gold,outline=ink,width=3)
 return f
def qr():
 m=json.loads((d/'code.json').read_text())
 a=blank(630,630);rect(a,0,0,630,630,'white',22)
 for y,row in enumerate(m):
  for x,black in enumerate(row):
   if black:rect(a,56+x*14,56+y*14,14,14,ink,0)
 return a
