from film import *
contact=Image.new('RGB',(1560,1758))
for i in range(19,28):
 a=prepare(i)
 for j,t in enumerate([1,6]):
  pic=frame(i,a,t,8)
  n=(i-19)*2+j;contact.paste(pic.resize((520,293)),(n%3*520,n//3*293))
  if i==27 and j:pic.save(d/'code.png')
contact.save(d/'webframes.jpg',quality=93)
