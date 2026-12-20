from PIL import Image,ImageDraw,ImageFont,ImageFilter
import numpy as np, math, subprocess as sp, wave, sys, os, re, functools
from pathlib import Path
os.chdir(Path(__file__).parent)
d=Path('work'); brand=Path('../../local-ui/brand/assets')
W,H=1920,1080
fps=24
gold='#F4C065'; teal='#77DCCD'; white='#FBFAF3'; ink='#092E38'; dim='#BBD6D6'; paper='#FAF8F0'
@functools.lru_cache(None)
def font(size,style='a'):
 f={'a':'Arial','b':'Arial Bold','s':'Georgia','i':'Georgia Italic','g':'Georgia Bold','m':'Courier New Bold'}[style]
 return ImageFont.truetype('/System/Library/Fonts/Supplemental/'+f+'.ttf',size)
def label(im,x,y,s,z,c=ink,style='a',anchor='lm',limit=2000):
 while font(z,style).getlength(s)>limit:z-=1
 ImageDraw.Draw(im).text((x,y),s,c,font(z,style),anchor=anchor)
def rect(im,x,y,w,h,col,r=18,edge=None,width=2):
 ImageDraw.Draw(im).rounded_rectangle((x,y,x+w-1,y+h-1),radius=r,fill=col,outline=edge,width=width)
def asset(f,w):
 a=Image.open(f).convert('RGBA');return a.resize((w,round(a.height*w/a.width)),Image.Resampling.LANCZOS)
def paste(im,p,x,y):im.paste(p,(int(x),int(y)),p if p.mode=='RGBA' else None)
def blank(w,h):return Image.new('RGBA',(w,h))
def shadow(p):
 a=blank(p.width+96,p.height+96);a.paste((0,10,16,135),(48,60,48+p.width,60+p.height),p.getchannel('A'));a=a.filter(ImageFilter.GaussianBlur(19));paste(a,p,48,42);return a
def bg():
 y,x=np.mgrid[0:270,0:480]
 v=np.exp(-((x-362)**2+(y-118)**2)/17000)
 u=np.exp(-((x-76)**2+(y-238)**2)/14000)
 rgb=np.array([4,22,32])+v[:,:,None]*[8,62,65]+u[:,:,None]*[4,25,31]
 a=Image.fromarray(rgb.astype('uint8')).resize((W,H))
 noise=np.random.default_rng(30).normal(0,1.05,(H,W,1))
 return Image.fromarray((np.array(a)+noise).clip(0,255).astype('uint8'))
base=bg();icon=asset(brand/'app-icon-512.png',78)
paste(base,icon,95,59);label(base,193,99,'AcadEng',44,white,'b')
chapters=['Welcome','Install','Set up','Syllabus','Structure','Materials','Publish','Courseware']
scenes=[
(0,'A C A D E N G   /   D E S K T O P','Your first|course','A guided walkthrough for Mac and Windows','Dr. Auqib Hamid Lone'),
(0,'C S 5 0 2   /   C O U R S E   P R E V I E W','Operating|Systems','One syllabus, a teaching schedule and a first lecture pack.','Slides  +  notes'),
(1,'0 1   /   D O W N L O A D','Choose your|installer','Open Download Beta on the AcadEng website.','Mac or Windows'),
(1,'M A C   /   C H I P   T Y P E','Which Mac|do I have?','Apple menu  ›  About This Mac','Look for Chip or Processor'),
(1,'M A C   /   I N S T A L L','Drag to|Applications','Open the .dmg file, then drag AcadEng into the Applications folder.','Launch from Applications'),
(1,'W I N D O W S   /   I N S T A L L','Run the|installer','Use the 64-bit installer for Windows 10 or 11.','Launch from the Start menu'),
(2,'F I R S T   L A U N C H','Choose a|workspace','Pick a folder you can easily find and back up.','File  ›  Open Workspace…'),
(2,'S E T U P   /   T O O L S','Prepare your|tools','Install the PDF compiler and one supported AI runner.','Install   ›   Re-check'),
(2,'S E T U P   /   A I','Connect your|AI tool','Sign in with your provider. Check what data it receives and how usage is billed.','Choose the agent and model'),
(3,'S T U D I O   /   1   O F   4','Add your|syllabus','Choose New, then upload a file or paste your course outline.','PDF   /   DOCX   /   MD   /   TXT'),
(3,'S T U D I O   /   1   O F   4','Check the|course details','Review the parsed topics and choose an unused course code.','Create new course'),
(4,'S T U D I O   /   2   O F   4','Allocate your|lectures','For this example, we’ll teach four units over 24 sessions.','Adjust each count with − or +'),
(4,'S T U D I O   /   2   O F   4','Review the|schedule','Check the sequence, readings and workload before building the first pack.','Next: build materials'),
(5,'S T U D I O   /   3   O F   4','Select a|lecture','How does a program become a running process?','CS502   /   Lecture 05'),
(5,'S T U D I O   /   3   O F   4','Build the|lecture pack','Start with two materials. Let the AI prepare a plan before it writes.','Build lecture pack'),
(5,'L I B R A R Y   /   C S 5 0 2','Preview the|results','Open the Library to inspect the generated PDFs and their source files.','Lecture 05   /   Slides and notes'),
(5,'R E V I E W   /   C S 5 0 2','Check, then|repeat','Verify the examples and references. Select the next lecture and build its pack.','One lecture at a time'),
(6,'S T U D I O   /   4   O F   4','Review before|publishing','Check the scores, choose your lecture and inspect the student file list.','Keep answer keys private'),
(6,'P U B L I S H   /   L O C A L','Publish your|student files','Check the release folder before sharing it online.','Publish student files to docs/'),
(7,'C O U R S E W A R E   /   P R O F I L E','Build your|homepage','Choose a CV you’re happy to share. A copy is linked on your website.','Settings   ›   Instructor'),
(7,'C O U R S E W A R E   /   G O   L I V E','Share your|course hub','Connect a repository, then review the entire docs/ folder before publishing.','Settings   ›   GitHub Pages'),
*[(7,'','','','')]*5,
(7,'C O U R S E W A R E   /   S H A R E','One link for|your class','Open your site in a private window and test the downloads before sharing.','Scan to visit my June 22 calendar')]
def wrap(s,z,w):
 lines=['']
 for word in s.split():
  t=(lines[-1]+' '+word).strip()
  if font(z).getlength(t)>w:lines.append(word)
  else:lines[-1]=t
 return lines
def card(title,entries,foot='',hot=-1):
 a=blank(866,608);rect(a,0,0,866,608,paper,34)
 label(a,52,66,title,42,ink,'s',limit=760)
 ImageDraw.Draw(a).line((52,122,814,122),'#CEDAD7',2)
 n=len(entries);rh=(365 if foot else 435)//n
 for j,(name,value) in enumerate(entries):
  yy=143+rh*j;b=j==hot
  rect(a,38,yy,790,rh-12,'#0C515C' if b else '#E8EFEB',16)
  label(a,64,yy+(rh-12)//2,name,32,white if b else ink,'b',limit=472)
  label(a,795,yy+(rh-12)//2,value,31,gold if b else '#146365','b','rm',244)
 if foot:
  rect(a,40,517,786,65,ink,15);label(a,433,550,foot,30,white,'b','mm',740)
 return a
def crop(t,b,w):
 a=Image.open(d/f's{t}.png').crop(b);a=a.resize((w,int(w*a.height/a.width)),Image.Resampling.LANCZOS)
 mask=Image.new('L',a.size);rect(mask,0,0,*a.size,255,22);a.putalpha(mask);return a
def doc(which):
 if which=='notes':
  a=Image.open(d/'notes.png').crop((65,80,973,785))
 else:a=Image.open(d/'slide.png')
 w=858;a=a.resize((w,round(w*a.height/a.width)),Image.Resampling.LANCZOS).convert('RGBA')
 return a
def panel(i):
 if i==1:return asset(brand/'app-icon-512.png',440)
 if i==2:return doc('slide')
 if i==3:return crop(87,(54,78,1230,493),930)
 if i==4:return card('About This Mac',[('Chip   •   Apple M series','Apple Silicon'),('Processor   •   Intel','Intel Mac')],'macOS 12 or later   /   .dmg')
 if i==5:
  a=blank(860,514);rect(a,0,0,860,514,paper,35);label(a,430,65,'AcadEng',39,ink,'b','mm')
  paste(a,asset(brand/'app-icon-512.png',186),88,160)
  rect(a,575,173,100,48,'#1470A1',13);rect(a,575,193,195,142,'#298DB6',15);rect(a,575,208,195,127,'#56BCE6',15)
  label(a,180,400,'AcadEng',32,ink,'b','mm');label(a,674,400,'Applications',32,ink,'b','mm')
  return a
 if i==6:return card('AcadEng Setup 1.0.0.exe',[('01    Choose folder','Browse…'),('02    Run setup','Install'),('03    Close setup','Finish')],'Start menu   ›   AcadEng',1)
 if i==7:return card('Documents  /  AcademicEngine',[('syllabi','Course outlines'),('Slides','Lecture decks'),('Notes','Reading material'),('Courses','Course folders')])
 if i==8:return card('First-run setup',[('PDF compiler','XeLaTeX'),('AI runner','Codex'),('Other choices','Claude Code  /  OpenCode')],'Re-check',1)
 if i==9:return card('Agent & model',[('Agent','Codex'),('Account','Sign in'),('Model','Provider default')],'Review provider usage limits',0)
 if i==10:
  a=blank(860,570);rect(a,0,0,860,570,paper,30)
  paste(a,crop(16,(343,289,873,452),800),30,24)
  rect(a,36,302,788,216,'#E4EFED',22,'#459C96',3)
  label(a,430,370,'Drop your syllabus here',41,ink,'b','mm');label(a,430,456,'Upload file     /     Paste text',31,'#206161','b','mm')
  return a
 if i==11:return card('New course',[('Course code','CS502'),('Course title','Operating Systems'),('Parsed units','4')],'Create new course CS502 in its own folder')
 if i==12:return card('Lectures per unit',[('I      Processes','−       9       +'),('II     Concurrency','−       5       +'),('III    Memory','−       5       +'),('IV    File systems','−       5       +')],'Structure my course with AI',0)
 if i==13:return card('CS502    /    Schedule',[('01    Introduction to OS','Unit I'),('02    System protection','Unit I'),('03    System calls','Unit I'),('04    System structures','Unit I')],'Next: build materials')
 if i==14:return card('Unit I    /    Processes',[('04    System structures','Lecture'),('05    Process concept & PCB','Selected'),('06    Process states','Lecture'),('07    Process operations','Lecture')],hot=1)
 if i==15:return card('Lecture 05    /    Materials',[('Slides','Selected'),('Lecture Notes','Selected'),('Research & plan first','Enabled')],'Build lecture pack',2)
 if i==16:return asset(d/'page10.png',870)
 if i==17:return asset(d/'page7.png',870)
 if i==19:return card('Publish locally',[('Scope','Lecture 05'),('Student files','Slides  +  notes'),('Private files','Answer keys')],'Publish Lecture 05 to docs/')
 if i==20:return card('Instructor homepage',[('01    Upload a public CV','PDF or DOCX'),('02    Review details','Profile'),('03    Preview locally','docs/index.html')],hot=0)
 if i==21:return card('GitHub Pages',[('Repository','owner / repo'),('Review files','docs/'),('Destination','Public website')],'Build hub & publish to GitHub Pages')
 if i==27:
  from website import qr
  return qr()
 if i==18:return crop(75,(345,115,874,557),780)
def ease(t):return 1-(1-max(0,min(1,t)))**4
def prepare(i):
 if 22<=i<=26:
  from website import init_site
  return init_site(i)
 ch,k,title,body,action=scenes[i-1]
 b=base.copy()
 label(b,1810,99,'FACULTY GUIDE     /     '+str(i).zfill(2)+'   —   27',26,dim,'b','rm')
 ImageDraw.Draw(b).line((104,165,1816,165),'#36515A',2)
 txt=blank(815,690)
 label(txt,5,44,k,26,gold,'b')
 for j,s in enumerate(title.split('|')):label(txt,0,160+j*117,s,109,white if j==0 else teal,'s' if j==0 else 'i',limit=782)
 for j,s in enumerate(wrap(body,39,759)):label(txt,5,406+j*53,s,39,dim)
 rect(txt,5,587,6,42,gold,3);label(txt,32,608,action,34,white,'b',limit=745)
 for j,c in enumerate(chapters):
  x=108+j*216
  label(b,x,982,c,29,gold if j==ch else white if j<ch else '#92B2BA','b')
  rect(b,x,928,193,5,'#407C80' if j<ch else '#29434D',2)
 p=shadow(panel(i));q=shadow(doc('notes')) if i==16 else None
 return b,txt,p,q,ch
def frame(i,data,t,dur):
 if 22<=i<=26:
  from website import siteframe
  return siteframe(i,data,t,dur)
 b,txt,p,q,ch=data;f=b.copy();dr=ImageDraw.Draw(f)
 r=t/dur;tt=t+i*6
 # Elliptical paths and orbiting points around the chapter illustration.
 for j in range(7):
  pts=[]
  for k in range(145):
   a=k*math.pi/72
   x=(607-j*18)*math.cos(a);y=(288+j*20)*math.sin(a)
   angle=0.35*math.sin(tt*.22+j*.24)
   pts.append((1370+x*math.cos(angle)-y*math.sin(angle),548+y*math.cos(angle)+x*math.sin(angle)))
  dr.line(pts,fill='#1C5057' if j%2 else '#165059',width=1)
  x,y=pts[int((tt*3+j*23)%144)];dr.ellipse((x-4,y-4,x+4,y+4),gold if j%3==0 else teal)
 paste(f,txt,106,225+int(75*(1-ease(t/.65))))
 if q and r>.53:p=q
 x=1370-p.width//2; y=548-p.height//2+int(6*math.sin(t*1.3))
 if i==27:y=548-p.height//2
 y+=int(220*(1-ease((t-.05)/.82)))
 if q and r>.53:y+=int(60*(1-ease((r-.53)*12)))
 paste(f,p,x,y)
 if i==5:
  xx=x+360+int(136*ease((r-.22)*2.3));yy=y+294
  dr.line((x+350,yy,xx+72,yy),fill='#126573',width=10)
  dr.polygon([(xx+61,yy-24),(xx+93,yy),(xx+61,yy+24)],'#126573')
 if i in [2,3,16,17] and .25<r<.94:
  # Expand the real download and lecture images for reading.
  mix=min(ease((r-.25)/.18),ease((.94-r)/.16))
  if i==16:mix=min(mix,ease(abs(r-.53)/.06))
  cover=b.copy()
  big=p.resize((int(p.width*(1.21 if q and r>.53 else 1.51)),int(p.height*(1.21 if q and r>.53 else 1.51))),Image.Resampling.BILINEAR)
  paste(cover,big,(W-big.width)//2,(H-big.height)//2)
  f=Image.blend(f,cover,mix);dr=ImageDraw.Draw(f)
 if i in [6,8,10,11,12,13,14,15] and r>.39:
  tx,ty={6:(770,370),8:(770,367),10:(625,482),11:(762,574),12:(772,579),13:(737,574),14:(760,354),15:(713,574)}[i]
  a=ease((r-.39)/.26);xx=x+tx+round(112*(1-a));yy=y+ty+round(83*(1-a))
  if .65<r<.76:
   rr=round(16+46*(r-.65)/.11);dr.ellipse((xx-rr,yy-rr,xx+rr,yy+rr),outline='#EAA83B',width=5)
  dr.polygon([(xx,yy),(xx+7,49+yy),(xx+20,yy+36),(xx+33,yy+58),(xx+45,yy+51),(xx+31,yy+30),(xx+50,yy+27)],gold,outline=ink,width=3)
 x=108+216*ch;group=[j+1 for j,s in enumerate(scenes) if s[0]==ch]
 dr.line((x,930,x+int(193*(group.index(i)+r)/len(group)),930),gold,width=6)
 return f
if __name__=='__main__':
 contact=Image.new('RGB',(1440,7*270))
 for i in range(1,20):
  a=frame(i,prepare(i),5,7)
  contact.paste(a.resize((480,270)),((i-1)%3*480,(i-1)//3*270))
  if i==1:a.save('AcadEng-Cover.jpg',quality=96)
 contact.save(d/'contact.jpg',quality=92)
