from PIL import ImageFont
font_path = r"C:\Windows\Fonts\arialbd.ttf"   # adjust if needed
for fs in (80, 160, 240, 320):
    try:
        f = ImageFont.truetype(font_path, fs)
        print(f"Loaded {font_path} size={fs} ascent/descent:", f.getmetrics())
    except Exception as e:
        print("Failed to load font at size", fs, ":", e)