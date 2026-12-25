import unittest
from PIL import Image, ImageDraw
from prompt2render.anatomy_fast import plan, poses, label, PROFILES

class Checks(unittest.TestCase):
    def test_all_templates(self):
        for kind in ['layers','light','flow','circuit']:
            for n in ([3] if kind in ['light','circuit'] else range(2,6)):
                board=dict(kind=kind, title='Lesson', parts=list('ABCDE')[:n],
                           cues=[dict(part=i+1, sentence=i+1, note='Read this example', closed=i>0,rgb=[255,255,0]) for i in range(n)])
                spans=plan(board,[dict(start=i) for i in range(n)],n*15,15)
                self.assertEqual(sum(1 for _ in poses(board, spans, PROFILES['fast'])), n*15)

    def test_invalid(self):
        for kind, note in [('circuit','Lamp on'),('light','Blue on')]:
            board=dict(kind=kind, parts=list('ABC'),cues=[dict(part=1,sentence=1,note=note,closed=False,rgb=[255,255,0])])
            with self.assertRaises(ValueError):
                plan(board,[dict(start=0)],60,30)

    def test_no_overlap(self):
        d=ImageDraw.Draw(Image.new('RGB',(2560,1440)))
        label(d,(80,60,200,80),'Label',30)
        for xy in [(85,60),(0,0),(85,640)]:
            with self.assertRaises(ValueError):
                label(d,(*xy,200,80),'Label',30)
