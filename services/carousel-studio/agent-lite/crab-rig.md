Готово: [crab.js](/srv/video-factory/projects/own-broll-mode/jobs/lib-rig-20261009/broll/assets/crab.js), [полная документация](/srv/video-factory/projects/own-broll-mode/jobs/lib-rig-20261009/broll/assets/crab-README.md), [демо на 8 секунд](/srv/video-factory/projects/own-broll-mode/jobs/lib-rig-20261009/broll/index.html).

`lint` и `check --strict` прошли без ошибок и предупреждений. Выполнены три визуальных прохода и 111 проверок перемотки.

Подключайте локальный GSAP, затем `crab.js`, затем файлы действий:

```js
const c = Crab(tl, '#c1', {
  x:300, y:700, px:18, color:'coral', view:'front'
});

c.view(.2, 'side-r', .5);
c.face(.5, 'happy');
c.pose(.8, 'sit', .2);
c.hold(.8, 'keyboard', 'r');
```

Все методы добавляют команды на переданный `tl`. Время — секунды, `x/y` — левый верхний угол актёра.

| API | Назначение |
|---|---|
| `view(t, name, dur)` | Разворот через промежуточные рисунки |
| `face(t, expr)` | Выражение глаз |
| `claw(t, side, state)` | Отдельная клешня: `l/r` |
| `legs(t, state)` | Состояние четырёх ног |
| `pose(t, name, dur)` | Ключевая поза |
| `moveTo(t, x, y, dur, {gait})` | Перемещение; `walk/run/hop/none` |
| `rotate(t, deg, dur)` | Поворот актёра |
| `squash(t, k)` | Сжатие; восстановление через `k=1` |
| `hold(t, prop, slot)` | Предмет в `l/r/head`; `null` освобождает слот |
| `say(t, text)` | Реплика |
| `show(t) / hide(t)` | Видимость |
| `color(t, value)` | Цвет клона |
| `do(t, name, opts)` | Зарегистрированное действие |

Доступные имена:

- **Виды:** `front, side-l, side-r, back, 34-l, 34-r`.
- **Выражения:** `normal, blink, happy, surprise, angry, tired, closed, dead, hearts`.
- **Клешни:** `down, raised, punch, grip, open`.
- **Ноги:** `stand, step, run, crouch, air, sit`.
- **Позы:** `stand, crouch, jump, punch, block, fall, supine, sit, headstand, victory`.
- **Реквизит:** `sword, shield, crown, envelope, box, wrench, pencil, brush, key, magnifier, cursor, hat, book, flag, laptop, keyboard, trophy, barbell, skate, rocket, hammer, coffee, pointer, dumbbell`.
- **Цвета:** `coral, blue, purple, green, yellow, red, teal, pink` или hex.

Расширение храните в `assets/crab-actions/<name>.js` и подключайте после рига:

```js
Crab.action('jab', (c, t, o={}) => {
  const d = o.dur ?? .45, side = o.side || 'r';
  c.claw(t, side, 'raised', d*.25);
  c.claw(t+d*.25, side, 'punch', d*.2);
  c.claw(t+d*.45, side, 'down', d*.55);
});

// В сцене:
c.do(2, 'jab', {side:'l', dur:.6});
```

Для собственных твинов доступны `c.tl`, `c.parts.claws.l/r`, `c.parts.legs[0..3]`, `c.parts.body`, `c.parts.eyes` и `c.anchors.l/r/head`. Планируйте команды по времени; два действия одного сустава должны иметь согласованные интервалы. `jump` и `fall` задают ключевые позы — траекторию и возвращение в стойку пишет расширение.