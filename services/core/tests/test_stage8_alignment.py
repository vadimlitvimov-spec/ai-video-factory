import unittest
from factory.media_align import alignment_tokens,restore_display_words
from factory.media_pipeline import align_layout_cuts

class SpeechAlignmentTests(unittest.TestCase):
    def test_brand_proxy_preserves_original_display_words_and_timing(self):
        original,proxy=alignment_tokens('Higgsfield: Seedance, Kling, Nano Banana и API-ключ.')
        self.assertEqual(proxy,['хиггсфилд:','сидэнс,','клинг,','нано','банана','и','апи-ключ.'])
        self.assertEqual(alignment_tokens('API-ключ.', {'api': 'эй-пи-ай'}), (['API-ключ.'], ['эйпиай-ключ.']))
        rows=[{'word':w,'start':i*.3,'end':i*.3+.25,'score':.8} for i,w in enumerate(proxy)]
        out=restore_display_words({'word_segments':rows},original,proxy)
        self.assertEqual([w['word'] for w in out['word_segments']],original)
        self.assertEqual(out['word_segments'][1]['start'],.3)
        self.assertEqual(out['word_segments'][0]['timing_method'],'phonetic_proxy_forced_alignment')
    def test_unknown_pronunciation_or_missing_timing_is_explicit(self):
        with self.assertRaisesRegex(ValueError,'pronunciation alias'):alignment_tokens('NewBrand запущен')
        with self.assertRaisesRegex(ValueError,'interval'):
            restore_display_words({'word_segments':[{'word':'клод'}]},['Claude'],['клод'])
        with self.assertRaisesRegex(ValueError,'sequence'):
            restore_display_words({'word_segments':[]},['Claude'],['клод'])
    def test_picture_cut_moves_to_word_edge_without_retiming_voice(self):
        shots=[{'mode':m,'chapter':'b','source_start':i*2,'source_end':i*2+2,
                'start_frame':a,'end_frame':b,'start':a/30,'end':b/30,'duration':(b-a)/30}
               for i,(m,a,b) in enumerate([('A',0,45),('V',45,90)])]
        words=[{'word':'платишь','start':1.35,'end':1.6}]
        align_layout_cuts(shots,words)
        self.assertEqual(shots[0]['end_frame'],48)
        self.assertEqual(shots[1]['start_frame'],48)
        self.assertEqual(words[0]['end'],1.6)
        self.assertEqual(shots[-1]['end_frame'],90)
    def test_one_frame_source_transition_is_not_stretched(self):
        shots=[{'mode':m,'chapter':'b','source_start':a/30,'source_end':b/30,
                'start_frame':a,'end_frame':b} for m,a,b in [('V',0,1),('S',1,90)]]
        align_layout_cuts(shots,[{'start':0,'end':.3}])
        self.assertEqual(shots[0]['end_frame'],1)

if __name__=='__main__':unittest.main()
