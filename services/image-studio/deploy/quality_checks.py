"""Neutral quality checks on an already running GPU; no GPU lifecycle calls."""
import argparse
from pathlib import Path
from acceptance import Acceptance, PROMPT


class Quality(Acceptance):
    def quality(self):
        refs=self.state.get('photo_references',[])
        sources=['size_1_1','size_4_3','size_3_4','size_16_9','size_9_16','queue_landscape']
        for label in sources[len(refs):]:
            result=self.state['results'][self.state['jobs'][label]][0]
            response=self.client.get(self.args.base_url+result['url'])
            response.raise_for_status()
            mime={'PNG':'image/png','JPEG':'image/jpeg','WEBP':'image/webp'}[result['format']]
            ref=self.call('POST','/references',files={'file':(result['name'],response.content,mime)})
            refs.append({'id':ref['id'],'weight':1})
            self.state['photo_references']=refs
            self.save()
        assert len(refs)==6
        six=self.wait_job(self.submit('photo_six_refs',self.params('photo_six_refs',
            prompt=PROMPT,references=refs,reference_strength=.45,steps=32))['id'])
        self.verify_outputs(six)
        portrait=self.wait_job(self.submit('neutral_portrait',self.params('neutral_portrait',
            aspect='3:4',seed=791846,steps=32,prompt=(
                'Editorial photograph of a 35-year-old woman wearing a simple blue linen shirt, '
                'sitting by a window, head and shoulders portrait, relaxed natural expression, '
                'soft daylight, realistic unretouched skin pores, natural face proportions, '
                'detailed woven fabric, 85mm lens, no text.')))['id'])
        self.verify_outputs(portrait)
        return {'six_photo_references':six['id'],'portrait':portrait['id'],
                'six_reference_metrics':six['metrics']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',default='/var/lib/video-factory-images/runtime/acceptance-v2.json')
    args=parser.parse_args()
    args.base_url='http://127.0.0.1:8895'
    args.database='/var/lib/video-factory-images/images.sqlite3'
    args.phase='quality';args.timeout=600;args.poll=2
    runner=Quality(args)
    assert runner.status()['gpu']['state']=='ready','Start GPU manually before quality tests'
    runner.run()
