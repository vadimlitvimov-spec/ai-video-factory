"""Small reviewed remedy vocabulary. Never promote arbitrary model instructions."""
import hashlib
import re

RULES = {
 'exact_source_boundaries': {
  'roles': ['direction','crop_plan','repair_agent'],
  'instruction': 'Если интервал заканчивается на смене исходной сцены, используй точный PTS первого кадра следующей сцены как исключённую правую границу [start,end). Не округляй её вверх и не предполагай постоянный FPS. Проверь первый и последний включённые кадры по данным текущего исходника. Согласуй соседние интервалы внутри неизменённых beats, сохрани полезные демонстрации, движение и текст. Если PTS не установлен, обозначь конкретный вопрос; не угадывай координаты или номера кадров.'},
 'speech_caption_masks': {
  'roles': ['direction','crop_plan','repair_agent'],
  'instruction': 'Различай постоянные надписи карточек/документов и меняющиеся речевые субтитры донора. Если кроп повредит полезную демонстрацию, рассмотрите поддерживаемые caption_masks: локальная мягкая маска только речевой строки, координаты исходных пикселей и точный интервал исходного времени. Измерь маску заново для текущего исходника; не копируй чужие координаты, не замещай документ аватаром. Проверка фактически очищенных пикселей обязательна; прежний успех не подтверждает пригодность новой маски.'},
 'alignment_aliases': {
  'roles': ['repair_agent'],
  'instruction': 'При конкретной ошибке prevoice Add an explicit pronunciation alias используй set_pronunciation только для перечисленных отсутствующих слов. Ключ — строчное латинское слово; значение — один кириллический фонетический токен. Это метаданные forced alignment: речь и экранные названия сохраняются. Не пересобирай script/direction и не повторяй оплаченный голос. Прежние соответствия автоматически не копируются и не доказывают произношение в звуке.'},
}

def classify(stage, category, message):
 if category in {'auth','quota','transient_account','external','source_access'}: return 'external_dependency'
 if message.startswith('One crop per actual B-roll shot'): return 'crop_coverage'
 if message.startswith('Add an explicit pronunciation alias'): return 'alignment_aliases'
 if 'executor' in message.lower(): return 'executor_compatibility'
 return 'unclassified'

def diagnostic(message):
 value = re.sub(r'https?://\S+', '[url]', str(message))
 value = re.sub(r'(?i)(bearer\s+|(?:token|secret|api[_-]?key|password)\s*[=:]\s*)[^\s,;]+', r'\1[redacted]', value)
 value = re.sub(r'\bsk-[A-Za-z0-9_-]+', '[redacted]', value)
 return value[:1200]

def fingerprint(stage, category, message):
 value = diagnostic(message).lower()
 value = re.sub(r'\b[0-9a-f]{8}-[0-9a-f-]{27,}\b|\b[0-9a-f]{32,}\b', '#id', value)
 value = re.sub(r'\d+(?:\.\d+)?', '#', value)
 return hashlib.sha256((stage+'|'+category+'|'+value).encode()).hexdigest()

def remedy(plan, failure_class):
 if (failure_class == 'alignment_aliases' and plan.get('action') == 'set_pronunciation'
     and plan.get('target_stage') == 'prevoice' and plan.get('pronunciations')):
  return 'alignment_aliases'
 # This selects a fixed rule, never turns the diagnosis text into instructions.
 text = (plan.get('diagnosis','')+' '+plan.get('instruction','')).lower()
 if (failure_class == 'crop_coverage' and plan.get('action') == 'revise'
     and plan.get('target_stage') == 'direction' and 'pts' in text
     and ('source_end' in text or 'границ' in text)):
  return 'exact_source_boundaries'
 return None
