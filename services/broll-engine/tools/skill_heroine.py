"""Owner 2026-11-23: «можем построить видео по скилу аудиоброл (который использовался раньше и который используется сейчас
у Сергея) только с нашим фоном бежевым, героинями по бокам (без центра) и нашей концовкой?» → «да получается в одной части у нас
графика в другой героиня».

One order: job.json → broll_skill: true and skill_heroine: true (tools/skill_broll.py does the rest as before). The skill
audio-to-broll draws the graphics in its own project, as at Sergey's (no presenter, every chapter V). This module adds:
- the studio's beige world (#F4F2EE) instead of the white sheet with the dot grid (windows and cards stay white);
- the account's heroine (studio/public/heroines/<name>) at the sides only, in her own strip: the frame is split — graphics in
  one part, the heroine in the other; the agent writes her beats in heroine.ts (side L|R, poses), kit/heroine.tsx draws her;
- the studio's ending («Пиши „слово“ — пришлю всё в директ» / «Подписывайся», the heroine waving): a studio episode rendered on
  the voice clock ×1.0 (the clock the skill draws on), spliced from the ending's start.
The skill itself (skills/audio-to-broll) and Sergey's factory are not touched.
v3, 23.11 evening (owner: «так же будут сцены без героини по бокам верно?», «краб может же использовать фотки героинь… как в
студии и мы там делали разные патчи с окнами в том числе по типу браузера или окно капката»): frames without the heroine (a pause
between her beats — the graphics take the whole frame; check: pauses 2–6 s, at most half), the heroines' photos for the crab's
scenes (kit/studio/photos.ts) and the studio's props pack approved 22.11 (kit/studio/blocks, import Props; its pictures in
public/pack, fonts in public/fonts2; @remotion/layout-utils and @remotion/paths 4.0.290 in the skill's project).
Rollback 24.11 (LEAN = True, owner: «откатить режим студия+скил до момента создания»): the heroine at the sides the whole
video, the skill's own graphics; from the studio only its captions, cuts and camera (kit/studio/scene), ending and cover; no
concept stage, no props pack, no heroines' photos, no frames without the heroine. LEAN = False — the mode as before (v6)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

STUDIO_G = Path('/srv/video-factory/studio-graphics')
BEIGE = '#F4F2EE'
MARK = '/* skill-heroine 23.11 */'
FINAL_SH = Path(__file__).with_name('skill_heroine_final.sh')
LEAD_FRAMES = 9   # владелец 24.11: голос через ~0,3 с после первого кадра и музыки — 9 кадров на часах ×1,0 (в выдаче ×1,05 ≈ 0,29 с)
SPEED = 1.05   # владелец 24.11: «на режиме скил+героиня давай выпускать со скоростью 1,05» (скил ×1,15, «Студия» ×1,1)
# Откат 24.11 ~23:00 МСК, владелец: «откатить режим студия+скил до момента создания… останется только героиня по бокам /
# субтитры внизу / бежевый фон / вся графика по скилу, не трогая блок сценариста»; оставить ещё «визуальные переходы движения
# камерой», концовку и обложку «Студии», подписи — как в «Студии». LEAN = True: героиня весь ролик сбоку (без кадров без неё),
# графика — набор скила, без пака предметов «Студии» и фото героинь, без этапа замысла (skill_concepts: true в job.json
# включает его у одного заказа). Остаются: стыки и камера «Студии», её подписи, концовка, обложка, выдача ×1,05 с отступом 0,3 с.
# LEAN = False — режим как был до отката (v6).
LEAN = True


JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')

# 26.11 владелец: «давай их по пояс сделаем, так вроде место больше будет» (в «Студии» — HERO_WAIST), затем «Да, и Лизу».
# Новый ролик (при первом prepare ещё нет heroine.ts) получает метку hero-frame.json: героиня по пояс, прежний размер — верх
# картинки 1260 при высоте 1240 (голова ≈ 1268, пояс у низа кадра), полоса героини от y 1240, графика на всю ширину до y 1240.
# Ролики, начатые раньше, — в рост (760 / полоса от 740), и концовка «Студии» у них тоже в рост (final_segment).
HERO_FRAME_FILE = 'hero-frame.json'
WAIST = {'frame': 'waist', 'top': 1260, 'h': 1240, 'zone_top': 1240, 'since': '2026-11-26'}


def waist_for(v):
    try:
        return json.loads((Path(v) / HERO_FRAME_FILE).read_text(encoding='utf-8')).get('frame') == 'waist'
    except (OSError, ValueError):
        return False


def lean_for(v):
    """LEAN для ролика videos/<slug>: заказ, сделанный до отката (v6) и пересобираемый как есть — job.json
    skill_heroine_v6: true (24.11, Алиса r3: правка героини без переделки её пауз и сцен), — по правилам v6."""
    try:
        job = json.loads((JOBS / v.name / 'job.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return LEAN
    return LEAN and not job.get('skill_heroine_v6')


def on(run):
    return bool((run.load('job.json', {}) or {}).get('skill_heroine'))


def heroine_name(run):
    import studio_graphics as S
    account = (run.load('job.json', {}) or {}).get('account') or ''
    nick = (S.nick(account) or '').lstrip('@').lower()
    accounts = json.loads((STUDIO_G / 'studio' / 'accounts.json').read_text(encoding='utf-8'))
    for key, a in accounts.items():
        if a.get('nick', '').lstrip('@').lower() == nick:
            return key
    raise RuntimeError(f'скил с героиней: ник «{nick}» аккаунта «{account}» не найден в studio/accounts.json')


ZONE_RULE = """- **Край полосы героини гасит цех** (владелец 24.11: над героиней была «ступенька» — своя обрезка агента резала тень окна
  прямым углом): в Video.tsx сцены стоят внутри `<HeroZone>…</HeroZone>` из kit/heroine.tsx. Пока героиня в кадре, он мягко, с
  растушёвкой, гасит в её полосе всё, что туда заехало (тень окна, край наезда камеры), и при смене стороны сам идёт за ней.
  Обёртку не убираешь; своих clipPath, масок и обрезок графики по полосе героини не делаешь — цех считает их браком. Предметы
  всё равно ставишь вне полосы.
"""

RULES = """

## Этот заказ: героиня сбоку, бежевый мир, концовка цеха (владелец 23.11)
Владелец: «в одной части у нас графика, в другой героиня». Кадр делится на две части, и они не пересекаются:
- **Героиня** — героиня аккаунта в полный рост, только сбоку, центра нет. Справа (side "R") её полоса — x 660–1080, от y 740 до низа;
  слева ("L") — x 0–420, от y 740 до низа. Её рисует kit/heroine.tsx по файлу heroine.ts: выходы {from, to, side, pose, poses?}
  — время в секундах голоса (как words.txt). Сторону меняешь на смене мысли, не чаще раза в ~4 с (она переходит шагом сама),
  поза — реакция на фразу (список поз — тип Pose в kit/heroine.tsx). Последний выход кончается на HERO_END — там начинается
  концовка цеха, свою героиню она ставит сама.
- **Верх кадра — мультик; окно — только разрешённое и только по смыслу** (владелец 23.11: «какие окна допустимы вверху: гитхаб,
  клод, гпт, реальные вставки, окна браузера — если они подходят по смыслу, остальное графика мультика»; «файлы — это те же самые
  окна с текстом»). Верх — x 40–1040, y 80–670, на всю ширину.
  - По умолчанию здесь мультик: предмет мира крупно, краб в деле, то, что говорит фраза, — действием, а не текстом.
  - Окно бывает только одно из пяти и только на той фразе, к которой оно относится: (1) страница GitHub инструмента — на его
    названии, светлый снимок из материалов (public/assets/order/github/<имя>-narrow.png или -wide.png, координаты имени и Star —
    в <имя>.json), 2–3 с; (2) чат Claude, где вызывается скил или команда и приходит ответ; (3) чат ChatGPT так же; (4) настоящая
    вставка из материалов — клип или снимок экрана самого продукта; (5) окно браузера того сайта или сервиса, о котором говорит
    голос. Claude показываешь окном чата, как на claude.ai («лучше воспринимается просто окно Claude, по типу чата»); терминал
    Claude Code — редко, только когда по смыслу нужен именно терминал.
  - Чего вверху нет вовсе: заметок, файлов, папок, листов и документов с текстом, таблиц, списков поиска, карточек и плашек с
    текстом, «конспектов» — это те же окна с текстом. То, о чём они, показываешь мультиком (предмет, действие, краб) или
    разрешённым окном. Блоки пака с файлами и документами отключены.
  - Все окна вместе — не больше 30 % времени до HERO_END, одно окно подряд — не дольше ~4 с, и окно не стоит без дела: в нём
    набирают, приходит ответ, камера наезжает на нужное. В «Проверке ролика» в конце раскадровки считаешь честно: всё, где
    читается текст, — «окно». Цех сверяет эту таблицу и долю окон.
- **Бок — мультик с крабом**: при героине справа x 40–600, при героине слева x 480–1040, y 690–1400. Краб крупно играет смысл
  фразы. Когда сверху окно — краб делает дело с ним: кидает файл в чат, достаёт ответ, тащит клип на дорожку. Когда сверху
  мультик — верх и бок вместе одна сцена мира, а не две разные картинки. В каждый момент ведёт одна часть: пока в окне набирают —
  краб ждёт или смотрит на окно; действует краб — окно стоит. Пока героиня в кадре, ни один предмет, окно, краб или камера не
  заходят в её полосу; героиня не закрывает графику.
""" + ZONE_RULE + """- **Кадры без героини** (владелец 23.11: «так же будут сцены без героини по бокам, верно?»): героиня может уйти на время — это
  пауза между её выходами в heroine.ts (`to` одного выхода меньше `from` следующего; уезжает вниз и возвращается она сама). Пока её
  нет, графика занимает весь кадр (x 40–1040, y 80–1400). Такой кадр — когда главному предмету нужна вся ширина: большой мультик
  мира, фото героини крупно со шторкой «было/стало», граф связей, две вещи рядом для сравнения; или разрешённое окно целиком
  (переписка в чате Claude или ChatGPT, монтажка CapCut в ролике про CapCut) — окно сверху (от y 80, у чатов `anchor="top"`),
  под ним до y 1400 место краба на всю ширину, не меньше ~240 px (владелец: «тут место под действия краба можно сделать»):
  краб делает дело с тем, что в окне. Окно не растягивай на весь кадр и не вешай посередине с пустотой сверху и снизу. Кадр 0
  (первые ~1,5 с) и последние ~2 с перед HERO_END — с героиней; одна пауза — 2–6 с; всего без героини — не больше половины ролика
  до HERO_END; уходит и возвращается она на стыке сцен (смена мысли), не посреди фразы, и к её возвращению графика уже освободила
  её полосу. `from` и `to` в heroine.ts пиши числами (или HERO_END) — по ним цех проверяет паузы.
- **Подписи рисует цех — как в «Студии»** (владелец 23.11: «субтитры по стилистике должны быть как в студии»): в Video.tsx стоит
  `<StudioCaptions />` (kit/studio/captions.tsx) — подложка «Студии» внизу (низ y 1580), слова голоса группами до 4 слов, сказанные
  темнеют. Её не убираешь и своих подписей не пишешь: `SubCaption` больше ничего не рисует, `Caption` и `CapShield` нельзя.
  Ключевое слово группы встаёт в рамку, как у «Студии»: номер слова из words.txt (первая колонка) — в `subkeys.ts` (KEY_IDX), не
  больше одного на группу, 3–6 на ролик. Графика — до y 1400: ниже подпись и ноги героини.
- **Стыки и камера — приёмы «Студии»** (владелец: «у студии можно взять визуальные приёмы с камерой и переходами»): в kit/studio/scene
  лежат `Shot` (стык сцены: enter/exit whip-up|down|left|right, front/back, zoom-in/zoom-through с origin, iris, dust, fade),
  `Shell` (перетекание: карточка → поле чата → окно, одна оболочка меняет форму), `Camera` (наезд, отъезд, рывок к детали) и `Dust`.
  `import {Shot, Shell, Camera} from './kit/studio/scene'`. Как и когда брать — kit/CATALOG «Переходы и камера» «Студии»: смена
  мысли — рывок (перед ним 0,4–0,6 с тишины, направление чередуй), «а теперь главное» — back → front, «внутрь окна» — zoom-through,
  предмет сам переходит в следующую сцену — Shell или полёт; fade — не больше одного раза. Камера работает хотя бы 2–3 раза.
  Свои Scene/Cam скила тоже можно.
- **Фото героинь — как в «Студии»** (владелец 23.11: «краб может же использовать фотки героинь, как вместе, так и по
  отдельности»): `import {HEROINE, PHOTO, HEROINE_PHOTOS} from './kit/studio/photos'`, в кадре — `<Img src={staticFile(PHOTO.avatar)} />`.
  `avatar` — аватарка канала (круг, профиль, директ, «было/стало» со шторкой), `portrait` — портрет (профиль, фото во вложении
  чата, шторка «было»). Главное — фото героини этого ролика (HEROINE); другие героини — когда по смыслу людей несколько
  («у всех так», команда, каждый со своим): вместе рядом или по одной. Снимок не перерисовываешь и чужими лицами не подменяешь;
  «было» — тот же снимок с фильтром CSS (серее, тусклее, мягче), «стало» — чистый. Нет фото у героини (поле пустое) — фото не ставишь.
- **Готовые предметы «Студии» — сначала они** (владелец 23.11: «мы там делали разные патчи с окнами, в том числе по типу браузера
  или окна капката»): в kit/studio/blocks лежит пак «Студии», владелец одобрил его 22.11 по одному предмету — окно сайта в рамке
  браузера, страница GitHub, терминал Claude Code, чаты Claude и ChatGPT, поле запроса, окно лимитов, дашборд, Gmail, Календарь
  и тарифы, Google Форма и настройки Claude, Телеграм и директ Instagram, телефон, монтажка CapCut, плеер, камера телефона и REC,
  граф связей, конверт, самолётик, звезда GitHub. Отключены владельцем
  23.11 («если там подключены паки, где файлы/документы, отключи их»): файлы, папка, бумага и листы, лист документа, Таблицы и
  Документы, карточки; 24.11 («перенеси в запреты») — комок бумаги и корзина, бирка, наклейка и плашка, пропуск и билет,
  отметки ✓ ✕ ! ?: их не ставишь ни блоком пака, ни своим рисунком. Импорт одним файлом: `import {CapCutEditor, ClaudeChatWindow} from './kit/studio/blocks/Props'`.
  Перечень «предмет → когда брать» — kit/studio/blocks/CATALOG.md; пропсы, размеры и действия — kit/studio/blocks/PROPS.md (открой
  раздел нужного номера через Grep `**N.`, весь файл не читай). Окна пака ставишь только как разрешённое окно по смыслу (см.
  «Верх кадра»); предметы пака — в мультик. Есть под фразу предмет пака — ставишь его, а не рисуешь своё с нуля и не заменяешь
  значком. Страница GitHub названного инструмента — его настоящий снимок из материалов, `SiteWindow repo` — когда снимка нет. Блок
  пака не копируешь и не переписываешь: не хватает детали — ставишь своё рядом или поверх. Печати и штампы нельзя (вердикт —
  само действие предмета). Окно не мельчишь (подписи в кадре не мельче ~26 px) и краем кадра не режешь.
  Куда какое окно (проверено стоп-кадрами 23.11). Чат Claude из пака (`ClaudeChatWindow`; `ChatGPTWindow` устроен так же) в
  590 по высоте не помещается — переписка уезжает под шапку, поэтому переписку ставь в кадр без героини: окно сверху, краб под
  ним. В кадре с героиней в верхней части (1000×590) запрос показывай полем `PromptBox kind="claude"` (или `"chatgpt"`) — тот же
  вид claude.ai; если ответ нужен прямо в этом кадре — чат скила `ClaudeChat` в `Win` с `browser` claude.ai, он в 1000×590
  влезает. Терминал `ClaudeCodeTerminal` — только когда нужен именно терминал, на 2–3 строки (`anchor="top"`; больше — его шапка
  уезжает вверх). Высокие окна (CapCut, Gmail, дашборд, календарь, телефон) — тоже в кадр без героини, сверху на всю ширину, краб
  под ними; на нужное внутри целого окна наезжай камерой. Остальное проверяй на листе stills.sh: окно целиком, текст читается,
  ничего не уехало под шапку, под окном есть место краба.
- **Мир бежевый** (#F4F2EE), как у «Студии»: DotGrid в этом заказе ничего не рисует. Окна и экраны остаются белыми.
- На листах stills.sh героиня и подписи уже стоят: смотри, не задевает ли её графика, не пустует ли твоя часть кадра, не мешает ли
  графика подписи.
- Концовку рисует цех (финал «Студии»): после её начала (HERO_END) ничего не рисуй.
"""

RULES_LEAN = """

## Этот заказ: героиня сбоку, бежевый мир, графика скила, концовка цеха (владелец 23.11, откат 24.11)
Владелец 24.11: «останется только героиня по бокам, субтитры внизу, бежевый фон, вся графика по скилу» — и стыки с камерой
«Студии». Кадр весь ролик делится на две части, и они не пересекаются:
- **Героиня** — героиня аккаунта в полный рост, только сбоку, центра нет, в кадре весь ролик до HERO_END. Справа (side "R") её
  полоса — x 660–1080, от y 740 до низа; слева ("L") — x 0–420, от y 740 до низа. Её рисует kit/heroine.tsx по файлу heroine.ts:
  выходы {from, to, side, pose, poses?} — время в секундах голоса (как words.txt), числами (или HERO_END). Выходы встык: первый
  с 0, `to` каждого = `from` следующего, последний кончается на HERO_END — пауз без героини нет. Сторону меняешь на смене мысли,
  не чаще раза в ~4 с (она переходит шагом сама), поза — реакция на фразу (список поз — тип Pose в kit/heroine.tsx). После
  HERO_END свою героиню ставит концовка цеха.
- **Графика — по скилу**, всё остальное место: от y 80 на всю ширину до y 740, ниже — только своя часть: при героине справа
  x 40–640, при героине слева x 440–1040, до y 1400. Рисуешь так, как учит скил: мультик с крабом в деле, перерисованный
  настоящий интерфейс, предметы и действия набора скила. Крупный главный предмет — в свою часть, а не по центру кадра. Ни один
  предмет, окно, краб или камера не заходят в полосу героини; героиня не закрывает графику. Пака предметов «Студии» и фото
  героинь в этом заказе нет — не ищи их.
""" + ZONE_RULE + """- **Окна** — как в скиле, вместе не больше 30 % до HERO_END (цех сверяет «Проверку ролика» в конце раскадровки: всё, где читается
  текст, — окно), и только те, что разрешил владелец, на своей фразе: страница GitHub названного инструмента — светлый снимок из
  материалов (public/assets/order/github/<имя>-narrow.png или -wide.png, координаты имени и Star — в <имя>.json), 2–3 с, потом
  она уходит в мультик; чат Claude (как claude.ai; терминал Claude Code — редко, только когда нужен именно он) или ChatGPT, где
  набирают запрос и приходит ответ; настоящая вставка из материалов; окно сайта, о котором говорит голос. Заметки, файлы, папки,
  документы, таблицы и карточки с текстом окнами не ставишь — это показываешь мультиком.
- **Подписи рисует цех — как в «Студии»** (владелец 23.11: «субтитры по стилистике должны быть как в студии»): в Video.tsx стоит
  `<StudioCaptions />` (kit/studio/captions.tsx) — подложка «Студии» внизу (низ y 1580), слова голоса группами до 4 слов, сказанные
  темнеют. Её не убираешь и своих подписей не пишешь: `SubCaption` больше ничего не рисует, `Caption` и `CapShield` нельзя.
  Ключевое слово группы встаёт в рамку, как у «Студии»: номер слова из words.txt (первая колонка) — в `subkeys.ts` (KEY_IDX), не
  больше одного на группу, 3–6 на ролик. Графика — до y 1400: ниже подпись и ноги героини.
- **Стыки и камера — приёмы «Студии»** (владелец: «визуальные переходы, движения камерой»): в kit/studio/scene лежат `Shot` (стык
  сцены: enter/exit whip-up|down|left|right, front/back, zoom-in/zoom-through с origin, iris, dust, fade), `Shell` (перетекание:
  карточка → поле чата → окно, одна оболочка меняет форму), `Camera` (наезд, отъезд, рывок к детали) и `Dust`.
  `import {Shot, Shell, Camera} from './kit/studio/scene'`. Как и когда брать — kit/studio/scene/CATALOG.md: смена мысли — рывок
  (перед ним 0,4–0,6 с тишины, направление чередуй), «а теперь главное» — back → front, «внутрь окна» — zoom-through, предмет сам
  переходит в следующую сцену — Shell или полёт; fade — не больше одного раза. Камера работает хотя бы 2–3 раза. Свои Scene/Cam
  скила тоже можно.
- **Мир бежевый** (#F4F2EE), как у «Студии»: DotGrid в этом заказе ничего не рисует. Окна и экраны остаются белыми.
- На листах stills.sh героиня и подписи уже стоят: смотри, не задевает ли её графика, не пустует ли твоя часть кадра, не мешает ли
  графика подписи.
- Концовку рисует цех (финал «Студии»): после её начала (HERO_END) ничего не рисуй.
"""

SUBCAPTION = """
/* skill-heroine 23.11: подписи рисует цех — <StudioCaptions /> (kit/studio/captions.tsx), как в «Студии»; SubCaption ничего не рисует */
export const SUB_Y = 1440;
export const SubCaption: React.FC<{lines: Ln[]; out?: number; y?: number}> = () => null;
"""

POSES_DEFAULT = ['neutral', 'thinking', 'point', 'shock', 'laugh', 'wave']


def heroine_tsx(poses, feet=None, waist=False):
    top, zone = (WAIST['top'], WAIST['zone_top']) if waist else (760, 740)
    union = ' | '.join(f"'{p}'" for p in poses) or "'neutral'"
    foot = json.dumps({k: round(float(v), 4) for k, v in sorted((feet or {}).items())}, ensure_ascii=False)
    return MARK + """
// Героиня сбоку (скил + «Студия», 23.11): только L или R, полоса героини — не графика. Выходы — ../heroine.ts. Файл пишет цех.
// 24.11 (ролик Алисы, 15 с): ноги стоят на месте при смене позы — FOOT, где ноги в картинке каждой позы («показывает влево»
// нарисована на ~113 px правее, «вправо» — на ~123 px левее); одна поза подряд не рисуется дважды (две картинки с одним ключом
// React теряет, забытая проступала призраком); <HeroZone> — мягкий край её полосы вокруг сцен в Video.tsx.
import React from 'react';
import {AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {HERO, HERO_END} from '../heroine';

export type Side = 'L' | 'R';
export type Pose = """ + union + """;
export type Beat = {from: number; to: number; side: Side; pose: Pose; poses?: {at: number; pose: Pose}[]};

const X = {L: 250, R: 830};
// 26.11: по пояс (верх 1260, полоса от 1240) у роликов с hero-frame.json, иначе в рост (760 / 740)
const TOP = """ + str(top) + """, HH = 1240, W = (HH * 1480) / 2432;
const SLIDE = 0.4, SWAP = 0.08;
/** где ноги в картинке позы (доля её ширины): картинку сдвигаем так, чтобы ноги стояли на X стороны при любой позе */
const FOOT: Record<string, number> = """ + foot + """;
const shift = (p: Pose) => (0.5 - (FOOT[p] ?? 0.5)) * W;
const c01 = (v: number) => Math.max(0, Math.min(1, v));
const ease = (t: number, a: number, b: number) => { const u = c01((t - a) / Math.max(1e-6, b - a)); return u * u * (3 - 2 * u); };
const arrive = (t: number, a: number) => 1 - Math.pow(1 - c01((t - a) / 0.45), 3);

const lastPose = (b: Beat): Pose => {
  let p = b.pose, at = b.from;
  for (const q of b.poses ?? []) if (q.at <= b.to && q.at >= at) { p = q.pose; at = q.at; }
  return p;
};

type Seen = {b: Beat; i: number; prev: Beat | null; contPrev: boolean; x: number; k: number; u: number; out: number; o: number};
/** выходы героини, видимые в момент t: где она (x), насколько видна (o) — общая основа героини и края её полосы */
const seen = (t: number): Seen[] => {
  const beats = [...(HERO as Beat[])].sort((a, b) => a.from - b.from);
  const res: Seen[] = [];
  beats.forEach((b, i) => {
    const prev = i > 0 ? beats[i - 1] : null, next = beats[i + 1] ?? null;
    const contPrev = !!prev && Math.abs(b.from - prev.to) < 0.06;
    const contNext = !!next && Math.abs(next.from - b.to) < 0.06;
    if (t < b.from - (contPrev ? 0 : 0.02) || (contNext ? t >= b.to : t > b.to + 0.3)) return;
    const u = contPrev ? 1 : arrive(t, b.from);
    const out = contNext ? 0 : ease(t, b.to, b.to + 0.26);
    const k = contPrev && prev!.side !== b.side ? ease(t, b.from, b.from + SLIDE) : 1;
    const x = contPrev ? X[prev!.side] + (X[b.side] - X[prev!.side]) * k : X[b.side];
    res.push({b, i, prev, contPrev, x, k, u, out, o: Math.min(1, u * 3) * (1 - out)});
  });
  return res;
};

export const Heroine: React.FC = () => {
  const fr = useCurrentFrame(), {fps} = useVideoConfig();
  const t = fr / fps;
  if (t >= HERO_END) return null;
  return (
    <>
      {seen(t).map(({b, i, prev, contPrev, x, k, u, out, o}) => {
        const lift = k < 1 ? Math.sin(Math.PI * k) * 22 : 0;
        const all = [...(contPrev ? [{at: b.from - 10, pose: lastPose(prev!)}] : []), {at: b.from, pose: b.pose}, ...(b.poses ?? [])]
          .sort((p, q) => p.at - q.at);
        const ps = all.filter((p, j) => j === 0 || p.pose !== all[j - 1].pose);   // та же поза подряд — одна запись
        let n = 0;
        for (let j = 0; j < ps.length; j++) if (t >= ps[j].at) n = j;
        const cur = ps[n], was = n > 0 ? ps[n - 1] : null;
        const mix = was ? ease(t, cur.at, cur.at + SWAP) : 1;
        const squat = was ? Math.sin(Math.PI * ease(t, cur.at - 0.04, cur.at + SWAP + 0.08)) : 0;
        const breathY = Math.sin(t * 2.4) * 7;
        const layer = (pose: Pose, op: number) => (
          <Img key={pose} src={staticFile(`heroine/${pose}.png`)} style={{position: 'absolute', left: shift(pose), top: 0, width: W, height: HH, opacity: op,
            filter: 'drop-shadow(0 16px 26px rgba(40,30,20,0.16)) drop-shadow(0 3px 6px rgba(40,30,20,0.10))'}} />
        );
        return (
          <div key={i} style={{position: 'absolute', left: x - W / 2, top: TOP, width: W, height: HH, opacity: o,
            transformOrigin: '50% 100%', transform: `translateY(${((1 - u) * 420 + out * 520 + breathY + squat * 14 - lift).toFixed(1)}px)`}}>
            {was && was.pose !== cur.pose && mix < 1 && layer(was.pose, 1 - mix)}
            {layer(cur.pose, mix)}
          </div>
        );
      })}
    </>
  );
};

const STRIP = 420, ZONE_TOP = """ + str(zone) + """, FEATHER = 30;
/** Мягкий край полосы героини (владелец 24.11): сцены в Video.tsx стоят внутри <HeroZone>. Пока героиня в кадре, в её полосе
 *  (справа x 660–1080, слева x 0–420, от y 740 до низа) графика гаснет с растушёвкой ~60 px — тень окна и край наезда камеры
 *  уходят мягко, без ступеньки; при смене стороны полоса идёт за героиней, без героини (пауза, концовка) графика вся. */
export const HeroZone: React.FC<{children?: React.ReactNode}> = ({children}) => {
  const fr = useCurrentFrame(), {fps} = useVideoConfig();
  const t = fr / fps;
  const top = (t >= HERO_END ? [] : seen(t)).reduce<Seen | null>((a, s) => (!a || s.o > a.o ? s : a), null);
  if (!top || top.o < 0.01) return <AbsoluteFill>{children}</AbsoluteFill>;
  const c = top.x + 40 * ((top.x - 540) / 290);   // середина полосы: справа 870, слева 210, в переходе — за героиней
  const l = c - STRIP / 2, r = c + STRIP / 2, F = FEATHER;
  const keep = `rgba(0,0,0,${(1 - top.o).toFixed(3)})`;
  const px = (v: number) => `${v.toFixed(1)}px`;
  const m = [
    `linear-gradient(to bottom, #000 ${px(ZONE_TOP - F)}, ${keep} ${px(ZONE_TOP + F)})`,
    `linear-gradient(to right, #000 ${px(l - F)}, ${keep} ${px(l + F)})`,
    `linear-gradient(to left, #000 ${px(1080 - r - F)}, ${keep} ${px(1080 - r + F)})`,
  ].join(', ');
  return (
    <AbsoluteFill style={{WebkitMaskImage: m, maskImage: m, WebkitMaskComposite: 'source-over', maskComposite: 'add',
      WebkitMaskRepeat: 'no-repeat', maskRepeat: 'no-repeat', WebkitMaskSize: '100% 100%', maskSize: '100% 100%'}}>
      {children}
    </AbsoluteFill>
  );
};
"""


def feet(dst):
    """Где ноги в картинке каждой позы (доля ширины; 24.11, ролик Алисы): позы с вытянутой рукой нарисованы со сдвигом фигуры
    (место под руку), и без поправки героиня прыгает вбок на смене позы. Кэш — public/heroine/feet.json ролика; без PIL — {}."""
    pngs = sorted(dst.glob('*.png'))
    cache = dst / 'feet.json'
    try:
        old = json.loads(cache.read_text(encoding='utf-8'))
        if set(old) == {p.stem for p in pngs}:
            return old
    except (OSError, ValueError):
        pass
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return {}
    res = {}
    for p in pngs:
        a = np.asarray(Image.open(p).convert('RGBA').getchannel('A')) > 40
        rows = np.nonzero(a.any(1))[0]
        if not len(rows):
            continue
        low = int(rows.max())
        xs = np.nonzero(a[max(0, low - max(8, round(a.shape[0] * 0.03))):low + 1])[1]
        res[p.stem] = round(float(xs.mean()) / a.shape[1], 4)
    cache.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    return res


def zone_wrap(vid):
    """<HeroZone> вокруг сцен в Video.tsx (24.11), и у уже начатого ролика: вокруг <Scenes /> или места сцен шаблона."""
    t = _read(vid)
    if '<HeroZone' in t:
        return
    old = "import {Heroine} from './kit/heroine';"
    if old in t:
        t = t.replace(old, "import {Heroine, HeroZone} from './kit/heroine';", 1)
    elif 'HeroZone' not in t:
        t = "import {HeroZone} from './kit/heroine';\n" + t
    for anchor in ('<Scenes />', '{/* сцены */}'):
        i = t.find(anchor)
        if i < 0:
            continue
        start = t.rfind('\n', 0, i) + 1
        indent = t[start:i]
        if indent.strip():
            continue
        t = t[:start] + f'{indent}<HeroZone>\n{indent}\t{anchor}\n{indent}</HeroZone>' + t[i + len(anchor):]
        vid.write_text(t, encoding='utf-8')
        return


STRIP_POLY = re.compile(r'polygon\(([^)`\'"]*)\)')
STRIP_GRAD = re.compile(r'linear-gradient\(\s*to (?:right|left)\s*,\s*#000[^)]*?\b[4-7]\d\dpx\s*,\s*transparent')


def zone_problems(v):
    """24.11: сцены внутри <HeroZone> цеха; своих обрезок графики по полосе героини нет (клип L-образным многоугольником во весь
    кадр — как Safe у Алисы, маска градиентом по краю полосы — как ZoneMask у Лизы)."""
    out = []
    m = re.search(r'<HeroZone>(.*?)</HeroZone>', _read(v / 'Video.tsx'), re.S)
    if not m or not re.search(r'<[A-Z]', m.group(1)):
        out.append('в Video.tsx сцены стоят внутри <HeroZone>…</HeroZone> из kit/heroine.tsx (мягкий край полосы героини ставит цех) '
                   '— верни обёртку вокруг <Scenes />')
    cuts = []
    for p in sorted(v.glob('*.tsx')):
        if p.name == 'Root.tsx':
            continue
        code = re.sub(r'(^|[^:])//.*$', r'\1', _read(p), flags=re.M)
        poly = any(a.count(',') >= 4 and '1080px' in a for a in STRIP_POLY.findall(code))
        if poly or ('HERO' in code and STRIP_GRAD.search(code)):
            cuts.append(p.name)
    if cuts:
        out.append('своя обрезка графики по полосе героини (' + ', '.join(cuts) + ': clipPath или маска по её краю) — убери её и '
                   'отдай сцены как есть: она режет тень и края предметов прямым углом («ступенька» над героиней), а полосу мягко '
                   'гасит <HeroZone> цеха')
    return out


def heroine_ts(end):
    return f"""// Героиня этого заказа (скил + «Студия», 23.11): выходы по фразам. Только side "L" или "R" (центра нет); время — секунды
// голоса (как words.txt). Встык идущие выходы — одна героиня: на смене стороны она переходит шагом. Позы — тип Pose в kit/heroine.tsx.
// Пауза между выходами (to одного меньше from следующего) — кадр без героини, графика на весь кадр: пауза 2–6 с, from/to — числами.
import type {{Beat}} from './kit/heroine';

/** Начало концовки цеха: после него героиню ставит цех (финал «Студии») */
export const HERO_END = {end:.3f};

export const HERO: Beat[] = [
  {{from: 0, to: HERO_END, side: 'R', pose: 'neutral'}},
];
"""


def prepare(run, v, final_at):
    """Called by skill_broll.prepare after the kit is copied (idempotent)."""
    name = heroine_name(run)
    src = STUDIO_G / 'public' / 'heroines' / name
    dst = v / 'public' / 'heroine'
    if not dst.is_dir():
        shutil.copytree(src, dst)
    poses = sorted(p.stem for p in dst.glob('*.png'))
    if not (v / 'heroine.ts').is_file() and lean_for(v) and not (v / HERO_FRAME_FILE).is_file():   # 26.11: новый ролик — по пояс
        (v / HERO_FRAME_FILE).write_text(json.dumps(WAIST, ensure_ascii=False), encoding='utf-8')
    (v / 'kit' / 'heroine.tsx').write_text(heroine_tsx(poses, feet(dst), waist_for(v)), encoding='utf-8')
    if not (v / 'heroine.ts').is_file():
        (v / 'heroine.ts').write_text(heroine_ts(final_at), encoding='utf-8')
    else:   # HERO_END follows the factory's ending
        h = (v / 'heroine.ts').read_text(encoding='utf-8')
        (v / 'heroine.ts').write_text(re.sub(r'export const HERO_END = [\d.]+;', f'export const HERO_END = {final_at:.3f};', h), encoding='utf-8')
    ui = v / 'kit' / 'ui.tsx'
    t = ui.read_text(encoding='utf-8')
    if MARK not in t:
        t = t.replace("background: 'linear-gradient(#fff 76%, rgba(255,255,255,0))'",
                      "background: 'linear-gradient(#F4F2EE 76%, rgba(244,242,238,0))'")
        t = re.sub(r'(export const DotGrid: React\.FC<[^>]*>\s*=\s*\([^)]*\)\s*=>\s*\{)', r'\1\n\treturn null; // бежевый мир «Студии» — без сетки', t, count=1)
        t = t.replace('/* ---------- macOS windows ---------- */', SUBCAPTION + '\n/* ---------- macOS windows ---------- */', 1)
        ui.write_text(MARK + '\n' + t, encoding='utf-8')
    port_studio_scene(v)
    if lean_for(v):   # откат 24.11: из «Студии» — только стыки и камера (с их каталогом) и шрифты её подписей; пака и фото нет
        scene_catalog(v)
        port_fonts(v)
    else:
        port_studio_pack(v, name)
    vid = v / 'Video.tsx'
    t = vid.read_text(encoding='utf-8')
    if 'kit/heroine' not in t:
        t = t.replace("import {AvatarGuide} from './kit/zones';",
                      "import {AvatarGuide} from './kit/zones';\nimport {BlurDefs} from './kit/studio/core/blur';")
        t = t.replace("\t\t{/* сцены */}", "\t\t<BlurDefs />\n\t\t{/* сцены */}", 1)
        t = t.replace("background: '#FFFFFF'", f"background: '{BEIGE}'")
        t = t.replace("import {AvatarGuide} from './kit/zones';", "import {AvatarGuide} from './kit/zones';\nimport {Heroine} from './kit/heroine';")
        # героиня ПОД сценами: плашка подписи ложится поверх её ног, как в «Студии»; графика в её полосу не заходит
        t = t.replace("\t\t{/* сцены */}", "\t\t<Heroine />\n\t\t{/* сцены */}", 1)
        vid.write_text(t, encoding='utf-8')
    t = vid.read_text(encoding='utf-8')
    if 'StudioFonts' not in t:   # v3: шрифт Mono пака «Студии» (Inter грузит сам набор скила)
        t = t.replace("import {AvatarGuide} from './kit/zones';",
                      "import {AvatarGuide} from './kit/zones';\nimport {StudioFonts} from './kit/studio/fonts';", 1)
        t = t.replace("\t\t<BlurDefs />", "\t\t<StudioFonts />\n\t\t<BlurDefs />", 1)
        if '<StudioFonts />' not in t or "from './kit/studio/fonts'" not in t:
            raise RuntimeError('скил с героиней: в Video.tsx нет места для шрифтов пака «Студии»')
        vid.write_text(t, encoding='utf-8')
    pack_off(v)        # v4 (23.11 вечер): без файлов и документов, и у уже начатого ролика
    port_captions(v)   # v4: подписи «Студии» (CaptionPad) вместо SubCaption
    zone_wrap(vid)     # 24.11: мягкий край полосы героини вокруг сцен (и у уже начатого ролика)
    return {'heroine': name, 'poses': len(poses), 'pack': len(list((v / 'kit' / 'studio' / 'blocks').glob('*.tsx')))}


STUDIO_SCENE = {'core': ('laws.ts', 'time.ts', 'look.ts', 'blur.tsx'), 'scene': ('Shot.tsx', 'Shell.tsx', 'Camera.tsx', 'Dust.tsx', 'index.ts'),
                'light': ('motion.ts', 'theme.tsx', 'brand.ts', 'Txt.tsx')}   # v3: настоящие время, палитра и Txt «Студии» (их берёт пак)
CORE_INDEX = """// skill-heroine v3 (23.11): ядро «Студии» в наборе скила — время, законы движения, тени, размытие; палитра и время кадра — ../light
export { CL, FPS, ease, lerp, pop, rnd, shake, speedOf, spr } from "./time";
export { arrive, cascade, follow, grow, idle, jerk, leave, press, rise, settle } from "./laws";
export { H, Mono, SHADOW, SHADOW_SM, W, alpha, mixC } from "./look";
export { BlurDefs, hblur, vblur } from "./blur";
export { STYLE } from "../light/brand";
export { useK } from "../light/theme";
export { useT } from "../light/motion";
"""
LIGHT_INDEX = """// skill-heroine v3 (23.11): из движка «Студии» в наборе скила — только Txt, палитра и время кадра (их берёт пак)
export { Txt, textWidth } from "./Txt";
export { BASE, makeTheme, useK } from "./theme";
export type { Theme } from "./theme";
export { clamp, useInOut, useSpr, useT } from "./motion";
"""


def port_studio_scene(v):
    """Стыки и камера «Студии» (Shot, Shell, Camera, Dust + их ядро) — копией в kit/studio/ ролика; время и палитра — прослойками."""
    dst = v / 'kit' / 'studio'
    if (dst / 'scene' / 'index.ts').is_file():
        return
    for folder, names in STUDIO_SCENE.items():
        (dst / folder).mkdir(parents=True, exist_ok=True)
        for n in names:
            shutil.copy2(STUDIO_G / 'src' / 'lib' / folder / n, dst / folder / n)
    (dst / 'core' / 'index.ts').write_text(CORE_INDEX, encoding='utf-8')
    (dst / 'light' / 'index.ts').write_text(LIGHT_INDEX, encoding='utf-8')


# v3 (владелец 23.11: «краб может же использовать фотки героинь (как вместе так и поотдельности) как в студии и мы там делали
# разные патчи с окнами в том числе по типу браузера или окно капката»): одобренный пак «Студии» 22.11 и фото героинь — копией в ролик.
PACK = ('PropsSite', 'PropsGitHub', 'PropsClaudeCode', 'PropsChats', 'PropsPrompt', 'PropsUsage', 'PropsDashboard', 'PropsOffice',
        'PropsMail', 'PropsCalendar', 'PropsForm', 'PropsMessenger', 'PropsPhone', 'PropsVideo', 'PropsGraph', 'PropsFileDoc',
        'PropsNamedFiles', 'PropsFolder', 'PropsPaper', 'PropsDocPage', 'PropsCrumple', 'PropsEnvelope', 'PropsCard', 'PropsTag',
        'PropsPass', 'PropsPlane', 'PropsSigns', 'PropsStar', 'PropsCore')   # № 1–5, 7–26, 28, 29, 31; № 6, 27 и 30 (печать) — нет
# 23.11 вечер, владелец: «если там подключены паки где файлы/документы отключи их» — их блоки из Props.ts убраны (файлы
# остаются: на бумагу опирается конверт). 24.11, владелец: «перенеси в запреты» — комок и урна (22), бирка/наклейка/плашка (25),
# пропуск и билет (26), отметки ✓ ✕ ! ? (29) убраны так же; запрет «Студии» тот же (MY-CATALOG.md, PROPS.md).
PACK_OFF = ('PropsFolder', 'PropsFileDoc', 'PropsNamedFiles', 'PropsPaper', 'PropsDocPage', 'PropsOffice', 'PropsCard',
            'PropsCrumple', 'PropsTag', 'PropsPass', 'PropsSigns')
PACK = tuple(p for p in PACK if p not in PACK_OFF)
PACK_LIB = {'"../../src/lib/core"': '"../core"', '"../../src/lib/light/Txt"': '"../light/Txt"', '"../../src/lib/light"': '"../light"'}
PACK_HEAD = """> Копия каталога «Студии» (пак 22.11) для заказа «скил + героиня» (23.11). Пак лежит в `kit/studio/blocks/`, импорт из сцены
> в корне папки ролика — `./kit/studio/blocks/Props`. Картинки пака — `staticFile('pack/…')` (public/pack ролика), материалы заказа —
> `public/assets/order/…`, фото героинь — `kit/studio/photos.ts`. Шрифты пака подключены. № 6, 27, 30 (печать, штамп) и с 24.11 № 9, 17, 20, 21, 22, 25, 26, 29 не брать.

"""
FONTS_TSX = """// skill-heroine v3/v4 (23.11): шрифты «Студии» из public/fonts2 — Inter 400–700 (подписи «Студии», пак) и Mono (терминал,
// код). Набор скила грузит и свой Inter (@remotion/google-fonts) — то же семейство; остальные шрифты блоки пака подключают сами.
import React from 'react';
import {staticFile} from 'remotion';

const inter = [400, 500, 600, 700].map((w) => `@font-face{font-family:Inter;font-weight:${w};src:url("${staticFile(`fonts2/inter-cyrillic-${w}-normal.woff2`)}") format("woff2");unicode-range:U+0400-04FF;}
@font-face{font-family:Inter;font-weight:${w};src:url("${staticFile(`fonts2/inter-latin-${w}-normal.woff2`)}") format("woff2");unicode-range:U+0000-00FF,U+2000-206F,U+20AC,U+2192,U+2212,U+2713,U+00D7;}`).join('\\n');

export const StudioFonts: React.FC = () => (
  <style>{`${inter}
@font-face{font-family:Mono;unicode-range:U+0000-00FF,U+2000-206F;src:url("${staticFile('fonts2/jetbrains-mono-latin-500-normal.woff2')}") format("woff2");}`}</style>
);
"""


def port_fonts(v):
    """Шрифты «Студии» (public/fonts2 + kit/studio/fonts.tsx) — их ждут подписи «Студии»; при LEAN без пака."""
    pub = v / 'public'
    if not (pub / 'fonts2').is_dir():
        shutil.copytree(STUDIO_G / 'public' / 'fonts2', pub / 'fonts2')
    (v / 'kit' / 'studio' / 'fonts.tsx').write_text(FONTS_TSX, encoding='utf-8')


def scene_catalog(v):
    """kit/studio/scene/CATALOG.md — раздел «Переходы и камера» каталога «Студии» (kit/CATALOG.md) с путями набора скила."""
    cat = _read(STUDIO_G / 'kit' / 'CATALOG.md')
    m = re.search(r'^## Переходы и камера.*?(?=^## )', cat, re.S | re.M)
    if not m:
        raise RuntimeError('скил с героиней: в kit/CATALOG.md «Студии» нет раздела «Переходы и камера»')
    body = '\n'.join(line for line in m.group(0).splitlines() if not line.startswith('| `Whip`'))   # Whip из light не перенесён
    body = body.replace('"../../src/lib/scene"', "'./kit/studio/scene'")
    (v / 'kit' / 'studio' / 'scene' / 'CATALOG.md').write_text(
        '> Раздел каталога «Студии» для заказа «скил + героиня» (откат 24.11). Стиль кадра у нас — «объём». Импорт из сцены в корне\n'
        "> папки ролика — `import {Shot, Shell, Camera} from './kit/studio/scene'`.\n\n" + body.rstrip() + '\n', encoding='utf-8')


def _pack_text(t):
    return (t.replace('"../../studio/blocks/Props"', '"./kit/studio/blocks/Props"').replace('`../../studio/blocks/Props`', '`./kit/studio/blocks/Props`')
            .replace('`studio/blocks/', '`kit/studio/blocks/').replace('studio/MY-CATALOG.md', 'kit/studio/blocks/CATALOG.md')
            .replace('public/<slug>/assets/', 'public/assets/order/'))


def port_studio_pack(v, name):
    """Пак «Студии» (одобренные предметы 22.11) с картинками и шрифтами + фото героинь — копией в ролик (v3, 23.11)."""
    src, dst = STUDIO_G / 'studio' / 'blocks', v / 'kit' / 'studio' / 'blocks'
    if not (v.parent.parent / 'node_modules' / '@remotion' / 'layout-utils').is_dir():
        raise RuntimeError('скил с героиней: пак «Студии» требует @remotion/layout-utils и @remotion/paths 4.0.290 в проекте скила')
    if not (dst / 'Props.ts').is_file():
        need, todo = {}, list(PACK)
        while todo:   # блоки пака и всё, что они берут друг у друга
            n = todo.pop()
            if n in need:
                continue
            f = next((src / (n + e) for e in ('.tsx', '.ts') if (src / (n + e)).is_file()), None)
            if f is None:
                raise RuntimeError(f'пак «Студии»: нет блока {n}')
            t = f.read_text(encoding='utf-8')
            for a, b in PACK_LIB.items():
                t = t.replace(f'from {a}', f'from {b}')
            if re.search(r'from\s+["\']\.\./\.\./', t):
                raise RuntimeError(f'пак «Студии»: {f.name} берёт из движка «Студии» то, чего нет в наборе скила')
            need[n] = (f.name, t)
            todo += re.findall(r'from\s+["\']\./(\w+)["\']', t)
        dst.mkdir(parents=True, exist_ok=True)
        for fname, t in need.values():
            (dst / fname).write_text(t, encoding='utf-8')
        idx = ['// Пак «Студии» 22.11 одним импортом (копия для заказа «скил + героиня», 23.11): только одобренные владельцем предметы.',
               '// Что брать под какой смысл — CATALOG.md рядом; пропсы, размеры и действия — PROPS.md (раздел по номеру).']
        for line in (src / 'Props.ts').read_text(encoding='utf-8').splitlines():
            m = re.match(r'export (?:type )?\{.*\} from "\./(\w+)";$', line)
            if m and m.group(1) in PACK:
                idx.append(line.replace('SiteWindow, ProductCard }', 'SiteWindow }'))
        (dst / 'Props.ts').write_text('\n'.join(idx) + '\n', encoding='utf-8')
        (dst / 'PROPS.md').write_text(PACK_HEAD + _pack_text((src / 'PROPS.md').read_text(encoding='utf-8')), encoding='utf-8')
        cat = (STUDIO_G / 'studio' / 'MY-CATALOG.md').read_text(encoding='utf-8')
        m = re.search(r'^## Готовые предметы.*?(?=^## )', cat, re.S | re.M)
        (dst / 'CATALOG.md').write_text(PACK_HEAD + (_pack_text(m.group(0)) if m else 'Перечень — в PROPS.md, раздел «Как пользоваться».\n'),
                                        encoding='utf-8')
    pub = v / 'public'
    if not (pub / 'pack').is_dir():
        shutil.copytree(STUDIO_G / 'public' / 'pack', pub / 'pack', ignore=shutil.ignore_patterns('stamp'))
    if not (pub / 'fonts2').is_dir():
        shutil.copytree(STUDIO_G / 'public' / 'fonts2', pub / 'fonts2')
    (v / 'kit' / 'studio' / 'fonts.tsx').write_text(FONTS_TSX, encoding='utf-8')
    (v / 'kit' / 'studio' / 'photos.ts').write_text(photos_ts(name, pub / 'pack'), encoding='utf-8')


def photos_ts(name, pack):
    """kit/studio/photos.ts: аватарки каналов и портреты героинь из пака «Студии»; HEROINE — героиня этого ролика."""
    acc = json.loads((STUDIO_G / 'studio' / 'accounts.json').read_text(encoding='utf-8'))
    rows = []
    for n in sorted(p.name for p in (STUDIO_G / 'public' / 'heroines').iterdir() if p.is_dir()):
        ph = {}
        if (pack / 'avatars' / f'{n}.jpg').is_file():
            ph['avatar'] = f'pack/avatars/{n}.jpg'
        if (pack / 'docpage' / f'heroine-{n}.jpg').is_file():
            ph['portrait'] = f'pack/docpage/heroine-{n}.jpg'
        ru = (acc.get(n) or {}).get('name') or n
        rows.append(f'  {n}: {json.dumps(ph, ensure_ascii=False)},   // {ru}' + ('' if ph else ' — фото нет'))
    return ("// skill-heroine v3 (23.11): фото героинь «Студии» для сценок краба (владелец: «краб может же использовать фотки героинь,\n"
            "// как вместе, так и по отдельности»). avatar — аватарка канала (квадрат 512, в круге целиком), portrait — портрет.\n"
            "// <Img src={staticFile(PHOTO.avatar)} … />. Главное — героиня этого ролика (HEROINE); другие — когда по смыслу людей несколько.\n"
            "export type HeroinePhoto = {avatar?: string; portrait?: string};\n\n"
            "export const HEROINE_PHOTOS: Record<string, HeroinePhoto> = {\n" + '\n'.join(rows) + "\n};\n\n"
            f"export const HEROINE = '{name}';\n"
            "export const PHOTO: HeroinePhoto = HEROINE_PHOTOS[HEROINE] ?? {};\n")


def montage_rows(run):
    """No presenter (as at Sergey's): every chapter V."""
    beats = run.load('script/script.json')['beats']
    return [{'chapter': b.get('id') or b.get('chapter'), 'mode': 'V',
             'anchor': '' if i == 0 else ' '.join(b['spoken_text'].split()[:3]), 'reason': 'без ведущей (скил + героиня)'}
            for i, b in enumerate(beats)]


def check(v):
    """heroine.ts: sides only L/R, both sides used, pauses (v3) as the rules say. Returns problems (strings)."""
    t = (v / 'heroine.ts').read_text(encoding='utf-8') if (v / 'heroine.ts').is_file() else ''
    out = []
    if not t:
        return ['нет heroine.ts — выходы героини (side L|R) обязательны']
    if re.search(r"side:\s*['\"](?!L['\"]|R['\"])", t):
        out.append('героиня только по бокам: side "L" или "R", центра нет')
    if len(set(re.findall(r'side:\s*[\'"](L|R)', t))) < 2:
        out.append('героиня весь ролик на одной стороне: меняй сторону на смене мысли (не чаще раза в ~4 с), шагом')
    out += always_on(t) if lean_for(v) else pauses(t)
    code = '\n'.join(p.read_text(encoding='utf-8') for p in v.glob('*.tsx') if p.name not in ('Video.tsx', 'Root.tsx'))
    code = re.sub(r'(^|[^:])//.*$', r'\1', code, flags=re.M)
    if re.search(r'<Caption\b|<CapShield\b', code):
        out.append('подписи в этом заказе — только внизу: <SubCaption …/> (белая плашка, y 1440), без Caption в шапке и CapShield')
    shots = sorted({p.name[:-len('-narrow.png')] for p in (v / 'public' / 'assets' / 'order' / 'github').glob('*-narrow.png')})
    if shots and not any(f'github/{s}' in code for s in shots):
        out.append('страницы GitHub инструментов не показаны (' + ', '.join(shots) + '): на фразе с названием — его светлая страница '
                   '2–3 с в графической части, потом она уходит в мультик')
    return out + check_v4(v) + zone_problems(v)


def _beats(t):
    """(HERO_END, [(from, to)]) из heroine.ts; список None — какой-то выход записан не числами."""
    t = re.sub(r'/\*.*?\*/', '', t, flags=re.S)
    t = re.sub(r'//.*$', '', t, flags=re.M)
    m = re.search(r'export const HERO_END\s*=\s*([\d.]+)', t)
    end = float(m.group(1)) if m else None
    m = re.search(r'export const HERO\s*(?::[^=]*)?=\s*\[', t)
    if not m:
        return end, []
    objs, sq, br, start = [], 1, 0, None
    for i in range(m.end(), len(t)):
        c = t[i]
        if c == '[':
            sq += 1
        elif c == ']':
            sq -= 1
            if not sq:
                break
        elif c == '{':
            if not br and sq == 1:
                start = i
            br += 1
        elif c == '}':
            br -= 1
            if not br and start is not None:
                objs.append(t[start:i + 1])
                start = None
    beats = []
    for o in objs:
        o = re.sub(r'poses\s*:\s*\[.*?\]', '', o, flags=re.S)
        a = re.search(r'\bfrom\s*:\s*([\d.]+|HERO_END)\s*[,}]', o)
        b = re.search(r'\bto\s*:\s*([\d.]+|HERO_END)\s*[,}]', o)
        if not a or not b or end is None:
            return end, None
        val = lambda s: end if s == 'HERO_END' else float(s)
        beats.append((val(a.group(1)), val(b.group(1))))
    return end, beats


def pauses(t):
    """v3 (23.11), кадры без героини: пауза между выходами 2–6 с, вместе — не больше половины ролика; кадр 0 (первые ~1,5 с) и
    последние ~2 с перед концовкой — с героиней; выходы не накладываются (иначе в кадре две героини)."""
    end, beats = _beats(t)
    if end is None:
        return ['heroine.ts: нет HERO_END']
    if beats is None:
        return ['heroine.ts: у выходов героини from и to пиши числами (или HERO_END) — по ним цех проверяет паузы']
    if not beats:
        return ['heroine.ts: нет ни одного выхода героини']
    beats.sort()
    out, gaps, cur = [], [], beats[0][1]
    if beats[0][0] > 0.05:
        gaps.append((0.0, beats[0][0]))
    for a, b in beats[1:]:
        if a < cur - 0.06:
            out.append(f'выходы героини наложились около {a:.2f} с — в кадре будут две героини: пиши встык (to = from следующего) '
                       'или с паузой 2–6 с')
        elif a - cur >= 0.06:
            gaps.append((cur, a))
        cur = max(cur, b)
    if cur < end - 0.05:
        gaps.append((cur, end))
    for a, b in gaps:
        if a < 1.5:
            out.append(f'кадр 0 и первые ~1,5 с — с героиней, а её нет на {a:.2f}–{b:.2f} с')
        elif b > end - 1.8:
            out.append(f'последние ~2 с перед концовкой ({end:.2f} с) — с героиней, а её нет на {a:.2f}–{b:.2f} с')
        elif b - a < 1.8:
            out.append(f'пауза героини {a:.2f}–{b:.2f} с короче 2 с — она мигает: делай встык или паузу 2–6 с')
        elif b - a > 6.5:
            out.append(f'пауза героини {a:.2f}–{b:.2f} с длиннее 6 с — верни её хотя бы на одну фразу')
    off = sum(b - a for a, b in gaps)
    if off > end / 2 + 0.3:
        out.append(f'без героини {off:.1f} с из {end:.1f} — больше половины ролика: верни её')
    return out


def always_on(t):
    """Откат 24.11 (LEAN): героиня в кадре весь ролик — выходы встык от 0 до HERO_END, без пауз и наложений."""
    end, beats = _beats(t)
    if end is None:
        return ['heroine.ts: нет HERO_END']
    if beats is None:
        return ['heroine.ts: у выходов героини from и to пиши числами (или HERO_END) — по ним цех проверяет, что она весь ролик сбоку']
    if not beats:
        return ['heroine.ts: нет ни одного выхода героини']
    beats.sort()
    out, cur = [], beats[0][1]
    if beats[0][0] > 0.05:
        out.append(f'героиня весь ролик сбоку: первый выход — с 0, а не с {beats[0][0]:.2f} с')
    for a, b in beats[1:]:
        if a < cur - 0.06:
            out.append(f'выходы героини наложились около {a:.2f} с — в кадре будут две героини: пиши встык (to = from следующего)')
        elif a - cur >= 0.06:
            out.append(f'героиня пропадает на {cur:.2f}–{a:.2f} с: в этом заказе она весь ролик сбоку — пиши выходы встык '
                       '(to = from следующего)')
        cur = max(cur, b)
    if cur < end - 0.05:
        out.append(f'героиня весь ролик сбоку: последний выход кончается на {cur:.2f} с, а должен на HERO_END ({end:.2f} с)')
    return out


def final_segment(run, at, out_path):
    """The studio's ending rendered on the voice clock ×1.0 from `at` to the end: a studio episode with one empty title scene
    and the final scene from the word nearest `at`. Returns the frame count of out_path."""
    import studio_graphics as S
    slug = run.slug
    S.prepare(run, v2=True)   # episodes/<slug>/ of the studio (order.json, words at ×S.SPEED, factory-init --v2)
    ep = STUDIO_G / 'episodes' / slug
    rows = S.words(run)       # (n, s, e, w) on the voice clock ×1.0
    (ep / 'order' / 'words.txt').write_text(''.join(f'{n}\t{s:.3f}\t{e:.3f}\t{w}\n' for n, s, e, w in rows), encoding='utf-8')
    order = json.loads((ep / 'order' / 'order.json').read_text(encoding='utf-8'))
    order['voice_end_s'] = round(rows[-1][2], 3)
    order['total_s'] = round(rows[-1][2] + S.TAIL, 3)
    order['speed'] = 1.0
    (ep / 'order' / 'order.json').write_text(json.dumps(order, ensure_ascii=False, indent=1), encoding='utf-8')
    k = min(range(len(rows)), key=lambda i: abs(rows[i][1] - at))
    (ep / 'spec.ts').write_text(f"""// Концовка «Студии» для заказа скила с героиней (23.11): одна пустая сцена и финал шаблона. Время — голос ×1.0.
import {{ defineSpec }} from "../../studio/spec/spec";

export const SPEC = defineSpec({{
  persistent: [],
  scenes: [
    {{ cut: 0, kind: "title", idea: "—", main: "pad", hero: "none", pieces: [{{ id: "pad", kind: "title", what: "пусто", box: [0, 0, 100, 100] }}], events: [] }},
    {{ cut: {k}, kind: "final", idea: "финал", main: "pad", hero: "none", pieces: [], events: [] }},
  ],
}});

export const CUTS: number[] = SPEC.scenes.map((s) => s.cut).sort((a, b) => a - b);
""", encoding='utf-8')
    p = subprocess.run(['node', 'scripts/factory-init.mjs', slug, '--v2'], cwd=str(STUDIO_G),
                       capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise RuntimeError('концовка «Студии»: factory-init: ' + (p.stderr or p.stdout)[-300:])
    # 26.11: шаблон v2 ставит героиню по пояс (HERO_FRAME); у ролика, начатого в рост, концовка тоже в рост
    sc = ep / 'scenes.tsx'
    t = _read(sc)
    if not waist_for(SKILL_STUDIO / 'videos' / slug) and 'export const HERO_FRAME = HERO_WAIST;' in t:
        sc.write_text(t.replace('export const HERO_FRAME = HERO_WAIST;',
                                'export const HERO_FRAME = { top: HERO.top, h: HERO.h };   // ролик скила в рост (начат до 26.11)'), encoding='utf-8')
    fl = ep / 'Film.tsx'
    t = _read(fl)
    if not waist_for(SKILL_STUDIO / 'videos' / slug) and 'bottom={CAP_WAIST}' in t:   # и субтитр на прежней высоте
        fl.write_text(t.replace('bottom={CAP_WAIST}', 'bottom={1580}'), encoding='utf-8')
    f0 = max(0, int(round(rows[k][1] * 30)) - 2)
    f1 = int((rows[-1][2] + S.TAIL) * 30) - 1
    p = subprocess.run(['bash', str(FINAL_SH), slug, str(f0), str(f1), str(out_path)], capture_output=True, text=True, timeout=3600)
    if p.returncode or not Path(out_path).is_file():
        raise RuntimeError('концовка «Студии»: рендер: ' + (p.stderr or p.stdout)[-400:])
    return f0, f1, rows[k][1]


def splice(run, skill_mp4, total, renders):
    """broll.partial.mp4: the skill's picture up to the ending, then the studio's ending (same clock ×1.0)."""
    tr = run.load('broll/timing-resolved.json')
    last = run.load('script/lite-plan.json')['scenes'][-1]
    at = tr['scenes'][last['id']]['start']
    part = renders / 'studio-final.mp4'
    f0, f1, t_final = final_segment(run, at, part)
    cut = f0 / 30
    work = renders / 'broll.partial.mp4'
    # наплыв 0,3 с: первые кадры финала «Студии» почти пустые (надпись и героиня только входят) — встык цех принял бы их
    # за пустой кадр; с наплывом картинка скила уходит, пока финал собирается
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(skill_mp4), '-i', str(part), '-filter_complex',
                    f'[0:v]trim=0:{cut + 0.3:.3f},setpts=PTS-STARTPTS,fps=30[a];[1:v]setpts=PTS-STARTPTS,fps=30,'
                    f'tpad=stop_mode=clone:stop_duration=2[b];[a][b]xfade=transition=fade:duration=0.3:offset={cut:.3f}[x];'
                    f'[x]trim=0:{total + 0.2:.3f}[v]',
                    '-map', '[v]', '-c:v', 'libx264', '-crf', '17', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-r', '30', '-an', str(work)],
                   check=True)
    run.log('skill-heroine-final', at=round(at, 3), word_at=round(t_final, 3), frames=[f0, f1])
    return work


# ---------- обложка «Студии» (владелец 23.11: «11» — обложка как у «Студии») ----------
# Агент скила в своей же сессии (концовка склеена, ролик у него в голове) пишет cover.tsx эпизода «Студии» этого заказа —
# episodes/<slug>/ уже сделала концовка (final_segment): героиня крупно с эмоцией в позе, которой не было на трёх прошлых
# обложках аккаунта (cover-pose.mjs «Студии»), заголовок 2–4 слова, карточка с главным предметом ролика. Рендер —
# scripts/factory/cover.sh «Студии» → out/<slug>.cover.jpg; цех кладёт его в delivery/cover.jpg, и lite.cover свою обложку
# (фото из пула) уже не делает. Сбой обложки ролик не останавливает: тогда обложка цеха, как раньше.
SKILL_STUDIO = Path('/srv/video-factory/skill-studio')
COVER_DONE = 'ОБЛОЖКА ГОТОВА'
COVER_ROUNDS = 2
COVER_STATE = 'broll/skill-cover.json'
COVER_DRAFT_TITLE = 'lines={["Строка", "заголовка"]}'
COVER_DRAFT_CARD = 'const CoverObject: React.FC = () => <div style={{ position: "absolute", inset: 0, background: "#FBF8F3" }} />;'
COVER_TASK = """Ролик готов, цех склеил концовку «Студии». Последнее — обложка ролика, как у «Студии» (владелец 23.11): нарисованная
героиня крупно и с явной эмоцией, заголовок и карточка с главным предметом ролика. Обложка лежит в проекте «Студии», а не в
твоей папке: {g}/episodes/{slug}/cover.tsx (композиция cover-{slug}, кадр 1080×1920; сетка профиля режет его до 3:4 —
y 240–1680, всё важное там).

1. Позы. Прошлые обложки аккаунта и свободные позы (то же покажет `bash {g}/scripts/factory/cover-pose.sh {slug}`):
{poses}
   Как выглядит поза — {g}/public/heroines/{heroine}/<поза>.png.
2. Перепиши cover.tsx по его шапке (правишь только этот файл; компонент — {g}/src/lib/light/Cover.tsx):
   - фон WARM и место героини `host` не меняй: все позы нарисованы в одном кадре;
   - `pose` — одна из свободных, с эмоцией под смысл заголовка;
   - `label` — надзаголовок капсом в 2–4 слова: тема и инструмент («CLAUDE CODE · ЛИМИТ»);
   - `lines` (1–2 строки) и `accent` (одно слово курсивом под ними) — вместе заголовок 2–4 слова: обещание ролика, то, что
     зритель получит, а не повтор первой фразы;
   - `CoverObject` — карточка 560×420 с главным предметом этого ролика: тем, что держало ролик (окно, предмет мира, кусок
     интерфейса), крупно и узнаваемо, без мелкого текста. Бери пак «Студии»: `import {{…}} from "../../studio/blocks/Props"` —
     те же предметы, что у тебя в kit/studio/blocks (перечень — {g}/studio/MY-CATALOG.md, раздел «Готовые предметы»).
     Материалы заказа — `staticFile("{slug}/assets/order/…")` (github, logos, screens — те же файлы, что у тебя в
     public/assets/order), фото героини — `staticFile("pack/avatars/{heroine}.jpg")`. Печати, штампы и статьи не ставишь,
     пустую карточку не оставляешь.
3. `bash {g}/scripts/factory/cover.sh {slug}` — до строк «COVER-POSE ✓» и «ИТОГ … ✓». Открой лист {g}/out/covers/covers-360.jpg
   («как на телефоне», рядом кроп 3:4): заголовок читается, героиня его не закрывает, карточка не пустая и понятна с одного
   взгляда. Не так — поправь cover.tsx и запусти cover.sh снова.
Ролик и свои сцены больше не трогай. Закончи ответ строкой {done}."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def cover_allowed(slug, name):
    """Что агенту скила можно для обложки: читать эпизод, Cover, пак, позы и материалы «Студии», править только cover.tsx,
    запускать только cover-pose.sh и cover.sh своего заказа."""
    g = STUDIO_G
    reads = (f'episodes/{slug}/**', 'out/covers/**', f'out/{slug}.cover.jpg', 'src/lib/light/**', 'studio/blocks/**',
             'studio/MY-CATALOG.md', f'public/heroines/{name}/**', f'public/{slug}/**', 'public/pack/**')
    return ([f'Read(/{g}/{p})' for p in reads] + [f'{t}(/{g}/episodes/{slug}/cover.tsx)' for t in ('Edit', 'Write')]
            + [f'Bash(bash {g}/scripts/factory/{s}.sh {slug}:*)' for s in ('cover-pose', 'cover')])


def cover_poses(slug):
    """Подсказка cover-pose.mjs: позы трёх прошлых обложек аккаунта и свободные."""
    p = subprocess.run(['node', 'scripts/factory/cover-pose.mjs', slug, '--list'], cwd=str(STUDIO_G), capture_output=True,
                       text=True, timeout=120)
    return (p.stdout or p.stderr or '').strip()


def cover_pose(slug):
    code = STUDIO_G / 'episodes' / slug / 'cover.tsx'
    m = re.search(r'<Cover\b[^>]*?\bpose="([a-z-]+)"', code.read_text(encoding='utf-8'), re.S) if code.is_file() else None
    return m.group(1) if m else None


def cover_problems(slug):
    """Что цех проверяет в обложке сам: cover.tsx заполнен (не шаблон), поза — COVER-POSE «Студии», рендер cover.sh свежее
    cover.tsx (если нет — рендерит сам)."""
    code = STUDIO_G / 'episodes' / slug / 'cover.tsx'
    text = code.read_text(encoding='utf-8') if code.is_file() else ''
    if not text:
        return [f'нет {code}']
    out = []
    if COVER_DRAFT_TITLE in text:
        out.append('в cover.tsx остался заголовок шаблона «Строка заголовка» — напиши свой: 2–4 слова, обещание ролика')
    if COVER_DRAFT_CARD in text:
        out.append('карточка CoverObject пустая, как в шаблоне — поставь на неё главный предмет ролика')
    if out:
        return out
    p = subprocess.run(['node', 'scripts/factory/cover-pose.mjs', slug], cwd=str(STUDIO_G), capture_output=True, text=True,
                       timeout=120)
    if p.returncode:
        return [' '.join(((p.stderr or p.stdout or 'COVER-POSE ✗').strip().splitlines())[:3])]
    jpg = STUDIO_G / 'out' / f'{slug}.cover.jpg'
    if not jpg.is_file() or jpg.stat().st_mtime < code.stat().st_mtime:
        p = subprocess.run(['bash', 'scripts/factory/cover.sh', slug], cwd=str(STUDIO_G), capture_output=True, text=True,
                           timeout=1800)
        if p.returncode or not jpg.is_file() or jpg.stat().st_mtime < code.stat().st_mtime:
            return ['cover.sh не отрендерил обложку: ' + ' '.join((p.stdout + p.stderr).split())[-400:]]
    return []


def skill_thread(run):
    """Сессия агента скила этого заказа — из его последнего журнала agent/lite/skill-N.jsonl (когда run.threads пуст)."""
    import claude_run
    import codex_run
    logs = [p for p in (run.d / 'agent' / 'lite').glob('skill-*.jsonl') if re.fullmatch(r'skill-\d+\.jsonl', p.name)]
    if not logs:
        return None
    return claude_run.summarize(codex_run.read_events(max(logs, key=lambda p: p.stat().st_mtime_ns))).get('thread_id')


COVER_WINDOW_MIN = 20   # % окна 5 ч у аккаунта ролика: меньше — обложка уходит на свободный аккаунт (владелец 23.11)
COVER_INTRO = """Ты — агент графики скила audio-to-broll в новой сессии. Ролик заказа {slug} уже сделан (его делала другая сессия), твоя
задача здесь — только обложка. Что за ролик: текст голоса — videos/{slug}/order/narration.txt, раскадровка (сквозной образ и
сцены) — videos/{slug}/раскадровка.md, кадры готового ролика по ходу — лист videos/{slug}/cover-frames.jpg (открой его через Read).
Героиня ролика — {heroine}.

"""


def cover_account(run):
    """Владелец 23.11: «если ролики уперлись в лимит пусть продолжат в новых сессиях на трех свободных аккаунтах». Обложка всегда
    в новой сессии; когда у аккаунта ролика в окне 5 ч осталось меньше COVER_WINDOW_MIN % (или неделя на исходе, или он не
    отвечает), заказ переходит на свободный аккаунт по правилам «берёт новый ролик» — как часть 2 «Студии» (handed_from,
    handed_part). Сессии графики остаются первому аккаунту. Возвращает имя аккаунта обложки; сбой — None (свой аккаунт)."""
    try:
        import time as clock
        import claude_accounts
        import claude_run
        settings = claude_run.settings()
        configured = claude_accounts.accounts(settings)
        names = [a['name'] for a in configured]
        root, path = claude_accounts._assignment_path(settings, run.d)
        current = claude_accounts._read_assignment(path, root, names)
        if not current:
            return None
        own = current['account']
        row = claude_accounts.limit_readings(settings, [a for a in configured if a['name'] == own], check=True, force=True,
                                             timeout=45).get(own) or {}
        now, low = clock.time(), bool(row.get('error'))
        for kind, window in (row.get('windows') or {}).items():
            if not isinstance(window, dict) or not isinstance(window.get('used'), (int, float)):
                continue
            if isinstance(window.get('resets_at'), (int, float)) and window['resets_at'] <= now:
                continue
            left = 100.0 - window['used']
            if (kind == 'five_hour' and left < COVER_WINDOW_MIN) or (str(kind).startswith('seven_day') and left < 3):
                low = True
        if not low:
            run.log('skill-heroine-cover-account', account=own, kept=True)
            return own
        others = [a for a in configured if a['name'] != own]
        running = claude_accounts.running_units()
        readings = claude_accounts.limit_readings(settings, others, timeout=45)
        with claude_accounts._state(settings) as state:
            current = claude_accounts._read_assignment(path, root, names)
            if not current or current['account'] != own:
                return current['account'] if current else None
            choice = {}
            # 25.11: обложке хватает COVER_WINDOW_MIN окна — другой аккаунт выбирается с этим порогом, а не с порогом нового
            # ролика (90 %): ночью после автопилота таких не было, и ролик Лизы 26.11 18:00 ушёл со старой обложкой цеха.
            # Аккаунт, занятый другим роликом (Pro), обложку по-прежнему не берёт.
            rules = dict(claude_accounts.take_rules(settings), window_left_min=COVER_WINDOW_MIN, week_left_min=3, agy={})   # the cover numbers for agy too (owner 03.12 agy take rule)
            name = claude_accounts._choose(dict(settings, take_rules=rules), others, state, readings, choice,
                                           at_work=claude_accounts.videos_at_work(settings, running, skip=str(root)), waits={})
            if not name:
                run.log('skill-heroine-cover-account', account=own, kept=True, note='свободного аккаунта нет', choice=choice)
                return own
            stamp = clock.time()
            claude_accounts._write_assignment(path, {'job': str(root), 'account': name, 'assigned_at': stamp, 'handed_from': own,
                                                     'handed_at': stamp, 'handed_part': 'cover', 'choice': choice})
        run.log('skill-heroine-cover-account', account=name, handed_from=own, choice=choice)
        return name
    except Exception as e:  # noqa: BLE001 — обложка остаётся на своём аккаунте
        run.log('skill-heroine-cover-account', error=str(e)[:300])
        return None


def cover_frames(run):
    """Лист из 6 кадров готового ролика (до концовки) для агента обложки: ffmpeg, без Remotion."""
    video = run.d / 'broll' / 'renders' / 'broll.mp4'
    out = SKILL_STUDIO / 'videos' / run.slug / 'cover-frames.jpg'
    end, _ = _beats(_read(SKILL_STUDIO / 'videos' / run.slug / 'heroine.ts'))
    span = end or 30.0
    picks = [round(span * f, 2) for f in (0.08, 0.24, 0.4, 0.56, 0.72, 0.88)]
    inputs = []
    for t in picks:
        inputs += ['-ss', f'{t:.2f}', '-i', str(video)]
    graph = ''.join(f'[{i}:v]scale=360:640,setsar=1[f{i}];' for i in range(len(picks)))
    graph += ''.join(f'[f{i}]' for i in range(len(picks))) + f'hstack=inputs={len(picks)}[v]'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *inputs, '-filter_complex', graph, '-map', '[v]', '-frames:v', '1',
                    '-q:v', '3', str(out)], check=True, timeout=120)
    return out


def cover(run, extra, force=False):
    """Обложка «Студии» заказа скила с героиней (владелец 23.11) — в новой сессии агента скила (tag skill-cover): короткая сессия
    дешевле продолжения огромной сессии графики и может уйти на свободный аккаунт (cover_account). Цех проверяет и рендерит.
    True — out/<slug>.cover.jpg готов и проверен. Ошибки не выпускает наружу: обложка ролик не останавливает."""
    slug = run.slug
    jpg = STUDIO_G / 'out' / f'{slug}.cover.jpg'
    if (run.load(COVER_STATE, {}) or {}).get('ok') and jpg.is_file():
        return True
    if not force and not run.cover_enabled():
        return False
    state = {'ok': False, 'at': _now()}
    try:
        if not (STUDIO_G / 'episodes' / slug / 'cover.tsx').is_file():
            raise RuntimeError(f'нет episodes/{slug}/cover.tsx «Студии» — концовка ещё не склеена')
        name = heroine_name(run)
        state['account'] = cover_account(run)
        cover_frames(run)
        claude = dict(extra, allowed=list(extra.get('allowed') or []) + cover_allowed(slug, name))
        poses = '\n'.join('   ' + line for line in (cover_poses(slug) or '—').splitlines())
        prompt = (COVER_INTRO.format(slug=slug, heroine=name)
                  + COVER_TASK.format(g=STUDIO_G, slug=slug, heroine=name, poses=poses, done=COVER_DONE))
        thread, problems = None, ['агент не ответил']
        for attempt in range(1, COVER_ROUNDS + 1):
            run.agent('skill-cover', prompt, cwd=str(SKILL_STUDIO), timeout=3600, thread=thread, claude_extra=claude)
            thread = run.threads.get('skill-cover') or thread
            problems = cover_problems(slug)
            run.log('skill-heroine-cover', round=attempt, pose=cover_pose(slug), problems=problems[:6])
            if not problems:
                break
            prompt = ('Проверка цеха: обложка не принята. Исправь cover.tsx и снова запусти cover.sh:\n- ' + '\n- '.join(problems)
                      + f'\nЗакончи ответ строкой {COVER_DONE}.')
        state.update(ok=not problems, problems=problems, pose=cover_pose(slug))
    except Exception as e:  # noqa: BLE001 — обложка ролик не останавливает: тогда обложка цеха
        state.update(error=str(e)[:500])
        run.log('skill-heroine-cover', ok=False, error=str(e)[:300])
    (run.d / COVER_STATE).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
    return bool(state['ok'])


def mix_sound(run, work, total, lead=0.0):
    """Звук ролика: голос loudnorm −15 (work/voice-master.wav) + звуки и музыка через obr.mix_sfx (приглушение под голос,
    проверки маскировки цеха). Звук забивает речь — сначала тише на 5 дБ, не помогло — убрать; музыка мешает — gain_db,
    который подсказал цех. Правки — в broll/sfx.json и broll/music.json заказа. → (sfx, music) отчёты."""
    import obr as O
    d = run.d
    voice = work / ('voice-normal.wav' if lead else 'voice-master.wav')
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(d / 'voice' / 'narration.mp3'), '-af', 'loudnorm=I=-15:TP=-1.5:LRA=11',
                    '-ar', '48000', '-ac', '2', '-y', str(voice)], check=True, timeout=300)
    if lead:   # тишина перед голосом (24.11) — склейкой, не adelay (см. obr.build_sfx_bus)
        n = int(round(lead * 48000))
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(voice), '-filter_complex',
                        f'anullsrc=r=48000:cl=stereo,atrim=end_sample={n},aformat=sample_fmts=fltp:channel_layouts=stereo[z];'
                        '[0:a]aformat=sample_fmts=fltp:channel_layouts=stereo[v];[z][v]concat=n=2:v=0:a=1[o]',
                        '-map', '[o]', '-ar', '48000', '-ac', '2', '-y', str(work / 'voice-master.wav')], check=True, timeout=300)
    quieter = set()
    for attempt in range(6):
        try:
            return O.mix_sfx(d, work, total, lead=lead)
        except O.Fail as e:
            music = O.load(d / 'final' / 'music-masking.json', {})
            masked = O.load(d / 'final' / 'sfx-masking.json', {}).get('masking_failures') or []
            if attempt < 5 and music.get('suggested_gain_db') is not None:
                m = O.load(d / 'broll' / 'music.json', {})
                m['gain_db'] = music['suggested_gain_db']
                O.dump(d / 'broll' / 'music.json', m)
                (d / 'final' / 'music-masking.json').unlink(missing_ok=True)
                run.log('skill-heroine-sound', music_gain_db=m['gain_db'])
                continue
            sfx = O.load(d / 'broll' / 'sfx.json', {})
            cues = sfx.get('cues') or []
            bad = {r.get('n') for r in masked if isinstance(r.get('n'), int) and r['n'] < len(cues)}
            if attempt < 5 and bad:
                if bad - quieter:
                    for i in bad - quieter:
                        cues[i]['gain_db'] = round(float(cues[i].get('gain_db') or 0) - 5, 1)
                    quieter |= bad
                    run.log('skill-heroine-sound', sfx_quieter=sorted(bad))
                else:
                    sfx['cues'] = [c for i, c in enumerate(cues) if i not in bad]
                    run.log('skill-heroine-sound', sfx_dropped=sorted(bad))
                O.dump(d / 'broll' / 'sfx.json', sfx)
                (d / 'final' / 'sfx-masking.json').unlink(missing_ok=True)
                continue
            raise RuntimeError('звук ролика: ' + str(e)[:400])
    raise RuntimeError('звук ролика: проверки маскировки не сошлись')


def deliver(run):
    """Выдача ролика «скил + героиня» без сборки цеха (23.11 вечер): obr assemble построен вокруг ведущей (нормализация аватара,
    вырезка фона ~0,9 с на кадр, синхрон губ по её файлу) и без неё не собирает («Нет файла: paid/avatar.json»). Как у «Студии»:
    картинка — broll/renders/broll.mp4 (скил + концовка «Студии», проверка пустых кадров уже прошла), звук — голос loudnorm −15
    и звуки с музыкой через obr.mix_sfx (приглушение под голос, проверки маскировки), затем delivery/final.mp4, копия ×SPEED (1,05 с 24.11)
    obr.speed_copy под именем final-x1.15.mp4 (его публикует сеть; настоящая скорость — review.json → speed.factor) и review.json."""
    import obr as O
    d, dl = run.d, run.d / 'delivery'
    published = f'final-x{O.DELIVERY_SPEED}.mp4'   # имя, которое берёт network/producer.py, какая бы ни была скорость
    done = (O.load(dl / 'review.json', {}) or {}) if (dl / 'review.json').is_file() else {}
    if (dl / 'final.mp4').is_file() and (dl / published).is_file() and (done.get('speed') or {}).get('factor') == SPEED \
            and done.get('lead_frames') == LEAD_FRAMES:
        return
    video = d / 'broll' / 'renders' / 'broll.mp4'
    work = d / 'final' / 'skill-heroine'
    work.mkdir(parents=True, exist_ok=True)
    # владелец 24.11: первый кадр стоит LEAD_FRAMES кадров под музыку, голос и вся картинка после него — позже на столько же
    lead = LEAD_FRAMES / 30
    total = O.video_info(video)['duration'] + lead
    sfx_report, music_report = mix_sound(run, work, total, lead)
    mixed = work / 'final.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(video), '-i', str(work / 'narration-master.wav'),
                    '-filter_complex', f'[0:v]tpad=start={LEAD_FRAMES}:start_mode=clone,fps=30[v];[1:a]apad[a]',
                    '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-crf', '12', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-r', '30',
                    '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
                    '-t', f'{total:.3f}', '-movflags', '+faststart', str(mixed)], check=True, timeout=900)
    dl.mkdir(exist_ok=True)
    final = dl / 'final.mp4'
    part = dl / 'final.partial.mp4'
    shutil.copyfile(mixed, part)
    os.chmod(part, 0o644)
    os.replace(part, final)
    video_sha = O.sha(final)
    info = O.video_info(final)
    job = run.load('job.json', {}) or {}
    record = {'video_sha256': video_sha, 'edition': None, 'delivered_at': _now(), 'source': 'skill-heroine',
              'qa': {'gate': 'skill-heroine', 'checks': 'проверка цеха графики скила (skill-check) и пустых кадров B-roll; '
                     'звук — obr.mix_sfx с проверкой маскировки', **{k: info.get(k) for k in ('duration', 'fps', 'frames', 'width', 'height')}},
              'critics': {}, 'sfx': O.load(d / 'broll' / 'sfx-resolved.json', {}) or None,
              'music': {k: v for k, v in (music_report or {}).items() if k != 'rows'} or None,
              'paid': {'voice': O.load(d / 'paid' / 'voice.json', {}), 'avatar': {}},
              'owner_acceptance': 'pending', 'created_at': job.get('created_at'), 'speed': None,
              'lead_frames': LEAD_FRAMES, 'lead_s': round(lead, 3)}
    O.dump(dl / 'review.json', record)
    O.event(d, 'deliver', sha256=video_sha, edition=None, source='skill-heroine')
    record['speed'] = O.speed_copy(d, final, None, None, factor=SPEED, name=published)
    O.dump(dl / 'review.json', record)
    run.log('finish', step='deliver', source='skill-heroine', duration=round(info.get('duration') or 0, 2),
            sfx=len((sfx_report or {}).get('rows') or []) if isinstance(sfx_report, dict) else None)


def finish_copy(run):
    """27.11: ноутбук упал, пока делалась копия ×SPEED (Лиза video-4): final.mp4 и review.json уже есть, копии для сети нет.
    Доделать только её — без нового сведения звука, под тем же именем, что берёт сеть, с той же скоростью, что deliver().
    Если review.json не тот (упал раньше) — выдача целиком заново через deliver()."""
    import obr as O
    dl = run.d / 'delivery'
    final = dl / 'final.mp4'
    record = (O.load(dl / 'review.json', {}) or {}) if (dl / 'review.json').is_file() else {}
    if record.get('video_sha256') != O.sha(final) or record.get('lead_frames') != LEAD_FRAMES:
        run.log('finish', step='deliver-again', why='final.mp4 без своего review.json')
        return deliver(run)
    published = f'final-x{O.DELIVERY_SPEED}.mp4'
    record['speed'] = O.speed_copy(run.d, final, record.get('speed'), None, factor=SPEED, name=published)
    O.dump(dl / 'review.json', record)
    run.log('finish', step='speed-copy', factor=SPEED, why='копия для сети после сбоя')


def cover_out(run):
    """Готовую обложку «Студии» — в выдачу (delivery/cover.jpg + cover.json): сеть берёт её (media_prep), lite.cover свою
    уже не делает. Возвращает sha256 положенного файла или None, если обложки «Студии» нет."""
    jpg = STUDIO_G / 'out' / f'{run.slug}.cover.jpg'
    state = run.load(COVER_STATE, {}) or {}
    if not state.get('ok') or not jpg.is_file():
        return None
    dl = run.d / 'delivery'
    dl.mkdir(exist_ok=True)
    part = dl / '.cover.jpg.part'
    shutil.copyfile(jpg, part)
    os.chmod(part, 0o644)
    os.replace(part, dl / 'cover.jpg')
    (dl / 'cover.json').write_text(json.dumps({'ok': True, 'source': 'studio-graphics', 'via': 'skill-heroine', 'file': 'cover.jpg',
                                               'pose': state.get('pose'), 'at': _now()}, ensure_ascii=False, indent=2),
                                   encoding='utf-8')
    sha = hashlib.sha256((dl / 'cover.jpg').read_bytes()).hexdigest()
    run.log('skill-heroine-cover-out', pose=state.get('pose'), sha256=sha[:16])
    return sha


# ---------- v4, 23.11 вечер: подписи «Студии», верх без лишних окон, пак без файлов и документов ----------
# Владелец по первым кадрам трёх роликов: «субтитры по стилистике должны быть как в студии», «почему вверху почти одни окна
# (файлы это те же самые окна с текстом)», «я же говорил какие окна допустимы вверху: гитхаб/клод/гпт/реальные вставки/окна
# браузера если они подходят по смыслу, остальное графика мультика», «если там подключены паки где файлы/документы отключи их».
PACK_OFF_NOTE = ('> Отключены владельцем 23.11 (файлы и документы — «те же окна с текстом»): папка, файлы, бумага и листы, лист '
                 'документа, Таблицы и Документы, карточки; 24.11 («перенеси в запреты») — комок бумаги и урна, бирка, наклейка, плашка, '
                 'пропуск и билет, отметки ✓ ✕ ! ?. Из Props.ts они убраны, их не ставишь.\n\n')
TEXT_LIB = ('index.ts', 'Caption.tsx', 'layout.tsx', 'styles.tsx')
CAPTIONS_TSX = MARK + """
// Подписи как в «Студии» (владелец 23.11: «субтитры по стилистике должны быть как в студии»): CaptionPad «Студии» по словам голоса —
// группы до 4 слов / 21 знака, подложка внизу (низ y 1580), сказанные слова темнеют, ключевое слово в рамке. Ключевые слова —
// номера слов в ../../subkeys.ts (KEY_IDX). Только до концовки цеха (HERO_END): там свои подписи «Студии». Файл пишет цех.
import React from 'react';
import {CaptionPad} from './CaptionPad';
import {makeGroups} from './text';
import type {CapWord} from './text';
import {RAW} from './words';
import {KEY_IDX} from '../../subkeys';
import {HERO_END} from '../../heroine';

const WORDS: CapWord[] = RAW.filter(([, s]) => s < HERO_END - 0.05).map(([w, s, e], i) => ({w, s, e, key: KEY_IDX.includes(i)}));
const GROUPS = makeGroups(WORDS, {maxChars: 21, maxWords: 4});

export const StudioCaptions: React.FC = () => <CaptionPad words={WORDS} groups={GROUPS} />;
"""
SUBKEYS_TS = """// Ключевые слова подписей (как KEY_IDX у «Студии»): номера слов из words.txt (первая колонка), не больше одного на группу
// подписи, 3–6 на ролик — слово встанет в рамку. Пусто — без рамок.
export const KEY_IDX: number[] = [];
"""
SUBCAPTION_OFF = ('export const SubCaption: React.FC<{lines: Ln[]; out?: number; y?: number}> = () => null;'
                  '   // skill-heroine 23.11 вечер: подписи рисует цех — <StudioCaptions />, как в «Студии»\n')


def _read(path):
    try:
        return Path(path).read_text(encoding='utf-8')
    except OSError:
        return ''


WAIST_SWAP = [
    ('героиня аккаунта в полный рост, только сбоку, центра нет, в кадре весь ролик',
     'героиня аккаунта по пояс (голова ≈ y 1270, пояс у низа кадра), только сбоку, центра нет, в кадре весь ролик', 1),
    ('от y 740 до низа', 'от y 1240 до низа', 2),
    ('от y 80 на всю ширину до y 740, ниже — только своя часть',
     'от y 80 на всю ширину до y 1240 (владелец 26.11 поставил героиню по пояс: «так вроде место больше будет» — над ней место\n'
     '  графики, пустой полосы над её головой не оставляешь), ниже — только своя часть', 1),
    ('Графика — до y 1400: ниже подпись и ноги героини.', 'Графика — до y 1400: ниже подпись.', 1),
    ('подложка «Студии» внизу (низ y 1580)', 'подложка «Студии» внизу (низ y 1665 — 26.11 на 85 px ниже, героиня по пояс)', 1),
]


def waist_rules(text):
    for old, new, n in WAIST_SWAP:
        if text.count(old) != n:
            raise RuntimeError(f'скил с героиней: правила «по пояс» не сходятся с RULES_LEAN: «{old[:40]}»')
        text = text.replace(old, new)
    return text


def rules(run):
    """RULES + поправка владельца по этому ролику (job.json → skill_heroine_note), когда он смотрел его на ходу."""
    note = ((run.load('job.json', {}) or {}).get('skill_heroine_note') or '').strip()
    base = RULES_LEAN if LEAN else RULES
    if LEAN and waist_for(SKILL_STUDIO / 'videos' / run.slug):   # 26.11: ролик по пояс
        base = waist_rules(base)
    return base + (f'\n## Поправка владельца по этому ролику\n{note}\n' if note else '')


def pack_off(v):
    """Убрать из Props.ts ролика блоки файлов и документов (и у уже начатого ролика); сами файлы остаются — на бумагу опираются
    комок бумаги и конверт."""
    blocks = v / 'kit' / 'studio' / 'blocks'
    props = blocks / 'Props.ts'
    if not props.is_file():
        return
    lines = props.read_text(encoding='utf-8').splitlines()
    keep = [line for line in lines if not any(f'from "./{p}"' in line for p in PACK_OFF)]
    if len(keep) != len(lines):
        props.write_text('\n'.join(keep) + '\n', encoding='utf-8')
    for doc in ('CATALOG.md', 'PROPS.md'):
        f = blocks / doc
        if f.is_file() and 'Отключены владельцем 23.11' not in _read(f):
            f.write_text(PACK_OFF_NOTE + _read(f), encoding='utf-8')


def port_captions(v):
    """Подписи «Студии» в ролике скила: её text-библиотека и CaptionPad копией в kit/studio, слова голоса — kit/studio/words.ts,
    <StudioCaptions /> в Video.tsx над голосом; SubCaption набора больше ничего не рисует (и у уже начатого ролика)."""
    st = v / 'kit' / 'studio'
    text = st / 'text'
    if not (text / 'index.ts').is_file():
        text.mkdir(parents=True, exist_ok=True)
        for n in TEXT_LIB:
            shutil.copy2(STUDIO_G / 'src' / 'lib' / 'text' / n, text / n)
    pad = (STUDIO_G / 'studio' / 'blocks' / 'CaptionPad.tsx').read_text(encoding='utf-8')
    pad = (pad.replace('"../../src/lib/text/layout"', '"./text/layout"').replace('"../../src/lib/text"', '"./text"')
           .replace('"../../src/lib/core"', '"./core"'))
    if '../../src/' in pad:
        raise RuntimeError('скил с героиней: CaptionPad «Студии» берёт из движка то, чего нет в наборе скила')
    (st / 'CaptionPad.tsx').write_text(pad, encoding='utf-8')
    rows = []
    for line in _read(v / 'words.txt').splitlines():
        c = line.split('\t')
        if len(c) >= 4:
            rows.append([c[3].strip(), round(float(c[1]), 3), round(float(c[2]), 3)])
    (st / 'words.ts').write_text('// skill-heroine 23.11: слова голоса заказа (words.txt, часы ×1,0) для подписей «Студии». Не правь.\n'
                                 'export const RAW: [string, number, number][] = ' + json.dumps(rows, ensure_ascii=False) + ';\n',
                                 encoding='utf-8')
    caps = CAPTIONS_TSX
    if waist_for(v):   # 26.11 владелец: «лучше тогда уж ниже опустить на 70» — подложка низом на 1665 (затем «Да, 85») (CAP_WAIST «Студии»)
        caps = caps.replace('<CaptionPad words={WORDS} groups={GROUPS} />', '<CaptionPad words={WORDS} groups={GROUPS} bottom={1665} />')
        if 'bottom={1665}' not in caps:
            raise RuntimeError('скил с героиней: подписи «по пояс» не встали в captions.tsx')
    (st / 'captions.tsx').write_text(caps, encoding='utf-8')
    if not (v / 'subkeys.ts').is_file():
        (v / 'subkeys.ts').write_text(SUBKEYS_TS, encoding='utf-8')
    ui = v / 'kit' / 'ui.tsx'
    t = _read(ui)
    m = re.search(r'export const SubCaption: React\.FC<\{lines: Ln\[\]; out\?: number; y\?: number\}> = \(\{lines, out, y = SUB_Y\}\) => \{'
                  r'.*?\n\};\n', t, re.S)
    if m:
        ui.write_text(t[:m.start()] + SUBCAPTION_OFF + t[m.end():], encoding='utf-8')
    vid = v / 'Video.tsx'
    t = _read(vid)
    if '<StudioCaptions' not in t:
        imp = "import {StudioCaptions} from './kit/studio/captions';"
        if imp not in t:
            anchor = "import {Heroine} from './kit/heroine';"
            t = t.replace(anchor, anchor + '\n' + imp, 1) if anchor in t else imp + '\n' + t
        audio = "{voice ? <Audio src={staticFile('vo.wav')} /> : null}"
        at = t.find(audio) if audio in t else t.rfind('</AbsoluteFill>')
        if at < 0:
            raise RuntimeError('скил с героиней: в Video.tsx нет места для подписей «Студии»')
        start = t.rfind('\n', 0, at) + 1
        indent = re.match(r'[ \t]*', t[start:at]).group(0) or '\t\t'
        t = t[:start] + indent + '<StudioCaptions />\n' + t[start:]
        vid.write_text(t, encoding='utf-8')


def windows_share(v):
    """«Проверка ролика» в конце раскадровки: все окна (всё, где читается текст) — не больше 30 % до HERO_END (владелец 23.11)."""
    end, _ = _beats(_read(v / 'heroine.ts'))
    rows, inside = [], False
    for line in _read(v / 'раскадровка.md').splitlines():
        if line.startswith('#'):
            inside = 'проверка ролика' in line.lower()
            continue
        if inside and line.strip().startswith('|'):
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if not all(re.fullmatch(r':?-+:?', c) for c in cells if c):
                rows.append(cells)
    if len(rows) < 2:
        return ['в конце раскадровки нет «Проверки ролика»: таблица «сцена — секунды — окно или сценка — какое окно»; окно — всё, '
                'где читается текст']
    head = [c.lower() for c in rows[0]]
    kind = next((i for i, h in enumerate(head) if 'окно' in h and 'сценк' in h), None)
    secs = next((i for i, h in enumerate(head) if 'секунд' in h or 'время' in h), None)
    if kind is None or secs is None or not end:
        return []
    total = 0.0
    for r in rows[1:]:
        if len(r) > max(kind, secs) and 'окно' in r[kind].lower():
            m = re.search(r'(\d+(?:[.,]\d+)?)\s*[–—-]\s*(\d+(?:[.,]\d+)?)', r[secs])
            if m:
                total += max(0.0, float(m.group(2).replace(',', '.')) - float(m.group(1).replace(',', '.')))
    if total > 0.3 * end + 0.5:
        return [f'окна (всё, где читается текст) — {total:.1f} с из {end:.1f} ({total / end:.0%}), больше 30 %: вверху мультик, окно '
                'только разрешённое (GitHub, чат Claude или ChatGPT, настоящая вставка, окно сайта) и только по смыслу фразы']
    return []


def check_v4(v):
    """Проверки v4 (23.11 вечер): подписи «Студии» на месте, отключённые блоки пака не взяты в обход Props.ts, доля окон."""
    out = []
    if '<StudioCaptions' not in _read(v / 'Video.tsx'):
        out.append('в Video.tsx нет <StudioCaptions /> — подписи «Студии» рисует цех, верни строку на место (над <Audio>)')
    code = '\n'.join(_read(p) for p in v.glob('*.tsx') if p.name not in ('Root.tsx',))
    direct = sorted(set(re.findall(r"kit/studio/blocks/(%s)['\"]" % '|'.join(PACK_OFF), code)))
    if direct:
        out.append('блоки пака отключены владельцем (23.11 — файлы и документы, 24.11 — комок, бирки, пропуск, отметки ✓ ✕): ' + ', '.join(direct)
                   + ' — покажи это мультиком или разрешённым окном')
    return out + windows_share(v)


# ---------- v6, 23.11 ночь: этап замысла (три замысла → судья → лучший), как в «Студии» v2 ----------
# Владелец по ролику Лизы: «графика объяснения (на бактериях я не думаю что это именно тот нужный замысел как показать и
# расставить всё) какая то очень странная вышла может туда поставим типо агента с этапами замысла который выбирает из 3 трех
# лучших?» → «да пересобери». Разбор 22.11: хит и брак одного дня различались только замыслом, а агент брал первый пришедший.
# Сессия skill-concept пишет три содержательно разных замысла (videos/<slug>/concepts.json), отдельная сессия skill-judge
# оценивает их рубрикой «Студии» (жёсткие отказы + баллы, videos/<slug>/concept-choice.json), код берёт лучший без отказов;
# доля окон замысла > 30 % — отказ кодом. Выбранный — videos/<slug>/concept.md и в задание агента графики.
# job.json → skill_concepts: false выключает этап у заказа.
CONCEPT_FIELDS = ('id', 'title', 'idea', 'core_action', 'frame0', 'arc', 'beats', 'windows', 'differs')
JUDGE_SCORES = ('clarity', 'action', 'script', 'real', 'feasible', 'fresh')
CONCEPT_DONE, JUDGE_DONE = 'ЗАМЫСЛЫ ГОТОВЫ', 'ВЫБОР ГОТОВ'
CONCEPT_ROUNDS = 2
CONCEPT_RULES = """Ты придумываешь, КАК показать текст этого ролика, — до раскадровки и кода. Владельца рядом нет: не спрашивай, решай сам.
Замысел решает больше всего остального: разбор 22.11 показал, что хит и брак одного дня, сделанные по одним правилам, различались
только замыслом.

Читаешь: videos/{slug}/order/narration.txt (текст), videos/{slug}/words.txt (секунды слов), videos/{slug}/order/sources.md и
videos/{slug}/order/assets.md (какой настоящий материал есть и под какую фразу) — и глазами 3–5 главных снимков из
videos/{slug}/public/assets/order/. Героиня — {heroine} (позы — videos/{slug}/public/heroine/*.png). Как устроен кадр этого режима —
раздел «Этот заказ» ниже: верх — мультик или разрешённое окно, бок — краб, героиня в своей полосе, подписи рисует цех.

Три **содержательно разных** замысла — три способа показать смысл, а не три формулировки одного: другое главное действие, другой
мир или другой ход. Например: «сам инструмент в деле на одном объекте до → после»; «то, что мешает зрителю, — понятным предметом,
который чинится по пунктам»; «краб-Claude делает настоящую работу, а героиня получает результат». Это не меню: твой лучший может
быть четвёртым видом.

Каждый замысел:
- **мультик, а не чтение**: смысл сцен несёт действие (кто что делает с чем и что от этого меняется), текст в кадре — то, что
  говорит голос, или одно-два слова; середина, которая держится на чтении заметок, ответов и списков, — брак;
- **показываешь прямо**: главный предмет — то, о чём говорит голос (сам инструмент, Claude-краб за работой, люди-героини,
  результат); не придумываешь пример, мир или сравнение, которых нет в тексте и материалах (владелец 23.11 о Лизе: «на бактериях
  я не думаю что это тот нужный замысел» — пример «клетка — митохондрия» агент придумал сам); тематический мир — только на фразе,
  где голос о нём говорит;
- **честный**: настоящее (страницы GitHub, интерфейс, клипы и снимки из материалов) на своих фразах, наше (краб, героиня, пак);
  цифр и фактов не выдумываешь;
- **окна** — только разрешённые (страница GitHub инструмента, чат Claude, чат ChatGPT, настоящая вставка, окно сайта, о котором
  голос) и только на своей фразе, до ~4 с; все вместе — не больше 30 % голоса; заметки, файлы, листы, документы, поиск, карточки
  с текстом — тоже окна, и в этом режиме их вверху нет;
- кадр 0 понятен без звука и связан с первой фразой; есть одно действие, которое развивается до финала, и финал отвечает на начало.

Сдаёшь videos/{slug}/concepts.json:
```json
{{ "text": "что говорит текст — одной фразой",
  "concepts": [
    {{ "id": "A", "title": "2–4 слова", "idea": "что зритель поймёт из картинки — одной фразой",
      "core_action": "какое действие идёт через ролик: кто что делает с чем",
      "frame0": "кадр 0 без звука: что видно сверху, у краба и у героини, и почему зритель узнаёт тему",
      "arc": {{ "start": "…", "middle": "как меняется", "end": "чем кончается — ответ на начало" }},
      "beats": [ {{ "words": "начало фразы", "shows": "что видно сверху и сбоку", "main": "главный предмет" }} ],
      "real": [ "файл из материалов → на какой фразе" ],
      "windows": [ {{ "what": "что за окно (из разрешённых)", "words": "на какой фразе", "sec": 2.5 }} ],
      "risks": [ "…" ], "differs": "чем способ показа отличается от двух других" }},
    {{ "id": "B", … }}, {{ "id": "C", … }} ] }}
```
beats — по каждой фразе текста. windows — каждое окно с секундами (цех сложит их сам: больше 30 % голоса — замысел отклонён).
Раскадровки, сцен и кода не пишешь. Закончи ответ строкой {done}."""
JUDGE_RULES = """Ты — отдельный взгляд до дорогой постановки. Оцениваешь три замысла из videos/{slug}/concepts.json одной рубрикой: как
увидит зритель с выключенным звуком и как увидит владелец. Замысел выбирает код по твоей оценке (сначала без жёстких отказов,
потом по сумме баллов), поэтому оценивай всех троих одинаково строго и пиши причины так, чтобы по ним можно было исправить.
Читаешь: videos/{slug}/order/narration.txt, videos/{slug}/order/assets.md (открой 2–3 главных снимка из
videos/{slug}/public/assets/order/), concepts.json. Устройство кадра этого режима — раздел «Этот заказ» ниже.

Жёсткие отказы — любой, и замысел не берётся:
1. «Не читается без звука»: по кадру 0 и середине зритель не поймёт, о чём речь.
2. «Перевод»: главный предмет — метафора, придуманный пример или чужой мир, который надо переводить (заправка = модели, стаканы =
   покупатели, клетка и митохондрия = заметки), а голос сам об этом мире не говорит.
3. «Неправда»: показывает то, чего нет в тексте и материалах, или противоречит фактам.
4. «Нет действия»: ролик держится на окнах и карточках, которые едут, множатся и получают галочку.
5. «Нечем показать»: нужен материал или результат, которого нет и который честно не собрать кодом.
6. «Читать, а не смотреть»: смысл ключевых сцен — в тексте, который голос не произносит (заметки, ответы чата, строки окон и
   списков); без чтения середина не понятна (владелец 23.11: «наглядный мультик… читать не надо ничего… А ЭТО ВАЖНО»).
7. «Ролик в окне»: основная площадка — окно, страница, заметка или сайт, а не мир, где краб и предметы крупно действуют; или окна
   не из разрешённых (страница GitHub инструмента, чат Claude, чат ChatGPT, настоящая вставка, окно сайта, о котором голос).

Баллы 0–2: clarity — понятно без звука и без чтения; action — одно ясное действие и его развитие до финала, финал отвечает на
начало, крупно действуют краб и предметы; script — каждая фраза получает свой показ; real — настоящее в кадре на своих фразах;
feasible — ставится нашим набором (краб, героиня сбоку, пак, окна из разрешённых) крупно, 2–3 куска в кадре; fresh — своё решение
под этот текст, а не шаблон.

Сдаёшь videos/{slug}/concept-choice.json:
```json
{{ "ratings": [
    {{ "id": "A", "hard_fails": [], "scores": {{ "clarity": 2, "action": 1, "script": 2, "real": 1, "feasible": 2, "fresh": 1 }},
      "why": "2–3 фразы: как это увидит зритель", "keep": [ "что в постановке сохранить" ], "fix": [ "что поправить" ] }},
    {{ "id": "B", … }}, {{ "id": "C", … }} ],
  "choice": "A" }}
```
hard_fails — номера и названия отказов словами («2. Перевод: …»). Замыслы не переписываешь и свой не придумываешь. Закончи ответ
строкой {done}."""


def concepts_on(run):
    """Этап замысла: до отката 24.11 — у всех, кроме skill_concepts: false; при LEAN — только у заказа с skill_concepts: true."""
    flag = (run.load('job.json', {}) or {}).get('skill_concepts')
    return on(run) and (flag is True if LEAN else flag is not False)


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def concepts_ok(v):
    """(data, None) — три замысла по схеме; (None, причина) — что исправить."""
    data = _json(v / 'concepts.json')
    cs = data.get('concepts') if isinstance(data, dict) else None
    if not isinstance(cs, list) or len(cs) != 3:
        return None, 'в concepts.json нужно ровно три замысла в списке concepts'
    ids = []
    for c in cs:
        miss = [f for f in CONCEPT_FIELDS if not c.get(f) and f != 'windows'] if isinstance(c, dict) else list(CONCEPT_FIELDS)
        if miss:
            return None, f'у замысла {c.get("id") if isinstance(c, dict) else "?"} нет полей: {", ".join(miss)}'
        if not isinstance(c.get('windows', []), list) or not isinstance(c.get('beats'), list):
            return None, f'у замысла {c["id"]}: windows и beats — списки'
        ids.append(str(c['id']))
    if len(set(ids)) != 3:
        return None, 'id замыслов должны быть разными'
    return data, None


def windows_sec(c):
    total = 0.0
    for w in c.get('windows') or []:
        try:
            total += float(w.get('sec') or 0)
        except (TypeError, ValueError, AttributeError):
            pass
    return total


def judge_ok(v, ids):
    data = _json(v / 'concept-choice.json')
    rows = data.get('ratings') if isinstance(data, dict) else None
    if not isinstance(rows, list) or {str(r.get('id')) for r in rows if isinstance(r, dict)} != set(ids):
        return None
    for r in rows:
        if not isinstance(r.get('scores'), dict) or not isinstance(r.get('hard_fails', []), list):
            return None
    return data


def concept_stage(run, extra):
    """Три замысла → судья → лучший (как «Студия» v2). Возвращает блок для задания агента графики; уже выбран — тот же блок.
    Ни один замысел за два круга не прошёл — RuntimeError (решает владелец, как в «Студии»)."""
    v = SKILL_STUDIO / 'videos' / run.slug
    chosen = v / 'concept.md'
    if chosen.is_file():
        return chosen.read_text(encoding='utf-8')
    name = heroine_name(run)
    end, _ = _beats(_read(v / 'heroine.ts'))
    voice = end or 30.0
    reasons = ''
    for round_n in range(1, CONCEPT_ROUNDS + 1):
        task = CONCEPT_RULES.format(slug=run.slug, heroine=name, done=CONCEPT_DONE) + (RULES_LEAN if LEAN else RULES)
        if reasons:
            task = (f'Второй круг: в прошлом круге судья отклонил все три замысла. Причины:\n{reasons}\nНапиши три новых замысла, '
                    'которые этих отказов не повторяют (videos/' + run.slug + '/concepts.json заново).\n\n' + task)
        tag = f'skill-concept-{round_n}'
        run.agent(tag, task, cwd=str(SKILL_STUDIO), timeout=2 * 3600, claude_extra=extra)
        data, why = concepts_ok(v)
        if why:
            run.agent(tag, f'concepts.json не принят цехом: {why}. Исправь файл и закончи ответ строкой {CONCEPT_DONE}.',
                      cwd=str(SKILL_STUDIO), timeout=3600, thread=run.threads.get(tag), claude_extra=extra)
            data, why = concepts_ok(v)
            if why:
                raise RuntimeError('замыслы: ' + why)
        ids = [str(c['id']) for c in data['concepts']]
        run.log('skill-heroine-concepts', round=round_n, ids=ids, titles=[c.get('title') for c in data['concepts']],
                windows=[round(windows_sec(c), 1) for c in data['concepts']])
        (v / 'concept-choice.json').unlink(missing_ok=True)
        jtag = f'skill-judge-{round_n}'
        run.agent(jtag, JUDGE_RULES.format(slug=run.slug, done=JUDGE_DONE) + (RULES_LEAN if LEAN else RULES), cwd=str(SKILL_STUDIO), timeout=3600,
                  claude_extra=extra)
        choice = judge_ok(v, ids)
        if choice is None:
            run.agent(jtag, f'concept-choice.json не записан или не по схеме (ratings — по одной оценке на каждый из {", ".join(ids)}). '
                      f'Запиши его и закончи ответ строкой {JUDGE_DONE}.', cwd=str(SKILL_STUDIO), timeout=3600,
                      thread=run.threads.get(jtag), claude_extra=extra)
            choice = judge_ok(v, ids)
            if choice is None:
                raise RuntimeError('судья замыслов не записал concept-choice.json по схеме')
        by_id = {str(c['id']): c for c in data['concepts']}
        rows = []
        for r in choice['ratings']:
            fails = list(r.get('hard_fails') or [])
            share = windows_sec(by_id[str(r['id'])]) / voice
            if share > 0.3:
                fails.append(f'7. Ролик в окне: окна замысла {share:.0%} голоса (цех считает по windows, можно 30 %)')
            score = sum(int(r['scores'].get(k) or 0) for k in JUDGE_SCORES if isinstance(r['scores'].get(k), (int, float)))
            rows.append({'id': str(r['id']), 'fails': fails, 'score': score, 'rating': r})
        ok = sorted([r for r in rows if not r['fails']], key=lambda r: (-r['score'], r['id'] != str(choice.get('choice'))))
        run.log('skill-heroine-judge', round=round_n, ranking=[(r['id'], r['score'], len(r['fails'])) for r in rows],
                pick=ok[0]['id'] if ok else None)
        if ok:
            best = ok[0]
            concept = by_id[best['id']]
            text = ('\n\n## Замысел этого ролика — выбран судьёй из трёх (владелец 23.11: «агент с этапами замысла, который выбирает '
                    'из трёх лучших»)\nСтроишь раскадровку и сцены по этому замыслу: его действие, кадр 0, развитие и финал. Что '
                    'судья велел сохранить — сохраняешь, что поправить — поправляешь. Другие два замысла не берёшь.\n```json\n'
                    + json.dumps({'concept': concept, 'judge': {k: best['rating'].get(k) for k in ('scores', 'why', 'keep', 'fix')}},
                                 ensure_ascii=False, indent=1) + '\n```\n')
            chosen.write_text(text, encoding='utf-8')
            run.log('skill-heroine-concept', chosen=best['id'], title=concept.get('title'), score=best['score'])
            return text
        reasons = '\n'.join(f'- {r["id"]} «{by_id[r["id"]].get("title")}»: ' + '; '.join(r['fails']) for r in rows)
    raise RuntimeError('ни один замысел двух кругов не прошёл судью — нужен владелец (videos/' + run.slug + '/concepts.json):\n'
                       + reasons[:700])
