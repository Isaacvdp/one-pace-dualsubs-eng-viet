"""English for videos with the subtitles burned into the picture, read off the video itself.

Used by `python dualsub.py transcribe --video-dir <folder>` for releases that One Pace's subtitle
repo doesn't have (like the Onigashima episodes). Each video is scanned for the subtitle at the
bottom of the picture: every line is timed and its text read with Windows' built-in text
recognition. The result is saved as work/<arc>/NN.en.ass, which the other steps use like any
English subtitle file.

Lines whose reading looks doubtful are listed and shown in a numbered picture,
english/<arc>/check/NN.png, so only those need a look:
- lines read as #CHECK: nothing readable (fill in the text, or delete the line if it isn't dialogue)
- lines that read differently with a slightly different contrast, or contain odd characters.

Needs: pip install -r requirements.txt, and English installed as a Windows language.
"""
import asyncio
import collections
import itertools
import json
import re
from pathlib import Path

STEP = 2              # look at every 2nd frame
BAND = (0.68, 0.99)   # where the subtitles sit, as fractions of the picture height
MIN_SECONDS = 0.3     # shorter flashes are not subtitles
CHECK = "#CHECK"
OK_CHARS = re.compile(r"^[A-Za-z0-9 .,!?'\"’‘“”—–…\-:;()&%/~♪]*$")

HEADER = """[Script Info]
; English read off the video by dualsub.py transcribe
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main-Burned,Arial,84,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,60,60,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def libraries():
    try:
        import cv2
        import numpy as np
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
    except ImportError as e:
        raise SystemExit(f"Missing package ({e.name}). Run once:  python -m pip install -r requirements.txt")
    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise SystemExit("Windows' English text recognition isn't installed. Add it in Settings > Time & language "
                         "> Language & region > English (United States) > Language options > Optical character "
                         "recognition, then run this again.")
    return cv2, np, engine


def text_mask(band, cv2, np):
    """White text pixels with a dark outline nearby (the subtitle, not white things in the picture)."""
    g = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    white = ((g > 200) & (hsv[..., 1] < 60)).astype(np.uint8)
    dark = cv2.dilate((g < 130).astype(np.uint8), np.ones((7, 7), np.uint8))
    return white & dark


def segments(video, cv2, np):
    """[(start, end, [crops of the subtitle at a few moments])] for every subtitle shown at the bottom."""
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    found, cur, i = [], None, 0   # cur = [start, end, mask, [(time, crop)], pixel count]
    while True:
        if i % STEP:
            if not cap.grab():
                break
            i += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        t = i / fps
        i += 1
        h = frame.shape[0]
        band = frame[int(h * BAND[0]):int(h * BAND[1])]
        m = text_mask(band, cv2, np)
        small = cv2.resize(m, (m.shape[1] // 8, m.shape[0] // 8), interpolation=cv2.INTER_AREA) > 0
        n = int(small.sum())
        if n < 15:
            if cur:
                found.append(cur)
                cur = None
            continue
        if cur is not None:
            diff = (small ^ cur[2]).sum() / max(1, (small | cur[2]).sum())
            if diff < 0.35:
                cur[1] = t
                if (i // STEP) % 6 == 0:   # a sample every 12 frames (half a second)
                    crop = bottom_text(band, cv2, np)
                    if crop is not None:
                        cur[3].append((t, crop))
                continue
            found.append(cur)
        crop = bottom_text(band, cv2, np)
        cur = [t, t, small, [(t, crop)] if crop is not None else [], n]
    if cur:
        found.append(cur)
    out = []
    for s, e, _, samples, _ in found:
        if e - s < MIN_SECONDS or not samples:
            continue
        # Three moments spread over the time on screen; the very first frame may still be fading in.
        picks = [samples[min(len(samples) - 1, round(f * (len(samples) - 1)))] for f in (0.5, 0.25, 0.75)]
        out.append((s, e + STEP / fps, [c for _, c in dict((id(c), (t, c)) for t, c in picks).values()]))
    return out


def bottom_text(band, cv2, np):
    """The bottom-most block of subtitle text in the band, cropped."""
    m = text_mask(band, cv2, np)
    dense = np.nonzero(m.sum(1) > 12)[0]
    if len(dense) == 0:
        return None
    y1 = y0 = dense[-1]
    for y in dense[::-1]:
        if y0 - y > 90:
            break
        y0 = y
    y0, y1 = max(0, y0 - 10), min(band.shape[0], y1 + 10)
    xs = np.nonzero(m[y0:y1].sum(0) > 0)[0]
    return band[y0:y1, max(0, xs.min() - 10):min(band.shape[1], xs.max() + 10)]


async def read(engine, crop, threshold, cv2, np):
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
    from winrt.windows.storage.streams import DataWriter
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    img = np.where(g > threshold, 0, 255).astype(np.uint8)   # dark text on white
    img = cv2.resize(img, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    img = cv2.copyMakeBorder(img, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
    h, w = img.shape
    dw = DataWriter()
    dw.write_bytes(cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA).tobytes())
    bmp = SoftwareBitmap.create_copy_from_buffer(dw.detach_buffer(), BitmapPixelFormat.BGRA8, w, h,
                                                 BitmapAlphaMode.PREMULTIPLIED)
    result = await engine.recognize_async(bmp)
    return [" ".join(w.text for w in line.words) for line in result.lines]


def tidy(lines):
    text = r"\N".join(l.strip() for l in lines if l.strip())
    return text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


_known = None


def known_words():
    """Every word in the English of the arcs done so far: a reading with other words is suspect."""
    global _known
    if _known is None:
        here = Path(__file__).resolve().parent
        _known = set()
        for f in list(here.glob("work/*/*.en.txt")) + list(here.glob("english/**/*.ass")):
            for line in f.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                if "|" in line[:6] or line.startswith("Dialogue:"):
                    _known.update(w.lower() for w in re.findall(r"[A-Za-z]+", re.sub(r"\{[^}]*\}", "", line)))
    return _known


def is_known(word):
    w = word.lower()
    if w in known_words():
        return True
    # Drawn-out shouts ("pleeeease", "Whaaaa") and dropped g's ("comin'").
    for v in (re.sub(r"(.)\1{2,}", r"\1", w), re.sub(r"(.)\1{2,}", r"\1\1", w), w + "g"):
        if v in known_words():
            return True
    return False


_pairs = None


def word_counts():
    """How often each word, and each pair of neighbouring words, occurs in the English done so far."""
    global _pairs
    if _pairs is None:
        here = Path(__file__).resolve().parent
        uni, bi = collections.Counter(), collections.Counter()
        for f in here.glob("work/*/*.en.txt"):
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                ws = re.findall(r"[a-z']+", line.split("|", 1)[-1].replace(r"\N", " ").lower())
                uni.update(ws)
                bi.update(zip(["<s>"] + ws, ws + ["</s>"]))
        _pairs = uni, bi
    return _pairs


# Letters Windows' text recognition mixes up in One Pace's handwriting-like font (Impress BT):
# "t" comes out as f } * {, "s" and "y" as g, an apostrophe as l or 1.
CONFUSED = {"f": "ft", "}": "}t", "*": "*t", "{": "{t", "g": "gsy", "G": "GSY", "l": "l'", "1": "1l'",
            "j": "jy", "q": "qg"}


def _core(w):
    return re.sub(r"^[^A-Za-z']+|[^A-Za-z']+$", "", w).lower()


def _real(w):
    k = _core(w)
    if not k:
        return False
    if "'" in k:
        return bool(re.fullmatch(r"[a-z]+'(s|t|ll|re|ve|d|m)", k)) and (
            k in word_counts()[0] or is_known(k.split("'")[0]))
    return is_known(k)


def repair(text):
    """Undo the usual letter mix-ups: each word becomes the spelling that is a real word and fits
    best between its neighbours ("If's all gour faulf" -> "It's all your fault")."""
    uni, bi = word_counts()
    segments = []
    for seg in text.split(r"\N"):
        ws = seg.split(" ")
        for i, w in enumerate(ws):
            spots = [j for j, c in enumerate(w) if c in CONFUSED]
            if not spots or len(spots) > 8 or not re.search(r"[A-Za-z]", w):
                continue
            prev = _core(ws[i - 1]) if i else "<s>"
            nxt = _core(ws[i + 1]) if i + 1 < len(ws) else "</s>"
            best, top = w, None
            for combo in itertools.product(*[CONFUSED[w[j]] for j in spots]):
                c = list(w)
                for j, ch in zip(spots, combo):
                    c[j] = ch
                cand = "".join(c)
                if not _real(cand):
                    continue
                k = _core(cand)
                score = 3 * (bi[(prev, k)] + bi[(k, nxt)]) + uni[k] ** 0.5 + (2 if cand == w else 0)
                if top is None or score > top:
                    best, top = cand, score
            if i == 0 and w[:1] in "gG" and best[:1] in "sy":   # "go" at the start was "So"
                best = best[0].upper() + best[1:]
            ws[i] = best
        segments.append(" ".join(ws))
    return r"\N".join(segments)


def problems(text):
    """How doubtful a reading is: 0 looks fine; unreadable lines are the worst."""
    if not text:
        return 99
    plain = text.replace(r"\N", " ")
    bad = 0 if OK_CHARS.match(plain) else 3
    bad += 2 * len(re.findall(r"[a-z][A-Z]|[|+=_*#@\[\]{}<>•]|'[,.]|\s'\s|\.,", plain))
    bad += sum(not is_known(w) for w in re.findall(r"[A-Za-z]+", plain))
    return bad


def clock(t):
    cs = round(t * 100)
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def check_sheet(rows, path, cv2, np):
    """Numbered picture of the doubtful lines, so they can be read in one look."""
    W, parts = 1200, []
    for n, crop in rows:
        sc = min(0.6, (W - 110) / crop.shape[1])
        c = cv2.resize(crop, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
        tile = np.zeros((c.shape[0] + 10, W, 3), np.uint8)
        tile[5:5 + c.shape[0], 110:110 + c.shape[1]] = c
        cv2.putText(tile, str(n), (5, tile.shape[0] // 2 + 12), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 255), 2)
        parts += [tile, np.full((3, W, 3), 80, np.uint8)]
    path.parent.mkdir(parents=True, exist_ok=True)
    # Long lists are split over several pictures so each stays readable.
    for k in range(0, len(parts), 30):
        cv2.imwrite(str(path.with_name(f"{path.stem}{'' if k == 0 else f'-{k // 30 + 1}'}.png")),
                    np.vstack(parts[k:k + 30]))


def transcribe(video, out, check_dir, ep):
    """Write the English of one video to `out`; returns (lines, lines to check)."""
    cv2, np, engine = libraries()
    events = []

    async def run():
        for start, end, crops in segments(video, cv2, np):
            best = None
            for crop in crops:   # the reading that looks most like real English wins
                text = tidy(await read(engine, crop, 215, cv2, np))
                fixed = repair(text)
                if problems(fixed) <= problems(text):
                    text = fixed
                score = problems(text)
                if best is None or score < best[0]:
                    best = (score, text, crop)
                if score == 0:
                    break
            score, text, crop = best
            events.append([start, end, text or CHECK, crop, score > 0])

    asyncio.run(run())
    # A reading much shorter than the subtitle is wide lost part of the line ("Come" for
    # "Come forth, thundercloud!"): compare picture width per letter with the episode's usual.
    def per_letter(e):   # the crop has 10 pixels of margin on each side
        return (e[3].shape[1] - 20) / max(len(l) for l in e[2].split(r"\N"))
    widths = [per_letter(e) for e in events if len(e[2]) >= 8]
    if widths:
        usual = sorted(widths)[len(widths) // 2]
        for e in events:
            if e[2] != CHECK and per_letter(e) > 1.8 * usual and e[3].shape[1] - 20 > 6 * usual:
                e[4] = True
    merged = []
    for e in events:   # one line split in two by a flicker
        if merged and merged[-1][2] == e[2] != CHECK and e[0] - merged[-1][1] < 0.6:
            merged[-1][1] = e[1]
            merged[-1][4] = merged[-1][4] or e[4]
        else:
            merged.append(e)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(HEADER + "".join(f"Dialogue: 0,{clock(s)},{clock(e)},Main-Burned,,0,0,0,,{t}\n"
                                    for s, e, t, _, _ in merged), encoding="utf-8")
    flagged = [(n, crop, t) for n, (_, _, t, crop, bad) in enumerate(merged, 1) if bad]
    listing = check_dir / f"{ep:02d}.txt"
    for old in check_dir.glob(f"{ep:02d}*.png"):
        old.unlink()
    if flagged:
        check_sheet([(n, c) for n, c, _ in flagged], check_dir / f"{ep:02d}.png", cv2, np)
        listing.write_text("".join(f"{n}|{t}\n" for n, _, t in flagged), encoding="utf-8")
    elif listing.exists():
        listing.unlink()
    return len(merged), len(flagged)


def apply(out, listing):
    """Write corrections back: each "N|text" in the check list replaces line N of the English,
    "N|-" deletes it (song lyrics, credits, pictures read as text). Lines that aren't listed
    stay as they were. Returns (changed, deleted)."""
    lines = out.read_text(encoding="utf-8").splitlines()
    events = [i for i, l in enumerate(lines) if l.startswith("Dialogue: ")]
    fixes = {}
    for row in listing.read_text(encoding="utf-8").splitlines():
        n, sep, text = row.partition("|")
        if sep and n.strip().isdigit():
            fixes[int(n)] = text.strip()
    changed = deleted = 0
    for n, text in fixes.items():
        if not 1 <= n <= len(events):
            raise SystemExit(f"{listing.name}: there is no line {n} (the file has {len(events)})")
        i = events[n - 1]
        head = lines[i].split(",,0,0,0,,", 1)[0]
        if text in ("-", ""):
            lines[i] = None
            deleted += 1
        elif lines[i] != f"{head},,0,0,0,,{text}":
            lines[i] = f"{head},,0,0,0,,{text}"
            changed += 1
    out.write_text("\n".join(l for l in lines if l is not None) + "\n", encoding="utf-8")
    for old in listing.parent.glob(f"{listing.stem}*.png"):
        old.unlink()
    listing.replace(listing.with_suffix(".done.txt"))
    return changed, deleted


def episodes_in(video_dir, arc):
    """{episode: video} from names like "[1015-1017] Onigashima 30 - This is Otama!!.mp4"."""
    found = {}
    for v in sorted(video_dir.iterdir()):
        m = re.search(rf"{re.escape(arc)} 0*(\d+)(?!\d)", v.name, re.I)
        if v.suffix.lower() in (".mkv", ".mp4") and m:
            found[int(m.group(1))] = v
    return found
