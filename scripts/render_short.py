#!/usr/bin/env python3
"""
Ayah Studio Automated Topic-to-Short Renderer ($0 GitHub Actions Pipeline)
- Pulls verbatim Uthmani Arabic + Saheeh International English translation from Al Quran Cloud.
- Strips prepended Bismillah on verse 1 (Surahs 2..114, except 9) so screen text matches audio 1:1.
- Pulls unclaimed institutional verse-by-verse recitation (default: Hudhaify_128kbps from EveryAyah)
  or uses custom_audio/<surah>_<ayah>.mp3 if provided.
- Synthesizes fresh neural English translation voiceover via edge-tts (zero API key, Content-ID clean).
- Renders 1080x1920 geometric dark-navy cards & stitches a freeze-free MP4 via ffprobe + ffmpeg.
"""
import argparse
import asyncio
import datetime as dt
import io
import json
import math
import subprocess
import tempfile
import unicodedata
from pathlib import Path

import cairo
import edge_tts
from PIL import Image, ImageDraw, ImageFont
import requests

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "fonts"
CUSTOM_AUDIO_DIR = ROOT / "custom_audio"
TOPICS_FILE = ROOT / "topics_queue.json"
MANIFEST_FILE = ROOT / "docs" / "queue.json"


def strip_bismillah(arabic_text: str, surah_num: int, ayah_num: int) -> str:
    if surah_num in (1, 9) or ayah_num != 1:
        return arabic_text.strip()

    def base_letters(word: str) -> str:
        w = word.replace("\u0671", "\u0627").replace("\u0670", "")
        return "".join(
            ch for ch in unicodedata.normalize("NFKD", w)
            if unicodedata.category(ch) != "Mn"
        )

    words = arabic_text.strip().split()
    if len(words) > 4:
        first4 = [base_letters(w) for w in words[:4]]
        if first4[0].startswith("بسم") and "الله" in first4[1] and "الرحم" in first4[2]:
            return " ".join(words[4:]).strip()
    return arabic_text.strip()


def draw_octagram_tile(ctx: cairo.Context, cx: float, cy: float, r: float):
    for rot in (0.0, math.pi / 4.0):
        ctx.save()
        ctx.translate(cx, cy)
        ctx.rotate(rot)
        s = r * 0.70
        ctx.rectangle(-s, -s, 2 * s, 2 * s)
        ctx.stroke()
        ctx.restore()

    pts = []
    for i in range(16):
        ang = i * math.pi / 8.0
        rad = r if i % 2 == 0 else r * 0.54
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    ctx.move_to(*pts[0])
    for px, py in pts[1:]:
        ctx.line_to(px, py)
    ctx.close_path()
    ctx.stroke()


def draw_top_ornament(ctx: cairo.Context, width: int, y: float):
    cx = width / 2.0
    ctx.set_source_rgba(0.82, 0.87, 0.93, 0.28)
    ctx.set_line_width(1.6)
    ctx.move_to(cx - 172, y)
    ctx.line_to(cx - 38, y)
    ctx.stroke()
    ctx.move_to(cx + 38, y)
    ctx.line_to(cx + 172, y)
    ctx.stroke()

    ctx.set_source_rgba(0.88, 0.92, 0.97, 0.76)
    ctx.set_line_width(2.1)
    for rot in (0.0, math.pi / 4.0):
        ctx.save()
        ctx.translate(cx, y)
        ctx.rotate(rot)
        ctx.rectangle(-13, -13, 26, 26)
        ctx.stroke()
        ctx.restore()
    ctx.arc(cx, y, 4.5, 0, 2 * math.pi)
    ctx.stroke()


def render_background_pil(width: int = 1080, height: int = 1920) -> Image.Image:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surface)

    grad = cairo.LinearGradient(0, 0, 0, height)
    grad.add_color_stop_rgb(0.0, 0.067, 0.118, 0.188)
    grad.add_color_stop_rgb(0.52, 0.047, 0.090, 0.153)
    grad.add_color_stop_rgb(1.0, 0.027, 0.055, 0.098)
    ctx.set_source(grad)
    ctx.rectangle(0, 0, width, height)
    ctx.fill()

    rad = cairo.RadialGradient(width / 2, height * 0.44, 60, width / 2, height * 0.44, 720)
    rad.add_color_stop_rgba(0.0, 0.14, 0.24, 0.38, 0.22)
    rad.add_color_stop_rgba(1.0, 0.03, 0.06, 0.10, 0.0)
    ctx.set_source(rad)
    ctx.rectangle(0, 0, width, height)
    ctx.fill()

    ctx.set_source_rgba(0.75, 0.84, 0.95, 0.034)
    ctx.set_line_width(1.4)
    step = 216
    for row, gy in enumerate(range(-60, height + step, step)):
        offset = (step // 2) if (row % 2 == 1) else 0
        for gx in range(-60 + offset, width + step, step):
            draw_octagram_tile(ctx, gx, gy, 86)

    draw_top_ornament(ctx, width, 275)

    buf = io.BytesIO()
    surface.write_to_png(buf)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def wrap_lines(text: str, font: ImageFont.FreeTypeFont, max_width: int, rtl: bool = False):
    words = text.split()
    lines, cur = [], []
    kwargs = {"direction": "rtl", "language": "ar"} if rtl else {}
    for w in words:
        candidate = " ".join(cur + [w])
        bbox = font.getbbox(candidate, **kwargs)
        if (bbox[2] - bbox[0]) <= max_width or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def render_verse_card(base_bg, out_png, arabic_text, english_text, surah_name_en, surah_num, ayah_num, lang="en"):
    W, H = 1080, 1920
    img = base_bg.copy()
    draw = ImageDraw.Draw(img)

    amiri_path = str(FONTS_DIR / "AmiriQuran-Regular.ttf")
    sans_path = str(FONTS_DIR / ("NotoNastaliqUrdu-Regular.ttf" if lang == "ur" and (FONTS_DIR / "NotoNastaliqUrdu-Regular.ttf").exists() else "PlusJakartaSans-Regular.ttf"))

    ar_len = len(arabic_text)
    ar_px = 74 if ar_len < 90 else (62 if ar_len < 170 else (50 if ar_len < 280 else 42))
    clean_en = english_text.replace("[", "").replace("]", "")
    en_len = len(clean_en)
    en_px = 40 if en_len < 120 else (35 if en_len < 230 else 30)

    ar_font = ImageFont.truetype(amiri_path, ar_px, layout_engine=ImageFont.Layout.RAQM)
    en_font = ImageFont.truetype(sans_path, en_px, layout_engine=ImageFont.Layout.RAQM)
    ref_font = ImageFont.truetype(sans_path, 27, layout_engine=ImageFont.Layout.RAQM)
    tr_font = ImageFont.truetype(sans_path, 23, layout_engine=ImageFont.Layout.RAQM)

    ar_lines = wrap_lines(arabic_text, ar_font, W - 210, rtl=True)
    en_lines = wrap_lines(clean_en, en_font, W - 240, rtl=(lang == "ur"))

    ar_line_h = int(ar_px * 2.10)
    en_line_h = int(en_px * 1.48)
    gap = 78
    total_h = len(ar_lines) * ar_line_h + gap + len(en_lines) * en_line_h

    zone_top, zone_bottom = 360, 1350
    y_cursor = zone_top + max(0, (zone_bottom - zone_top - total_h) // 2)

    for line in ar_lines:
        bbox = ar_font.getbbox(line, direction="rtl", language="ar")
        x = (W - (bbox[2] - bbox[0])) // 2 - bbox[0]
        draw.text((x, y_cursor), line, font=ar_font, fill=(248, 250, 252, 252), direction="rtl", language="ar")
        y_cursor += ar_line_h

    y_cursor += gap - int(ar_px * 0.25)

    for line in en_lines:
        bbox = en_font.getbbox(line)
        x = (W - (bbox[2] - bbox[0])) // 2 - bbox[0]
        kw = {"direction": "rtl", "language": "ur"} if lang == "ur" else {}
        draw.text((x, y_cursor), line, font=en_font, fill=(226, 232, 240, 240), **kw)
        y_cursor += en_line_h

    ref_text = f"{surah_name_en.upper()}  ·  {surah_num}:{ayah_num}"
    rb = ref_font.getbbox(ref_text)
    draw.text(((W - (rb[2] - rb[0])) // 2 - rb[0], 1442), ref_text, font=ref_font, fill=(196, 208, 222, 215))

    label = "Fateh Muhammad Jalandhry" if lang == "ur" else "Saheeh International"
    tb = tr_font.getbbox(label)
    draw.text(((W - (tb[2] - tb[0])) // 2 - tb[0], 1490), label, font=tr_font, fill=(148, 163, 184, 195))

    img.convert("RGB").save(out_png, format="PNG")


async def synthesize_tts(text: str, voice: str, rate: str, out_mp3: Path):
    spoken = text.replace("[", "").replace("]", "")
    comm = edge_tts.Communicate(spoken, voice=voice, rate=rate)
    await comm.save(str(out_mp3))


def probe_duration(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ], text=True).strip()
    return float(out)


def to_standard_wav(in_path: Path, out_wav: Path):
    subprocess.run([
        "ffmpeg", "-y", "-i", str(in_path),
        "-ar", "44100", "-ac", "2",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:a", "pcm_s16le", str(out_wav)
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_silence(out_wav: Path, seconds: float):
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", str(out_wav)
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def send_telegram_if_configured(mp4_path: Path, caption: str):
    import os
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not cid:
        return
    with open(mp4_path, "rb") as vf:
        requests.post(
            f"https://api.telegram.org/bot{tok}/sendVideo",
            data={"chat_id": cid, "caption": caption[:1020]},
            files={"video": vf},
            timeout=60,
        )

def render_passage(entry: dict, lang: str, reciter: str, voice: str, rate: str, out_dir: Path, repo_slug: str, release_tag: str):
    surah = entry["surah"]
    start_a = entry["start_ayah"]
    end_a = entry["end_ayah"]

    ed_code = "ur.jalandhry" if lang == "ur" else "en.sahih"
    api_url = f"https://api.alquran.cloud/v1/surah/{surah}/editions/quran-simple-enhanced,{ed_code}"
    resp = requests.get(api_url, timeout=25)
    resp.raise_for_status()
    data = resp.json()["data"]
    surah_name = data[0]["englishName"]
    ar_all = data[0]["ayahs"]
    en_all = data[1]["ayahs"]

    base_bg = render_background_pil(1080, 1920)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug_Range = f"{surah}_{start_a}" if start_a == end_a else f"{surah}_{start_a}-{end_a}"
    mp4_name = f"short_{entry['id']}_{slug_Range}.mp4"
    final_mp4 = out_dir / mp4_name

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        pause_mid = work / "p_mid.wav"
        pause_end = work / "p_end.wav"
        make_silence(pause_mid, 0.40)
        make_silence(pause_end, 0.65)

        seg_mp4s = []
        for ayah_no in range(start_a, end_a + 1):
            raw_ar = ar_all[ayah_no - 1]["text"]
            clean_ar = strip_bismillah(raw_ar, surah, ayah_no)
            en_txt = en_all[ayah_no - 1]["text"]

            custom_override = CUSTOM_AUDIO_DIR / f"{surah:03d}{ayah_no:03d}.mp3"
            ar_src = work / f"ar_{ayah_no}.mp3"
            if custom_override.exists():
                ar_src.write_bytes(custom_override.read_bytes())
            else:
                aud_url = f"https://everyayah.com/data/{reciter}/{surah:03d}{ayah_no:03d}.mp3"
                ra = requests.get(aud_url, timeout=25)
                ra.raise_for_status()
                ar_src.write_bytes(ra.content)

            en_mp3 = work / f"en_{ayah_no}.mp3"
            asyncio.run(synthesize_tts(en_txt, voice=voice, rate=rate, out_mp3=en_mp3))

            ar_wav = work / f"ar_{ayah_no}.wav"
            en_wav = work / f"en_{ayah_no}.wav"
            to_standard_wav(ar_src, ar_wav)
            to_standard_wav(en_mp3, en_wav)

            clist = work / f"alist_{ayah_no}.txt"
            clist.write_text(
                f"file '{ar_wav}'\nfile '{pause_mid}'\nfile '{en_wav}'\nfile '{pause_end}'\n",
                encoding="utf-8"
            )
            comb_wav = work / f"comb_{ayah_no}.wav"
            subprocess.run([
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", str(clist), "-c", "copy", str(comb_wav)
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            dur = probe_duration(comb_wav)
            card_png = work / f"card_{ayah_no}.png"
            render_verse_card(base_bg, card_png, clean_ar, en_txt, surah_name, surah, ayah_no, lang=lang)

            fade_out = max(0.0, dur - 0.22)
            seg_mp4 = work / f"seg_{ayah_no}.mp4"
            subprocess.run([
                "ffmpeg", "-y",
                "-loop", "1", "-framerate", "30", "-i", str(card_png),
                "-i", str(comb_wav),
                "-t", f"{dur:.3f}",
                "-vf", f"fade=t=in:st=0:d=0.22,fade=t=out:st={fade_out:.3f}:d=0.22,format=yuv420p",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k", "-shortest", str(seg_mp4)
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            seg_mp4s.append(seg_mp4)

        slist = work / "segs.txt"
        slist.write_text("".join(f"file '{p}'\n" for p in seg_mp4s), encoding="utf-8")
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(slist),
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final_mp4)
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    ref_label = f"{surah}:{start_a}" if start_a == end_a else f"{surah}:{start_a}-{end_a}"
    yt_title = f"{entry['topic']} | Surah {surah_name} ({ref_label}) #Shorts"
    yt_desc = (
        f"{entry['topic']} — Surah {surah_name} ({ref_label})\n"
        f"Translation: Saheeh International\n\n"
        f"Please reflect and share.\n"
        f"#Quran #QuranTranslation #DivineGuidance #{surah_name.replace('-', '')} #IslamicShorts #Shorts"
    )
    dl_url = (
        f"https://github.com/{repo_slug}/releases/download/{release_tag}/{mp4_name}"
        if repo_slug and release_tag else mp4_name
    )

    send_telegram_if_configured(final_mp4, f"{yt_title}\n\n{yt_desc}")
    return {
        "id": entry["id"],
        "lang": lang,
        "topic": entry["topic"],
        "surah_name": surah_name,
        "reference": ref_label,
        "duration_s": round(probe_duration(final_mp4), 1),
        "file_name": mp4_name,
        "download_url": dl_url,
        "youtube_title": yt_title,
        "youtube_description": yt_desc,
        "created_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", help="Specific topic ID to render (default: next pending)")
    parser.add_argument("--reciter", default="Hudhaify_128kbps", help="EveryAyah folder name")
    parser.add_argument("--lang", choices=["en", "ur"], default="en", help="en (Saheeh Intl) or ur (Jalandhry)")
    parser.add_argument("--voice", default="", help="Override edge-tts voice (auto-picks en-GB-RyanNeural or ur-PK-AsadNeural)")
    parser.add_argument("--rate", default="-8%", help="edge-tts speaking rate")
    parser.add_argument("--out-dir", default="dist", help="Output folder for MP4")
    parser.add_argument("--repo-slug", default="", help="owner/repo for GitHub Release download link")
    parser.add_argument("--release-tag", default="", help="GitHub Release tag")
    args = parser.parse_args()

    topics = json.loads(TOPICS_FILE.read_text(encoding="utf-8"))
    target = None
    for item in topics:
        if args.id and item["id"] == args.id:
            target = item
            break
        if not args.id and item.get("status") == "pending":
            target = item
            break

    if not target:
        print("No pending topics left in topics_queue.json!")
        return

    chosen_voice = args.voice or ("ur-PK-AsadNeural" if args.lang == "ur" else "en-GB-RyanNeural")
    meta = render_passage(
        target,
        lang=args.lang,
        reciter=args.reciter,
        voice=chosen_voice,
        rate=args.rate,
        out_dir=ROOT / args.out_dir,
        repo_slug=args.repo_slug,
        release_tag=args.release_tag,
    )

    target["status"] = "ready"
    target["rendered_at"] = meta["created_at"]
    TOPICS_FILE.write_text(json.dumps(topics, indent=2), encoding="utf-8")

    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8")) if MANIFEST_FILE.exists() else []
    manifest = [m for m in manifest if m["id"] != meta["id"]]
    manifest.insert(0, meta)
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Rendered {meta['file_name']} ({meta['duration_s']}s) -> {meta['youtube_title']}")


if __name__ == "__main__":
    main()
