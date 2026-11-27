import unittest
from PIL import Image,ImageDraw
from white_box import candidates,dialog_candidates,StableBox,LiveTemplate,roi_bounds
from pathlib import Path
from tempfile import TemporaryDirectory


class WhiteBoxTests(unittest.TestCase):
    def setUp(self):
        self.dark=Image.new('RGB',(1000,700),(35,45,70))

    def test_center_white_box_at_thirty_percent(self):
        canvas=self.dark.copy()
        ImageDraw.Draw(canvas).rectangle((320,260,689,407),fill=(255,255,255))
        self.assertTrue(candidates(canvas,0.3))

    def test_all_white_and_sidebar_are_ignored(self):
        self.assertFalse(candidates(Image.new('RGB',(1000,700),'white')))
        canvas=self.dark.copy()
        ImageDraw.Draw(canvas).rectangle((0,200,370,350),fill='white')
        self.assertFalse(candidates(canvas))

    def test_blank_dark_is_ignored(self):
        self.assertFalse(candidates(self.dark))

    def test_lower_center_white_interface_is_ignored(self):
        canvas=Image.new('RGB',(1180,760),(35,45,70))
        ImageDraw.Draw(canvas).rectangle((430,415,760,540),fill='white')
        self.assertFalse(candidates(canvas))

    def test_center_scan_scales_with_viewport(self):
        for size in ((1180,760),(940,610),(1440,900)):
            width,height=size
            canvas=Image.new('RGB',size,(35,45,70))
            box=(round(width*.35),round(height*.40),
                 round(width*.65),round(height*.59))
            ImageDraw.Draw(canvas).rectangle(box,fill='white')
            self.assertTrue(candidates(canvas),size)
            x1,y1,x2,y2=roi_bounds(width,height)
            self.assertEqual((x2-x1,y2-y1),(round(width*.75)-round(width*.25),
                                           round(height*.75)-round(height*.25)))

    def test_template_reloads_and_changes_detection_mode(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'current.png'
            Image.new('RGB',(369,148),'white').save(path)
            t=LiveTemplate(path)
            self.assertTrue(t.reload())
            self.assertEqual(t.mode,'dialog')
            self.assertIsNone(t.find(self.dark))
            canvas=self.dark.copy()
            ImageDraw.Draw(canvas).rectangle((320,260,689,407),fill='white')
            self.assertIsNone(t.find(canvas))
            dialog=self.dark.copy()
            draw=ImageDraw.Draw(dialog)
            draw.rectangle((350,240,650,450),fill=(35,35,35),outline=(160,130,55),width=4)
            draw.rectangle((370,335,630,410),fill='white')
            self.assertIsNotNone(t.find(dialog))
            pattern=Image.new('RGB',(90,50),(180,180,180))
            draw=ImageDraw.Draw(pattern)
            draw.rectangle((5,5,75,35),fill=(30,30,30))
            draw.line((0,48,88,0),fill=(255,255,255),width=3)
            pattern.save(path)
            self.assertTrue(t.reload())
            self.assertEqual(t.mode,'pattern')
            self.assertIsNone(t.find(self.dark))
            canvas=self.dark.copy()
            canvas.paste(pattern,(450,310))
            self.assertIsNotNone(t.find(canvas))

    def test_dialog_detection_scales_and_rejects_plain_white(self):
        for width,height in ((940,610),(1180,760),(1440,900)):
            canvas=Image.new('RGB',(width,height),(70,100,50))
            draw=ImageDraw.Draw(canvas)
            draw.rectangle((round(width*.35),round(height*.36),
                            round(width*.65),round(height*.64)),
                           fill=(35,35,35),outline=(160,130,55),width=4)
            draw.rectangle((round(width*.37),round(height*.51),
                            round(width*.63),round(height*.61)),fill='white')
            self.assertTrue(dialog_candidates(canvas),(width,height))
            plain=Image.new('RGB',(width,height),(70,100,50))
            ImageDraw.Draw(plain).rectangle((round(width*.37),round(height*.51),
                                             round(width*.63),round(height*.61)),fill='white')
            self.assertFalse(dialog_candidates(plain),(width,height))

    def test_confirm_then_persist_and_reset_on_loss(self):
        box={'x':320,'y':260,'width':369,'height':148}
        t=StableBox()
        self.assertEqual(t.observe(box,0),[])
        self.assertEqual(t.observe(box,1),[])
        self.assertEqual(t.observe(box,2),['confirmed'])
        self.assertEqual(t.observe(box,30),['cleared']) # gap invalidates continuity
        self.assertEqual(t.observe(box,31),[])
        self.assertEqual(t.observe(box,32),['confirmed'])
        events=[]
        for second in range(33,61):events+=t.observe(box,second)
        self.assertEqual(events,['persistent'])
        self.assertEqual(t.observe(None,61),['cleared'])


if __name__=='__main__':unittest.main()
