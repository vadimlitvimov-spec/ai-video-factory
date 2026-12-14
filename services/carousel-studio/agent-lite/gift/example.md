5 наборов скиллов, которые превращают Claude в целую команду, — и все ссылки из карусели.

1. [Humanizer](https://github.com/blader/humanizer) — живой текст вместо «нейросетевого»

Вставляешь абзац, который написала нейросеть, и пишешь `/humanizer:humanizer`. Скилл находит штампы ИИ, переписывает текст, показывает, что всё ещё звучит искусственно, и выдаёт финальную версию. Смысл и факты не меняет.

```
/plugin marketplace add blader/humanizer
/plugin install humanizer@humanizer
```

Нужен Claude Code 2.1.142 или новее.

2. [Document Skills от Anthropic](https://github.com/anthropics/skills) — официальные скиллы для файлов

Учат Claude работать с Word, Excel, PowerPoint и PDF. Достаточно назвать скилл в запросе: «возьми PDF-скилл и вытащи поля формы из анкеты.pdf» — и поля готовы без ручного копирования.

```
/plugin marketplace add anthropics/skills
/plugin install document-skills@anthropic-agent-skills
```

3. [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) — дизайнер прямо в терминале

Просишь «сделай лендинг для моего сервиса». Скилл сначала собирает дизайн-систему — цвета, шрифты, отступы, — а потом делает страницу по ней, а не наугад.

```
/plugin marketplace add nextlevelbuilder/ui-ux-pro-max-skill
/plugin install ui-ux-pro-max@ui-ux-pro-max-skill
```

Для поиска по стилям нужен Python 3.

4. [Marketing Skills](https://github.com/coreyhaines31/marketingskills) — маркетолог на все задачи

Тексты для сайта, SEO, реклама, письма, цены и аналитика в одном наборе. Пишешь «помоги поднять конверсию этой страницы» — и Claude сам берёт нужный скилл.

```
/plugin marketplace add coreyhaines31/marketingskills
/plugin install marketing-skills
```

5. [last30days](https://github.com/mvanhorn/last30days-skill) — что люди обсуждали за месяц

Пишешь `/last30days` и тему или имя. Скилл параллельно ищет по Reddit, X, YouTube, Hacker News, GitHub и другим площадкам и собирает одну сводку со ссылками на источники — по тому, что людям реально зашло.

```
/plugin marketplace add mvanhorn/last30days-skill
/plugin install last30days
```

Reddit, Hacker News и GitHub работают сразу, для X, YouTube и остальных нужны свои ключи.
