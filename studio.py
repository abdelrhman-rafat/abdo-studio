#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ستوديو المحتوى — فكرة → سكريبت → صوت مصري → صور → فيديو ١٠٨٠×١٩٢٠.

كل المكونات الافتراضية مجانية ومبتطلبش كارت بنك ولا مفتاح:
  - السكريبت: Pollinations Text API (مجاني، من غير تسجيل)
  - الصور:    Pollinations Image API (مجاني، من غير تسجيل، أقصى ٧٦٨×٧٦٨ بكسل)
  - الصوت:    edge-tts (أصوات مايكروسوفت، مجاني، من غير مفتاح) وبعده gTTS كخطة بديلة
  - التجميع:  ffmpeg (مفتوح المصدر)

الاستخدام:
  python studio.py --idea "فكرة الفيديو" --scenes 6 --voice ar-EG-ShakirNeural --out output/video.mp4
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.error
import urllib.request

W, H, FPS = 1080, 1920, 30
TEXT_API = "https://text.pollinations.ai/openai"
IMAGE_API = "https://image.pollinations.ai/prompt/"
STYLE = ("flat 2D cartoon illustration, bold clean outlines, bright saturated colors, "
         "simple background, Egyptian everyday life, funny exaggerated expression, "
         "vertical composition, no text, no letters, no watermark")

def log(*a):
    print(*a, flush=True)

# ---------------------------------------------------------------- helpers
def http_get(url, dest, timeout=120, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "content-studio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
            if len(data) < 1000:
                raise RuntimeError("رد صغير أوي (%d بايت)" % len(data))
            with open(dest, "wb") as f:
                f.write(data)
            return True
        except Exception as e:
            log("  محاولة %d/%d فشلت: %s" % (i + 1, tries, e))
            time.sleep(2 + 2 * i)
    return False

def http_post_json(url, payload, timeout=180, tries=3):
    body = json.dumps(payload).encode("utf-8")
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": "application/json", "User-Agent": "content-studio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            log("  محاولة %d/%d فشلت: %s" % (i + 1, tries, e))
            time.sleep(2 + 2 * i)
    return None

def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("فشل الأمر: %s\n%s" % (" ".join(cmd[:6]), p.stderr.decode("utf-8", "replace")[-1500:]))
    return p.stdout.decode("utf-8", "replace")

def probe_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", path])
    return float(out.strip())

def arabic_font():
    prefer = ["Noto Kufi Arabic", "Noto Naskh Arabic", "Noto Sans Arabic",
              "Cairo", "Amiri", "DejaVu Sans"]
    try:
        out = run(["fc-list", ":lang=ar", "family"])
    except Exception:
        out = ""
    families = []
    for line in out.splitlines():
        for fam in line.split(","):
            fam = fam.strip()
            if fam and fam not in families:
                families.append(fam)
    for p in prefer:
        if p in families:
            return p
    return families[0] if families else "sans-serif"

# ---------------------------------------------------------------- 1) السكريبت
def gen_script(idea, n, tone=""):
    system = ("انت كاتب سكريبت كوميدي مصري لريلز عمودي. بترد بـ JSON صافي بس، "
              "من غير أي كلام حواليه ومن غير ```.")
    user = (
        "الفكرة: %s\n%s\n"
        "اكتب %d مشهد بالظبط، كل مشهد تعليق صوتي بالعامية المصرية "
        "(١٠ لـ ١٦ كلمة، جملة أو جملتين، تبدأ من غير مقدمات)، "
        "ووصف بصري بالإنجليزي للصورة المناسبة للمشهد (شخصية كرتونية ثابتة، مشهد بسيط).\n"
        "الشكل المطلوب:\n"
        '[{"narration":"...","image":"..."},...]\n'
        "مهم: التعليقات لازم تفضل على نفس الشخصية ونفس العالم من أول مشهد لآخره، "
        "وتكون مضحكة وطبيعية زي اللي بيتكلم مع صحابه."
        % (idea, ("النبرة: " + tone) if tone else "", n)
    )
    raw = http_post_json(TEXT_API, {
        "model": "openai",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    })
    if raw:
        try:
            payload = json.loads(raw)
            content = payload["choices"][0]["message"]["content"]
            content = re.sub(r"^```(?:json)?|```$", "", content.strip(), flags=re.M).strip()
            m = re.search(r"\[.*\]", content, re.S)
            if m:
                scenes = json.loads(m.group(0))
                scenes = [s for s in scenes if s.get("narration")]
                if scenes:
                    return scenes[:n], "pollinations-text"
        except Exception as e:
            log("  تعذّر تحليل رد الموديل: %s" % e)
    log("  !! موديل السكريبت مش متاح — هستخدم تقسيم يدوي للفكرة")
    parts = [p.strip() for p in re.split(r"[.،؟!\n]+", idea) if p.strip()]
    if not parts:
        parts = [idea]
    scenes = []
    for i in range(n):
        scenes.append({
            "narration": parts[i % len(parts)],
            "image": "%s, scene %d about: %s" % (STYLE, i + 1, idea),
        })
    return scenes, "fallback-split"

# ---------------------------------------------------------------- 2) الصور
def fetch_image(url, dest, tries=4):
    """Pollinations المجاني: صورة كل ٤٥ ثانية لكل IP. لو رفض، بنستنى اللي يقوله وبنجرب تاني."""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "content-studio/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) < 1000:
                raise RuntimeError("رد صغير (%d بايت)" % len(data))
            with open(dest, "wb") as f:
                f.write(data)
            return True
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            m = re.search(r"[Rr]etry after (\d+)", body)
            wait = min(int(m.group(1)) + 3, 100) if m else 20
            log("  الصور: HTTP %s — هستنى %d ثانية وأجرب تاني (%d/%d)" % (e.code, wait, i + 1, tries))
            time.sleep(wait)
        except Exception as e:
            log("  الصور: %s — هستنى وأجرب تاني (%d/%d)" % (str(e)[:120], i + 1, tries))
            time.sleep(15)
    return False

def gen_image(prompt, dest, seed):
    q = urllib.parse.quote(prompt)
    url = ("%s%s?width=432&height=768&seed=%d&nologo=true" % (IMAGE_API, q, seed))
    if fetch_image(url, dest):
        return True
    log("  !! الصورة فشلت — هستخدم خلفية بديلة")
    run(["ffmpeg", "-y", "-f", "lavfi", "-i",
         "gradients=s=432x768:c0=0x141B33:c1=0x2B1B4A:d=1", "-frames:v", "1", dest])
    return False

# ---------------------------------------------------------------- 3) الصوت
def tts_edge(text, voice, dest):
    for i in range(3):
        try:
            run([sys.executable, "-m", "edge_tts", "--voice", voice, "--text", text,
                 "--write-media", dest])
            if os.path.getsize(dest) > 2000:
                return True
        except Exception as e:
            log("  محاولة edge-tts %d/3 فشلت: %s" % (i + 1, str(e)[-300:]))
        time.sleep(2 + 2 * i)
    return False

def tts_gtts(text, dest):
    try:
        from gtts import gTTS
        gTTS(text, lang="ar").save(dest)
        return os.path.getsize(dest) > 2000
    except Exception as e:
        log("  !! gTTS فشل كمان: %s" % e)
        return False

def make_voice(text, voice, dest):
    if tts_edge(text, voice, dest):
        return "edge-tts"
    log("  !! edge-tts فشل — بجرب gTTS")
    if tts_gtts(text, dest):
        return "gtts"
    raise RuntimeError("مفيش صوت اتولد للمشهد: " + text[:40])

# ---------------------------------------------------------------- 4) التجميع
def render_scene(img, audio, dest, dur, zoom_in, work):
    src = os.path.abspath(img)
    aud = os.path.abspath(audio)
    if zoom_in:
        z = "min(1.0+0.00085*on,1.16)"
    else:
        z = "max(1.16-0.00085*on,1.0)"
    vf = ("[0:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
          "zoompan=z='%s':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=%dx%d:fps=%d,"
          "setsar=1[v];[1:a]apad=pad_dur=0.45,aresample=44100[a]"
          % (W * 2, H * 2, W * 2, H * 2, z, W, H, FPS))
    run(["ffmpeg", "-y", "-loop", "1", "-framerate", str(FPS), "-t", "%.3f" % dur,
         "-i", src, "-i", aud,
         "-filter_complex", vf, "-map", "[v]", "-map", "[a]", "-t", "%.3f" % dur,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "44100",
         "-r", str(FPS), dest], cwd=work)

def render_scene_from_clip(clip, audio, dest, dur, work):
    run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", os.path.abspath(clip),
         "-i", os.path.abspath(audio),
         "-filter_complex",
         "[0:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=%d,setsar=1[v];"
         "[1:a]apad=pad_dur=0.45,aresample=44100[a]" % (W, H, W, H, FPS),
         "-map", "[v]", "-map", "[a]", "-t", "%.3f" % dur,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "44100", dest], cwd=work)

def ts(sec):
    h = int(sec // 3600); m = int(sec % 3600 // 60); s = sec % 60
    return "%d:%02d:%05.2f" % (h, m, s)

def write_ass(items, font, dest):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,%s,64,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,90,90,240,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (W, H, font)
    lines = [head]
    for start, end, text in items:
        t = text.replace("{", "(").replace("}", ")").replace("\n", "\\N")
        lines.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s\n" % (ts(start), ts(end), t))
    with open(dest, "w", encoding="utf-8") as f:
        f.write("".join(lines))

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea", required=True)
    ap.add_argument("--scenes", type=int, default=6)
    ap.add_argument("--voice", default="ar-EG-ShakirNeural")
    ap.add_argument("--out", default="output/video.mp4")
    ap.add_argument("--work", default="output/work")
    ap.add_argument("--clips-dir", default=None,
                    help="لو عندك مقاطع فيديو جاهزة (من Flow أو Dreamina) حطها هنا وهتستخدم بدل حركة الصور")
    ap.add_argument("--no-subs", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--image-gap", type=int, default=46,
                    help="ثواني بين كل صورة والتانية (حد Pollinations المجاني ٤٥ ثانية)")
    args = ap.parse_args()

    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)

    log("١) السكريبت…")
    scenes, script_src = gen_script(args.idea, args.scenes)
    log("   %d مشهد (المصدر: %s)" % (len(scenes), script_src))
    for i, s in enumerate(scenes, 1):
        log("   [%d] %s" % (i, s["narration"]))

    clips = []
    if args.clips_dir and os.path.isdir(args.clips_dir):
        clips = sorted(os.path.join(args.clips_dir, f) for f in os.listdir(args.clips_dir)
                       if f.lower().endswith((".mp4", ".mov", ".webm", ".mkv")))
        log("   مقاطع جاهزة: %d" % len(clips))

    log("٢) الصور والصوت…")
    segs, subs, t = [], [], 0.0
    for i, s in enumerate(scenes, 1):
        img = os.path.join(work, "img%02d.jpg" % i)
        aud = os.path.join(work, "voice%02d.mp3" % i)
        if not clips:
            if i > 1:
                time.sleep(args.image_gap)
            gen_image("%s, %s" % (STYLE, s.get("image", "")), img, args.seed + i * 7)
        voice_src = make_voice(s["narration"], args.voice, aud)
        adur = probe_duration(aud)
        dur = max(1.8, adur + 0.45)
        seg = os.path.join(work, "seg%02d.mp4" % i)
        if clips:
            render_scene_from_clip(clips[(i - 1) % len(clips)], aud, seg, dur, work)
        else:
            render_scene(img, aud, seg, dur, zoom_in=(i % 2 == 1), work=work)
        segs.append(seg)
        subs.append((t, t + adur, s["narration"]))
        t += dur
        log("   مشهد %d: %.1f ثانية صوت (%s)" % (i, adur, voice_src))

    log("٣) التجميع…")
    lst = os.path.join(work, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write("file '%s'\n" % os.path.abspath(s).replace("'", "'\\''"))
    raw = os.path.join(work, "raw.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", raw], cwd=work)

    out = os.path.abspath(args.out)
    if args.no_subs:
        shutil.copyfile(raw, out)
    else:
        font = arabic_font()
        log("   خط الترجمة: %s" % font)
        ass = os.path.join(work, "subs.ass")
        write_ass(subs, font, ass)
        run(["ffmpeg", "-y", "-i", raw, "-vf", "ass=subs.ass", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "copy", out], cwd=work)

    with open(os.path.join(work, "script.json"), "w", encoding="utf-8") as f:
        json.dump({"idea": args.idea, "voice": args.voice, "source": script_src,
                   "scenes": scenes}, f, ensure_ascii=False, indent=2)
    log("خلص: %s  (%.1f ثانية)" % (out, probe_duration(out)))

if __name__ == "__main__":
    main()
