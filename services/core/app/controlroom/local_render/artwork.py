"""Original, font-safe motion graphics. All coordinates target a vertical 1080p canvas."""
from functools import lru_cache
from math import cos, sin, tau
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


WIDTH, HEIGHT = 1080, 1920
PAPER, INK, BLUE, ORANGE, LIME, ROSE = "#FAF6EE", "#1A1A23", "#2948E6", "#FF581F", "#D5FA59", "#FFABD5"
# Background, text, high-contrast accent and two illustration colours.
PALETTES = [
    (PAPER, INK, BLUE, ORANGE, LIME),
    (BLUE, PAPER, LIME, ROSE, INK),
    (INK, PAPER, LIME, BLUE, ROSE),
    (ROSE, INK, BLUE, ORANGE, PAPER),
    (LIME, INK, BLUE, ROSE, PAPER),
    (PAPER, INK, BLUE, ORANGE, ROSE),
]


@lru_cache(maxsize=32)
def _font(size, regular=False):
    name = "DejaVuSans.ttf" if regular else "DejaVuSans-Bold.ttf"
    return ImageFont.truetype(str(Path("/usr/share/fonts/truetype/dejavu") / name), size)


def _wrap(text, size, width):
    """Balance the lines while keeping the longest word inside the safe area."""
    face = _font(size)
    lines = []
    for word in text.split():
        if face.getlength(word) > width:
            return []
        if lines and face.getlength(lines[-1] + " " + word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    for i in range(len(lines) - 1, 0, -1):
        previous, current = lines[i - 1], lines[i]
        while " " in previous:
            shorter, extra = previous.rsplit(" ", 1)
            longer = extra + " " + current
            if face.getlength(longer) > face.getlength(previous):
                break
            previous, current = shorter, longer
        lines[i - 1], lines[i] = previous, current
    return lines


def _layout(text):
    for size in range(110, 53, -4):
        lines = _wrap(text, size, 888)
        if lines and len(lines) <= 3:
            return _font(size), lines
    # Long identifiers can be split visually without inventing spoken hyphens.
    line, lines = "", []
    for ch in text:
        if _font(56).getlength(line + ch) > 888:
            lines.append(line)
            line = ""
        line += ch
    return _font(56), [*lines, line]


def _petals(draw, x, y, radius, rotation, colors, n=16):
    points = []
    for k in range(n * 2):
        angle = rotation + k * tau / (n * 2)
        r = radius * (0.57 if k % 2 else 1)
        points.append((x + cos(angle) * r, y + sin(angle) * r))
    draw.polygon(points, colors[0])
    r = radius * 0.26
    draw.ellipse((x - r, y - r, x + r, y + r), colors[1])


def _poster(text, title, index, count, palette):
    bg, ink, accent, _, _ = palette
    image = Image.new("RGB", (WIDTH, HEIGHT), bg)
    d = ImageDraw.Draw(image)
    _petals(d, 121, 186, 36, 0.3, (accent, bg), 12)
    header = _font(32)
    short = title
    while header.getlength(short) > 690:
        short = short[:-1]
    d.text((184, 185), short + ("…" if short != title else ""), ink, header, anchor="lm")
    d.text((993, 185), f"{index + 1:02d}", ink, _font(36), anchor="rm")
    d.line((88, 253, 992, 253), ink, 3)
    face, lines = _layout(text)
    leading = round(face.size * 1.15)
    for j, line in enumerate(lines):
        y = round(1365 + (j - (len(lines) - 1) / 2) * leading)
        d.text((540, y), line, accent if j == len(lines) - 1 else ink, face, anchor="mm")
    for j in range(count):
        x = round(88 + j * 904 / count)
        end = round(88 + (j + 1) * 904 / count) - min(10, 200 // count)
        d.rectangle((x, 1658, end, 1664), accent if j <= index else ink)
    return image


def _play(d, x, y, r, color):
    d.polygon([(x - 0.46*r, y - 0.83*r), (x + 0.9*r, y), (x - 0.46*r, y + 0.83*r)], color)


def _illustration(motif, palette, time, phase, beat):
    """Local motion is in seconds, reveal and progression are relative to the spoken phrase."""
    bg, ink, accent, a, b = palette
    im = Image.new("RGB", (854, 850), bg)
    d = ImageDraw.Draw(im)
    t = time
    x, y = 427, 425
    if motif == "orbit":
        # The aperture opens into the play symbol.
        for i in range(16):
            turn = i * tau / 16 + 0.31 * t
            orbit = 230 + 30 * sin(3 * turn + 2.8 * t)
            ox, oy = x + orbit * cos(turn), y + orbit * sin(turn)
            r = 107 + 23 * sin(4 * turn - 2 * t)
            d.ellipse((ox-r, oy-r, ox+r, oy+r), (accent, a, b, ink)[i // 4], bg, 5)
        r = 135 + beat * 20
        d.ellipse((x-r, y-r, x+r, y+r), ink, bg, 7)
        _play(d, x, y, r * 0.64, bg)
    elif motif == "type":
        # A two-colour mechanical typewriter feeds a sheet line by line.
        top = 198 - 111 * phase
        d.rectangle((189, top, 666, 504), PAPER, INK, 8)
        d.text((235, top+51), "Aa", BLUE, _font(94), anchor="lt")
        for i in range(4):
            line = top + 177 + i * 36
            w = (373 if i != 3 else 222) * min(1, max(0, phase * 5 - i))
            d.rectangle((237, line, 237+w, line+10), INK)
        d.rounded_rectangle((85, 439, 769, 723), 55, b)
        d.rounded_rectangle((104, 416, 750, 681), 43, a, b, 8)
        for i in range(18):
            row, col = divmod(i, 9)
            x0 = 147 + col * 63
            y0 = 465 + row * 64
            d.ellipse((x0, y0, x0+45, y0+48), b)
            down = 1 if int(t * 9) * 7 % 18 == i else 9
            d.ellipse((x0, y0-down, x0+45, y0+43-down), accent if down == 1 else PAPER, b, 3)
        d.rounded_rectangle((257, 601, 597, 638), 17, PAPER, b, 5)
        _petals(d, 685, 201, 88, -t, (accent, bg), 12)
    elif motif == "wave":
        # Real RMS controls the amplitude of the central waveform.
        for i in range(27):
            x0 = 49 + 28 * i
            envelope = sin((i + 1) * 3.14159 / 28)
            r = 15 + envelope * (125 + 186 * beat) * (0.63 + 0.37 * sin(0.7*i + t*8))
            d.rounded_rectangle((x0, y-r, x0+20, y+r), 10, (a, b, accent)[i // 9])
        _petals(d, 216, 186, 69, -t, (b, bg), 10)
        _petals(d, 656, 651, 54, t, (a, bg), 8)
    elif motif == "layers":
        # Isometric sheets separate and recombine into the edit.
        for i, color in enumerate((ink, a, b, accent)):
            cy = y + (1.5-i) * (101 + 40 * sin(phase * 3.14159))
            dx = x + 20 * sin(t*3 + i)
            points = [(dx-357,cy), (dx,cy-153), (dx+357,cy), (dx,cy+153)]
            d.polygon([(px,py+26) for px,py in points], ink)
            d.polygon(points, color, bg, 6)
        for i in range(3):
            start = dx - 157 + 62 * i, cy - 14 - 26 * i
            d.line([start, (start[0]+182, start[1]+77)], PAPER, 18)
    elif motif == "bars":
        # Three strips of film glide towards a common cut line.
        for j, color in enumerate([a, accent, ink]):
            offset = round(88 * sin(2.6*t + 1.6*j))
            for i in range(3):
                x0 = 107 + offset + i * 217
                y0 = 166 + j * 177
                d.rounded_rectangle((x0, y0, x0+200, y0+158), 21, color)
                for k in range(6):
                    for dy in (10, 133):
                        d.rectangle((x0+17+k*30, y0+dy, x0+32+k*30, y0+dy+14), bg)
                _play(d, x0+100, y0+79, 48, bg)
        x0 = 200 + phase * 446
        d.line((x0, 106, x0, 747), ink, 9)
        d.polygon([(x0-23, 100), (x0+23, 100), (x0, 145)], ink)
    else:
        _petals(d, x, y, 353 + beat * 28, t * 0.26, (a, bg), 20)
        d.ellipse((x-215, y-215, x+215, y+215), ink)
        d.arc((x-196, y-196, x+196, y+196), -90, 360 * phase - 90, b, 13)
        _play(d, x, y, 160, bg)
    return im


def frames(parts, title, starts, samples, rate, fps, nframes):
    scene = -1
    for frame in range(nframes):
        t = frame / fps
        if scene < 0 or (scene + 1 < len(parts) and t >= starts[scene + 1]):
            scene += 1
            text, motif = parts[scene]
            palette = PALETTES[scene % len(PALETTES)]
            poster = _poster(text, title, scene, len(parts), palette)
        age = t - starts[scene]
        phase = min(1.0, age / (starts[scene+1] - starts[scene]))
        i = int(t * rate)
        window = samples[i:i+rate//15]
        beat = min(1.0, (float((window**2).mean()) ** 0.5) / 5200) if len(window) else 0
        # A brief eased landing keeps the text legible even on frame zero.
        drop = round(46 * (1 - min(1, age / 0.23)) ** 3)
        current = poster.copy()
        current.paste(_illustration(motif, palette, age, phase, beat), (113, 286 + drop))
        cursor = round(89 + (frame + 1) * 901 / nframes)
        ImageDraw.Draw(current).ellipse((cursor-13, 1648, cursor+13, 1674), palette[2])
        yield current
