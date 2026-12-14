"""Prevent cross-stage demands and accidental removal of material source evidence."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from factory.prompts import build_prompt, policy, BOUNDARIES
from factory.codex import execute, TASKS
from factory.contracts import Audit, digest
from factory.files import atomic_json


class AgentPromptTests(unittest.TestCase):
    def setUp(self):
        self.claim = {'spec':{'kind':'audit','focus':'Observe source','model':'fixture','effort':'high'},
            'payload':{'donor_url':'https://youtu.be/08lDzkR6UrA','own_cta':'Наш CTA',
                       'notes':'Source transition occurs at frame 92'},
            'manifest':{'profile':{'id':'donor-adaptation','version':'3.0.0',
                'editing':{'modes':['A','V','S']},'editorial_style':{'keep':['energy']},
                'voice':{'speed':1.0,'retime':False,'voice_id':'unused-provider-id'},
                'production':{'accepted_replays':{'old':{'file':'unrelated-old-file'}}}}},
            'account_home':'/unused','route':'primary','token':'fixture'}
        self.inputs = {'inspect':{'duration':19.054,'contact_sheets':[], 'source_sha256':'source-sha'},
            'questions':['unreadable label'], 'completed_reviews':[{'frame_ids':[92], 'findings':'white post'}]}

    def test_all_roles_have_distinct_scope_and_no_catalog(self):
        before = copy.deepcopy(self.claim)
        for role in BOUNDARIES:
            claim = copy.deepcopy(self.claim); claim['spec']['prompt_role']=role
            prompt, binding=build_prompt(claim,self.inputs,'Bounded task')
            self.assertEqual(binding['role'],role)
            self.assertNotIn('unrelated-old-file',prompt)
            self.assertNotIn('unused-provider-id',prompt)
            self.assertIn('source-sha',prompt)
            self.assertIn('white post',prompt)
        self.assertEqual(self.claim,before)

    def test_source_observer_has_no_edit_policy_but_keeps_source_note(self):
        self.claim['spec']['prompt_role']='direction_observe'
        prompt,_=build_prompt(self.claim,self.inputs,'Observe every attached image')
        self.assertNotIn('Our layouts:',prompt)
        self.assertNotIn('close, lively',prompt)
        self.assertNotIn('Наш CTA',prompt)
        self.assertIn('frame 92',prompt)
        self.assertNotIn('READY_FOR_PRODUCTION_REVIEW',prompt)

    def test_script_keeps_style_cta_without_edit_policy(self):
        self.claim['spec']['kind']='script'
        prompt,_=build_prompt(self.claim,self.inputs,TASKS['script'])
        self.assertIn('Наш CTA',prompt)
        self.assertIn('editorial_style',prompt)
        self.assertNotIn('Our layouts:',prompt)

    def test_unknown_role_fails_closed(self):
        self.claim['spec']['kind']='not-a-role'
        with self.assertRaises(ValueError): build_prompt(self.claim,self.inputs,'task')

    def test_dictionary_insertion_order_does_not_change_prompt_or_cache_binding(self):
        a,bind_a=build_prompt(self.claim,self.inputs,'task')
        changed=copy.deepcopy(self.claim)
        changed['payload']=dict(reversed(list(changed['payload'].items())))
        changed['manifest']['profile']=dict(reversed(list(changed['manifest']['profile'].items())))
        b,bind_b=build_prompt(changed,dict(reversed(list(self.inputs.items()))),'task')
        self.assertEqual(a,b)
        self.assertEqual(bind_a,bind_b)

    def test_exact_revision_context_and_evidence_survive(self):
        self.claim['spec'].update(prompt_role='direction_resolve',revision_context=[{'instruction':'Preserve frame 92'}])
        prompt,_=build_prompt(self.claim,self.inputs,'Resolve source questions')
        data=json.loads(prompt.split('INPUT JSON:\n')[1])
        self.assertEqual(data['dependencies'],self.inputs)
        self.assertIn('Preserve frame 92',prompt)
        self.assertNotIn('Our layouts:',prompt)

    def test_live_execute_uses_scope_and_records_actual_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            def run(cmd,cwd,*args,**kwargs):
                prompt=kwargs['stdin']; self.assertIn('Observe the original source only',prompt)
                self.assertNotIn('Our layouts:',prompt)
                atomic_json(cwd/'role.json',{'scope':'original_donor_observation','summary':'post',
                    'observations':[{'start':0,'end':1,'description':'post','donor_layout':'full',
                                     'reusable_visual':'post','risk':'sampled'}],'uncertainties':[]})
                return 0,'',''
            with patch('factory.codex.run',run):
                out,_=execute(self.claim,folder,folder,self.inputs,threading.Event())
            binding=json.loads((folder/'prompt-binding.json').read_text())
            self.assertEqual(binding,out['prompt_binding'])
            self.assertEqual(binding['sha256'],digest((folder/'prompt.txt').read_text()))

    def test_review_boundaries_keep_current_defects_and_future_checks_separate(self):
        self.assertIn('downstream_checks',policy('editorial'))
        self.assertIn('Future avatar, speech, captions and encoding are not blockers',policy('visual_review'))
        self.assertIn('full-size original/output pairs',policy('critic_visual'))
        self.assertIn('Never retry a negative reviewer',policy('repair_agent'))

    def test_script_cannot_pass_without_speech_to_source_links(self):
        from factory.contracts import validate_result
        script={'rationale':'fixture','changes_from_donor':[],'uncertainties':[],
            'beats':[{'id':str(i),'source_start':i,'source_end':i+1,'spoken_text':'Текст',
                      'visual_action':'Исходный ведущий','purpose':'Пояснение'} for i in range(3)]}
        validate_result('script',script,3)
        for empty in ['', '   ']:
            bad=copy.deepcopy(script);bad['beats'][1]['visual_action']=empty
            with self.assertRaises(ValueError):validate_result('script',bad,3)

    def test_only_new_caption_revisions_use_medium(self):
        from factory.revisions import revision_graph
        for note,expected in [(None,'high'),({'kind':'visual'},'high'),({'kind':'captions'},'medium')]:
            graph=revision_graph(note)
            self.assertEqual(next(n for n in graph if n['key']=='revision_plan')['effort'],expected)
            self.assertTrue(all(n['effort']=='high' for n in graph if n['kind']=='encoded_critic'))

    def test_adapter_medium_keeps_independent_editor_and_director_high(self):
        from factory.graph import workflow
        graph={n['key']:n for n in workflow()}
        self.assertEqual(graph['script']['effort'],'medium')
        for key in ['audit','direction','editorial']:
            self.assertEqual(graph[key]['effort'],'high')


if __name__=='__main__':unittest.main()
