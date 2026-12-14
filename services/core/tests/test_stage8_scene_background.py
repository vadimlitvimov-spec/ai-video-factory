import unittest
from factory.media_background import scene_canvas, join_metrics, ink_scores, caption_ink, background_metrics, texture_plate


class SceneBackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            global np, cv2
            import numpy as np
            import cv2
        except ImportError:
            raise unittest.SkipTest('Run separately in the server media runtime')

    def test_source_picture_unchanged_without_extending_its_edge_pixels(self):
        for width,height in [(1080,650),(600,1000),(1080,860)]:
            picture=np.random.default_rng(7).integers(0,256,(height,width,3),dtype=np.uint8)
            for mode in ('S','V'):
                canvas,rect=scene_canvas(picture,mode);x,y,w,h=rect
                np.testing.assert_array_equal(canvas[y:y+h,x:x+w],cv2.resize(picture,(w,h),interpolation=cv2.INTER_LANCZOS4))
                self.assertTrue(np.all(canvas[y+h+10:]==canvas[-1,0]))

    def test_old_stretched_background_fails_broad_field_check(self):
        picture=np.empty((650,1080,3),np.uint8)
        for y in range(650):picture[y]=40+round(190*y/649)
        fixed,rect=scene_canvas(picture,'S');x,y,w,h=rect
        old=cv2.resize(picture[:,0:1],(1080,1920));old[y:y+h,x:x+w]=picture
        self.assertTrue(any(c['failed'] for c in join_metrics(old,rect)))
        self.assertFalse(background_metrics(fixed,rect,'S',[],0)[0]['failed'])
        self.assertTrue(background_metrics(old,rect,'S',[],0)[0]['failed'])

    def test_internal_card_boundary_is_not_a_compositing_join(self):
        picture=np.full((650,1080,3),230,np.uint8);picture[80:580,20:1060]=0
        fixed,rect=scene_canvas(picture,'S')
        self.assertFalse(any(c['failed'] for c in join_metrics(fixed,rect)))

    def test_graphic_edge_does_not_extrude_into_empty_background(self):
        picture=np.full((650,1080,3),210,np.uint8);picture[-1,200:800]=170
        fixed,rect=scene_canvas(picture,'S');x,y,w,h=rect
        self.assertTrue(np.all(fixed[y+h:]==210))

    def test_moving_graphic_cannot_animate_a_reviewed_texture(self):
        texture=np.random.default_rng(5).integers(220,241,(180,1080,3),dtype=np.uint8)
        background=texture_plate(texture);rect=[0,0,1080,848]
        a,_=scene_canvas(np.zeros((848,1080,3),np.uint8),'S',background=background,rect=rect)
        b,_=scene_canvas(np.full((848,1080,3),255,np.uint8),'S',background=background,rect=rect)
        np.testing.assert_array_equal(a[848:],b[848:])
        self.assertFalse(background_metrics(b,rect,'S',[],0,expected_image=background)[0]['failed'])
        b[860:1160,:]=110
        self.assertTrue(background_metrics(b,rect,'S',[],0,expected_image=background)[0]['failed'])

    def test_perfect_adjacent_join_does_not_excuse_long_vertical_streaks(self):
        picture=np.full((848,1080,3),120,np.uint8);picture[:,::2]=210
        old=cv2.copyMakeBorder(picture,0,1072,0,0,cv2.BORDER_REPLICATE)
        self.assertFalse(any(c['failed'] for c in join_metrics(old,[0,0,1080,848])))
        # Wide uneven columns, similar to the rejected video; no seam at y848.
        old[:,200:500]=40;old[:,700:1000]=220
        self.assertTrue(background_metrics(old,[0,0,1080,848],'S',[],0)[0]['failed'])

    def test_broad_encoded_color_jump_fails_independently_of_expected_pixels(self):
        fixed,rect=scene_canvas(np.full((650,1080,3),210,np.uint8),'S')
        x,y,w,h=rect;fixed[y+h:]=110
        self.assertTrue(any(c['failed'] and c['edge']=='bottom' for c in join_metrics(fixed,rect)))

    def test_ink_changes_with_actual_scene_tone(self):
        for gray,expected in [(32,'light'),(235,'dark')]:
            result=caption_ink([ink_scores(np.full((96,880,3),gray,np.uint8))])
            self.assertEqual(result['ink'],expected)
            self.assertFalse(result['outlined'])
            self.assertGreater(result['background_contrast_p10'],4.5)

    def test_mixed_background_uses_narrow_contrasting_outline(self):
        region=np.zeros((96,880,3),np.uint8);region[:,:440]=255
        result=caption_ink([ink_scores(region)])
        self.assertTrue(result['outlined'])

    def test_caption_choice_accounts_for_entire_duration(self):
        result=caption_ink([(10,1.8),(1.3,14)])
        self.assertEqual(result['ink'],'light');self.assertTrue(result['outlined'])
