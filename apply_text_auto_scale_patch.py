import os, re, shutil, datetime

TARGET = os.path.join("clip_server", "reoverlay_with_png.py")
if not os.path.exists(TARGET):
    print("Target not found:", TARGET)
    raise SystemExit(2)

# backup with timestamp
bak = TARGET + ".bak." + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
shutil.copyfile(TARGET, bak)
print("Backup written to", bak)

# the replacement function (exact code you wanted)
replacement = """
from PIL import Image, ImageDraw, ImageFont

def make_text_png_auto_scale_cropped(text: str, font_path: str, target_width_px: int,
                                     start_fontsize: int = 24, stroke_ratio: float = 0.08,
                                     max_width: int = 2500, padding: int = 8) -> Tuple[str, int, int, int]:
    \"""
    Robust auto-scale + crop:
    - binary-searches for the largest fontsize that keeps rendered text width <= target_width_px
    - draws with stroke and then crops transparent borders so PNG tightly fits glyphs
    - returns (png_path, used_fontsize, rendered_w, rendered_h)
    \"""
    if not font_path:
        font_path = ""  # ImageFont will fallback to default

    def measure(fontsize: int):
        try:
            font = ImageFont.truetype(font_path, int(fontsize))
        except Exception:
            # fallback to default PIL font; note: default font ignores requested size
            font = ImageFont.load_default()
        dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        draw = ImageDraw.Draw(dummy)
        stroke_w = max(1, int(fontsize * stroke_ratio))
        # use textbbox for accurate measurement (Pillow >=8.0)
        try:
            bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
        except Exception:
            # fallback if textbbox unavailable
            w, h = draw.textsize(text, font=font)
            bbox = (0, 0, w, h)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        return int(w), int(h), font, stroke_w

    # binary search for best fontsize
    lo = start_fontsize
    hi = max(start_fontsize, start_fontsize * 8)
    # widen hi until measurement >= target or hi too large
    while True:
        w, h, _, _ = measure(hi)
        if w >= target_width_px or hi > max_width:
            break
        hi *= 2

    best_fs = lo
    while lo <= hi:
        mid = (lo + hi) // 2
        w, h, _, _ = measure(mid)
        if w <= target_width_px:
            best_fs = mid
            lo = mid + 1
        else:
            hi = mid - 1

    text_w, text_h, font, stroke_w = measure(best_fs)
    canvas_w = min(max_width, text_w + padding * 2 + stroke_w * 2)
    canvas_h = int(text_h + padding * 2 + stroke_w * 2)
    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    text_x = (canvas_w - text_w) // 2
    text_y = (canvas_h - text_h) // 2

    # draw with stroke if Pillow supports stroke_width
    try:
        draw.text((text_x, text_y), text, font=font, fill=(255,255,255,255),
                  stroke_width=stroke_w, stroke_fill=(0,0,0,255))
    except TypeError:
        # fallback: manual outline first, then main text
        for ox in range(-stroke_w, stroke_w+1):
            for oy in range(-stroke_w, stroke_w+1):
                if ox == 0 and oy == 0:
                    continue
                draw.text((text_x+ox, text_y+oy), text, font=font, fill=(0,0,0,255))
        draw.text((text_x, text_y), text, font=font, fill=(255,255,255,255))

    # Crop to non-transparent bbox so overlay PNG tightly fits the glyphs
    bbox = img.getbbox()
    if bbox:
        cropped = img.crop(bbox)
    else:
        cropped = img

    tmp = tempfile.NamedTemporaryFile(prefix="overlay_", suffix=".png", delete=False)
    cropped.save(tmp.name, format="PNG")
    tmp.close()
    ow, oh = cropped.size

    # DEBUG: print what we used so you can verify on console
    print(f"[DEBUG] make_text_png_auto_scale_cropped: text='{text[:40]}' used_font='{font_path}' fontsize={best_fs} png_size={ow}x{oh} target_px={target_width_px}")

    return tmp.name, best_fs, ow, oh
"""

# Load source
with open(TARGET, "r", encoding="utf-8") as f:
    src = f.read()

# Replace existing def if present
pattern = re.compile(r"def\s+make_text_png_auto_scale_cropped\s*\(.*?^\s*def\s+", re.S | re.M)
m = pattern.search(src)
if m:
    # insert replacement and preserve the following "def ..." by reattaching it
    # find start of match
    start = m.start()
    # find next top-level def after match (we used a lookahead; pattern captures until next def)
    # simpler approach: replace by finding 'def make_text_png_auto_scale_cropped' and then find next '\ndef ' after it
    idx = src.find("def make_text_png_auto_scale_cropped")
    if idx != -1:
        # find next top-level def after that
        next_def = src.find("\ndef ", idx+1)
        if next_def == -1:
            # replace to end
            new_src = src[:idx] + replacement
        else:
            new_src = src[:idx] + replacement + "\n" + src[next_def+1:]
    else:
        new_src = src + "\n" + replacement
else:
    # no existing function: append after imports near top
    insert_at = 0
    m2 = re.search(r"(^import\s+.+|^from\s+\S+\s+import\s+.+)", src, re.M)
    if m2:
        insert_at = src.find("\n", m2.end())+1
    new_src = src[:insert_at] + replacement + "\n" + src[insert_at:]

with open(TARGET, "w", encoding="utf-8") as f:
    f.write(new_src)

print("Patched", TARGET)