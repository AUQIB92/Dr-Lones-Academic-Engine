from film import *
import textwrap
rate=24000
def read(i):
 with wave.open(str(d/f'{i}.wav')) as a:
  assert a.getnchannels()==1 and a.getframerate()==rate and a.getsampwidth()==2
  x=np.frombuffer(a.readframes(a.getnframes()),'<i2').astype('float32')/32768
  return x*.107/max(.02,np.sqrt(np.mean(x*x)))
lines=Path('narration.txt').read_text().strip().replace('Acad Eng','AcadEng').replace('Doctor Lone','Dr. Lone').replace('Zee LaTeX','XeLaTeX').replace('C S five zero two','CS502').replace('Recheck','Re-check').splitlines()
lines=lines[:18]+Path('courseware.txt').read_text().replace('C V','CV').replace('C S four oh one','CS401').splitlines()
tracks=[read(i) for i in [*range(1,19),*range(20,29)]]
counts=[math.ceil(len(x)/1000)+(26 if i==0 else 55 if i==26 else 17) for i,x in enumerate(tracks)]
starts=np.cumsum([0]+counts)
total=starts[-1]/fps
def stamp(t):
 ms=round(t*1000);return f'00:{ms//60000:02}:{ms//1000%60:02},{ms%1000:03}'
def sound():
 voices=np.zeros(starts[-1]*1000,'float32')
 music=np.zeros((len(voices),2),'float32')
 caps=[]
 for i,x in enumerate(tracks):
  at=starts[i]*1000+(17000 if i==0 else 7800)
  voices[at:at+len(x)]=x
  # Match sentence breaks to nearby pauses in the generated take.
  phrases=re.split(r'(?<=[.?!]) (?=[A-Z])',lines[i].replace('Dr. Lone','Dr.\u00a0Lone'))
  phrases=[s.replace('\u00a0',' ') for s in phrases]
  parts=[]
  for s in phrases:
   if len(s)>82:
    idx=min([m.start() for m in re.finditer(' ',s)],key=lambda k:abs(k-len(s)/2)-(12 if s[k-1]==',' else 0))
    parts.extend([s[:idx],s[idx+1:]])
   else: parts.append(s)
  start=0
  for n,s in enumerate(parts):
   end=len(x)
   if n<len(parts)-1:
    est=round(len(x)*sum(len(p) for p in parts[:n+1])/sum(map(len,parts)))
    candidates=range(max(start+18000,est-17000),min(est+17000,len(x)-19000),240)
    end=min(candidates,key=lambda k:np.mean(x[k-1200:k+1200]**2)**.5+.0000006*abs(est-k),default=est)
   caps.append(f'{len(caps)+1}\n{stamp((at+start)/rate)} --> {stamp((at+end)/rate)}\n'+textwrap.fill(s,width=43,break_long_words=False)+'\n')
   start=end
 Path('AcadEng-Courseware.srt').write_text('\n'.join(caps))
 def note(at,n,dur,gain,pan,decay=1.5,attack=.035):
  k=int(at*rate);y=music[k:k+int(rate*dur)]
  t=np.arange(len(y))/rate
  a=2*np.pi*440*2**((n-69)/12)*t
  e=(1-np.exp(-t/attack))*np.exp(-decay*t)*np.clip((dur-t)*4,0,1)
  w=(np.sin(a)+.29*np.sin(a*1.002)+.13*np.sin(2*a)+.04*np.sin(3*a))*e*gain
  y[:,0]+=w*(1-pan);y[:,1]+=w*pan
 chords=[[38,50,57,61,64,66],[33,45,52,59,61,64],[35,47,54,57,62,66],[31,43,50,57,59,62]]
 for j,at in enumerate(np.arange(0,total,3.2)):
  c=chords[j%4]
  for z,n in enumerate(c):note(at+z*.04,n,4.6,.012 if z<2 else .007,.28+(z%3)*.22,.44,.5)
  for z,v in enumerate([2,4,3,5] if j%2==0 else [4,2,5,3]):
   note(at+z*.8,c[v]+12,2.6,.016 if z==0 else .009,.27+.43*(z%2),1.9)
 for a in [0,2,6,9,11,13,17,19,21,25,26]:
  for l,n in enumerate([74,81,85]):note(starts[a]/fps+.14*l,n,2.2,.022,.36+.13*l,2.3)
 music[-rate*2:]*=np.linspace(1,0,rate*2)[:,None]
 def save(n,x):
  with wave.open(str(d/n),'wb') as f:
   f.setnchannels(1 if x.ndim==1 else 2);f.setsampwidth(2);f.setframerate(rate);f.writeframes((np.clip(x,-.99,.99)*32767).astype('<i2').tobytes())
 save('voice.wav',voices);save('score.wav',music)
 meta=';FFMETADATA1\ntitle=AcadEng | Install, build and share your first course\nartist=Dr. Auqib Hamid Lone\n'
 sections={0:'Your first course',2:'Download AcadEng',3:'Install on Mac',5:'Install on Windows',6:'Workspace and AI setup',9:'Import your syllabus',11:'Structure the course',13:'Build a lecture pack',15:'Preview slides and notes',17:'Publish student files',19:'Build your instructor website',21:'My courseware website',23:'CS502 student materials',25:'CS401 calendar and sharing'}
 times=[]
 for i,j in zip(sections,list(sections)[1:]+[27]):
  times.append(stamp(starts[i]/fps)[3:8]+'  '+sections[i])
  meta+=f'[CHAPTER]\nTIMEBASE=1/1000\nSTART={round(starts[i]/fps*1000)}\nEND={round(starts[j]/fps*1000)}\ntitle={sections[i]}\n'
 (d/'meta.txt').write_text(meta);Path('Courseware-Chapters.txt').write_text('\n'.join(times)+'\n')
def film():
 p=sp.Popen(['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r','24','-i','-','-vf','scale=out_color_matrix=bt709,format=yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-c:v','libx264','-preset','veryfast','-crf','16','-threads','6','work/picture.mp4'],stdin=sp.PIPE)
 prev=Image.new('RGB',(W,H),'#041620')
 for i,count in enumerate(counts,1):
  data=prepare(i)
  print('Scene',i,flush=True)
  for j in range(count):
   pic=frame(i,data,j/fps,count/fps)
   if j<10:pic=Image.blend(prev,pic,ease(j/10))
   if i==27 and j>count-24:pic=Image.blend(pic,Image.new('RGB',(W,H),'#041620'),(j-count+24)/23)
   p.stdin.write(pic.tobytes())
  prev=pic
 p.stdin.close();assert p.wait()==0
def mux():
 sp.run(['ffmpeg','-y','-loglevel','error','-i','work/picture.mp4','-i','work/voice.wav','-i','work/score.wav','-i','AcadEng-Courseware.srt','-i','work/meta.txt','-filter_complex','[1:a]highpass=f=75,afftdn=nr=9:nf=-42,acompressor=threshold=0.16:ratio=2.5:attack=12:release=130:makeup=1.35,pan=stereo|c0=c0|c1=c0[v];[v][2:a]amix=inputs=2:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=8[a]','-map','0:v','-map','[a]','-map','3:s','-map_metadata','4','-map_chapters','4','-c:v','copy','-c:a','aac','-ar','48000','-b:a','192k','-c:s','mov_text','-metadata:s:s:0','language=eng','-metadata:s:a:0','language=eng','-movie_timescale','1000','-movflags','+faststart','AcadEng-Courseware.mp4'],check=True)
if __name__=='__main__':
 print('Seconds',total,flush=True)
 if 'mux' not in sys.argv:sound();film()
 mux()
