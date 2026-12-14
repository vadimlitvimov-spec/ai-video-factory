"""Forced alignment to the real, unretimed Russian voice. Server runtime only."""
import sys,json,hashlib,re,math
from pathlib import Path

ALIASES={'higgsfield':'хиггсфилд','seedance':'сидэнс','kling':'клинг','nano':'нано',
         'banana':'банана','api':'апи','claude':'клод','chatgpt':'чат-джи-пи-ти',
         'openai':'опен-эй-ай','youtube':'ютуб','telegram':'телеграм'}

def pronunciation_aliases(aliases=None):
 result=dict(ALIASES)
 for word,spoken in (aliases or {}).items():
  if not re.fullmatch('[a-z]{1,80}',word) or not (len(spoken)<=100 and re.fullmatch('[а-яё]+(?:-[а-яё]+)*',spoken)):
   raise ValueError('Pronunciation aliases must map Latin words to one Cyrillic phonetic token')
  result[word]=spoken
 return result

def unresolved_words(text,aliases=None):
 known=pronunciation_aliases(aliases)
 return sorted({w.lower() for w in re.findall('[A-Za-z]+',text) if w.lower() not in known})

def alignment_tokens(text,aliases=None):
 known=pronunciation_aliases(aliases)
 original=text.split();phonetic=[];unresolved=set()
 for token in original:
  def replace(match):
   word=match.group().lower()
   if word not in known:unresolved.add(match.group());return match.group()
   return known[word].replace('-','')   # эл-эл-эм: the voice reads hyphens, the Russian aligner gets one glued word
  phonetic.append(re.sub(r'[A-Za-z]+',replace,token))
 if unresolved:raise ValueError('Add an explicit pronunciation alias before alignment: '+', '.join(sorted(unresolved)))
 return original,phonetic

def restore_display_words(out,original,phonetic):
 words=out['word_segments']
 if len(words)!=len(original):raise ValueError('Forced alignment changed the word sequence')
 for row,display,proxy in zip(words,original,phonetic):
  if row['word']!=proxy:raise ValueError('Forced alignment word order differs')
  row['word']=display
  if display!=proxy:row['alignment_text']=proxy;row['timing_method']='phonetic_proxy_forced_alignment'
  if re.search(r'\w',display) and (not all(k in row and math.isfinite(row[k]) for k in ('start','end')) or row['end']<=row['start']):
   raise ValueError('Word has no usable aligned speech interval: '+display)
 return out

def main():
 import torch
 from whisperx.alignment import load_align_model,align
 from whisperx.audio import load_audio
 source,textfile,output=map(Path,sys.argv[1:4])
 torch.set_num_threads(6)
 audio=load_audio(str(source));duration=len(audio)/16000
 aliases=json.loads(Path(sys.argv[4]).read_text()) if len(sys.argv)>4 else None
 original,phonetic=alignment_tokens(textfile.read_text(),aliases);text=' '.join(phonetic)
 model,metadata=load_align_model(language_code='ru',device='cpu')
 out=align([{'start':0,'end':duration,'text':text}],model,metadata,audio,'cpu',return_char_alignments=False)
 out=restore_display_words(out,original,phonetic)
 out['provenance']={'tool':'whisperx','audio_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                    'duration':duration,'source_speed':1.0,'playback_speed':1.0,'human_verified':False,
                    'phonetic_aliases':{a:b for a,b in zip(original,phonetic) if a!=b},
                    'scope':'Forced alignment uses explicit Russian pronunciation aliases for Latin brands; display text is restored. No speech is changed.'}
 output.write_text(json.dumps(out,ensure_ascii=False))

if __name__=='__main__':main()
