# Набор компонентов

Всё время в секундах, координаты в пикселях кадра 1080×1920. Компоненты читают время сами через `useT()`, поэтому сцены пишутся как функции времени. Рядом с роликом лежит `videos/<slug>/kit/` — твоя копия набора. Правь её свободно: другие ролики и чаты её не видят. Импорты из сцен: `'./kit/ui'`, `'./kit/motion'`, `'./kit/acts'`, `'./kit/screens'`, `'./kit/real'`, `'./kit/logos'`, `'./kit/sfx'`.

Образцы кода лежат в студии: `src/example-rea/`, `src/mods*.tsx`, `src/scenes*.tsx`.

## ui — основа
- **Время:** `useT()`, `k(t,a,b,v0=0,v1=1,easing)` — интерполяция с зажимом; `pop(t,at,dur=.4,s=1.7)` — появление с перелётом; `wob(t,at,amp,freq,damp)` — затухающая отдача; `kf(t,[[t,v],…],easing)` — ключи; `mix`, `c01`; кривые `EO` (выход), `EIO`, `EI` (разгон, для падений).
- **`Scene`** `{id, from, to, enter, exit, dIn, dOut, drift, origin}` — показывает детей только в своём отрезке и делает стык. `enter`/`exit`: `none | blur | zoom | shrink | whipUp | whipDown | whipLeft | whipRight | dive | iris`. `origin` — точка для `dive` и `iris`. Соседние сцены перекрывай на длину стыка, иначе будет белый кадр. `id` уникален.
- **`CapShield`** — белая растяжка под подписью. Порядок слоёв: мир → `CapShield` → `Caption`.
- **`Caption`** `{y, out?, lines:[{size, weight, color, words}]}` и **`ws('слово@0.30 другое@0.58', {1:{c:C.coral, u:'brush'}})`**: у каждого слова обязательно своё `@время`. `_` в слове означает пробел, стили по индексу: `c` цвет, `u` `brush`/`scribble`, `b` вес. `out` — время ухода, не позже чем за 0,2 с до первого слова следующей подписи на этом месте. Высота подписи `CAP=230`, ключ при смене ставь на `CAP+64`.
- **`DotGrid`** `{cx, cy}` — сетка, первым слоем сцены.
- **`Win`** `{x,y,w,h, dark?, title?, browser?:{tab,url}, ghost?, glow?}` — окно macOS. `ghost` 1→0 проявляет окно из серого на 0,2–0,3 с.
- **Краб:** `Crab` (спрайт), **`CrabRig`** `{x, y — низ по центру, u — размер пикселя, eyes, arms:[l,r], walk, flip, hop, sq, hands, hideHands, under, children, color}`. `eyes`: `open blink squint happy left right down up wide tired`. `arms`: `mid | up | down | число`.
- **`Cursor`** `{x,y,clicks:[t…],op}`, **`Odo`** `{value,digits,size,vel}`, **`Asterisk`** `{size,rot,disc}`.
- **Детали:** `Check`, `Tile`, `Laurel`, `Medal`, `Confetti`, `Sparkle`, `Bolt`, `Pix` (пиксель-арт по строкам), `MagPix`, иконки `GitHubMark StarIcon DownIcon ShieldIcon SearchIcon FolderIcon HeartIcon`.

## motion — движение и отклик
- **`Cam`** `{keys:[[t,x,y,zoom],…], hits:[t…], amp}` — камера мира: точка (x,y) идёт в центр кадра. `hits` дают тряску на ударах. Подпись держи вне `Cam`.
- `shake(t,[…],amp)` — смещение для своей обёртки.
- `Rise` `{at,i,step,dist,dx}` — элемент списка входит из размытия со сдвигом. `Float` `{amp,speed,phase,tilt}` — фоновое покачивание.
- `Flash` `{x,y,at,r,color}`, `Burst` `{x,y,at,n,r0,r1,w,color}` — лучи (держи `r1-r0` до 100), `Dust` `{x,y,at,n,spread}`, `Ripple` `{x,y,at,r}`, `Speed` `{x,y,on,dir}` — линии скорости.
- `HandCircle` `{x,y,w,h,at}`, `HandArrow` `{d,at}`, `Marker` `{at}` — маркер за текстом, `Slap` `{x,y,at,rot}` — наклейка-штамп.
- Пути: `arc(t,a,b,[x0,y0],[x1,y1],h,e)` → `{x,y,p}` — полёт по дуге; `rectAt(t,a,b,r0,r1)` — один прямоугольник становится другим; `typed(s,t,a,b)` — печать строки.
- `AsteriskWipe` `{t0,peak,t1}`.

## acts — краб в действии
**`ClawdAct`** `{act, x, y, u, at, out?, s?, walk?, flip?, glow?, dur?, point?, rate?, prop?, instant?, shadow?}`. `instant` убирает поп-ин: так сцена меняет действие без скачка.

| act | что делает | `prop` | хорошо на словах |
|---|---|---|---|
| `carry` | несёт груз на голове, идёт | что несёт | принёс, перенёс, доставил |
| `push` | упирается, ноги бегут, пыль | что толкает | убрал, выгнал, сдвинул |
| `hammer` | бьёт молотком, искры (`rate` скорость) | | собрал, сломал, выбил |
| `sneak` | маска, мешок, крадётся | что торчит из мешка | украл, подсмотрел, чужое |
| `peek` | выглядывает из-за предмета | | появилось, следит |
| `think` | облако, через `dur` в нём идея | идея | придумал, понял |
| `point` | указывает, бегут стрелки | | вот, смотри |
| `type` | ноутбук, вылетает код | | пишет, правит |
| `read` | листает книгу | | читает, изучает |
| `paint` | кисть на мольберте (`dur`) | | дизайн, рисует |
| `sweep` | метёт с пылью | | убрать, чистка |
| `inspect` | шляпа, лупа | | проверяет, разбирает |
| `king` | корона, скипетр, `point` указывает | | главный, делит |
| `wave` `clap` `trophy` `jump` `scratch` `stamp` | машет, хлопает, кубок, прыжок, чешет голову с «?», печать коммита | | CTA, успех, вау, непонятно, утвердил |

Новое действие дописывай `case` в своём `kit/acts.tsx`. Если оно удачное, перенеси в мастер-набор скилла.

## screens — готовые заполненные экраны
- **`Term`** `{x,y,w,lines,maxBody,path,model,input:{text,a,b,sent},ghost,glow}` — Claude Code. `lines: {at?,kind,name,text}`, `kind`: `user tool sub ok add del plain`. Строки без `at` — история, они видны с первого кадра. Окно растёт с содержимым.
- **`RepoPage`** `{org,repo,about,stars,forks,license,commits,files:[{n,dir,msg,age}],hl,hlP,starOn}` — страница GitHub, клади в `Win` с `browser`. Данные только с настоящей страницы.
- **`Sheet`** `{cols,rows,at,step,formula,hl,accent,colW}` — таблица, `at` заполняет ячейки по очереди.
- **`CodeView`** `{lines,tabs,size,at,step,first,offset}` — редактор с подсветкой. Строка: текст или `{s,kind:'add'|'del'|'hl',at}`.
- **`AppShell`** `{side,active,accent,sideBg}` + **`Thumb`** `{w,h,seed,kind:'photo'|'chart'|'ui'}` — любой продукт. `Thumb` вместо серого блока.
- **`ClaudeChat`** `{msgs:[{at,who,text,card}],input}` — чат Claude.
- **`CommentsPanel`** `{x,y,word,a,sent}` — финальный призыв.

## real — настоящие вещи (с 31.10, главный источник отделки)
Значки и картинки сначала скачай: `python scripts/fetch_assets.py <slug> si:adobephotoshop gh:storytold/photocraft avatar:storytold shot:demo.jpg=<адрес>`. Значки Simple Icons дописываются в `kit/brands.ts`, картинки ложатся в `public/assets/`. Если значок не скачался, ищи другой источник, по памяти не рисуй.
- `Brand {id,s,variant?,color?}` — значок бренда по имени Simple Icons. `tile` — плитка приложения Adobe (тёмный фон, цветные буквы, выбирается сам), `glyph` — знак на белой плитке, `mark` — один знак. Несказанный `id` рисуется красной плашкой «нет …», чтобы не уйти в рендер.
- `AppImg {src,s}` — иконка-картинка из `public/assets` со скруглением и тенью.
- `Shot {src,x,y,w,aspect,title}` — настоящий скриншот в окне. Лучше любого нарисованного интерфейса.
- `Flip {p,w,h,front,back,axis}` — переворот предмета в другой: значок → копия, плашка «по подписке» → «бесплатно», окно → окно копии.
- `Label {x,y,w,title,sub}` — подпись под предметом.
Образец всех: `src/example-ps/scenes.tsx`.

## logos
`AnthropicWord {h}`, `Mark {k:'cursor'|'gemini'|'openai'|'x'|'adobe'|'rea', s, color}` — настоящие значки, `GitLogo`, `ReactLogo`, `TSBadge`, `CSSBadge`, `JSONBadge`, `MDBadge`, `FileIcon {name}`, `FigmaLogo`, `ModIcon {kind}`, `ModChip`. У модов обычно нет официального лого: добавь `kind` с двумя цветами и простым символом сути.

## sfx
`Sfx {events}`, `Ev = [файл, время, громкость]`, `typing(a,b,шаг)`. Файлы: `whoosh` (пик через ~0,24 с, ставь на t−0,22), `pop`, `click`, `tick`, `ding`, `buzz`, `thud`. Громкость 0,15–0,4, голос всегда сверху.

## Картинки владельца
`public/crabs/*.png` — крабы-костюмы владельца. Новые готовь `scripts/clean_crabs.py`.

## Чего в наборе ролика нет
В копию ролика идёт только техника: подписи, переходы, камера, краб, окна, настоящие значки и звук. Файлы `backdrops`, `props`, `parts`, `widgets` лежат в студии в `src/` только потому, что на них держатся старые образцы. В ролик они не копируются и не подключаются.

Декорацию и реквизит каждой сцены рисуй с нуля под её фразу, прямо в `scenes*.tsx`. Причина: чаты собирали сцены из готовых деталей (копир, ящик с цепью, полки), и ролики выходили конструктором. Первый удачный ролик был нарисован без всякого набора.
