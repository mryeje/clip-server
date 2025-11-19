# run_drawtext.py
import subprocess
from pathlib import Path

inp = Path(r"C:\Users\mryej\Documents\Python\Marketing tools\Clip Server\clips\processed\clip01_vertical.mp4")
out = inp.with_name(inp.stem + "_hook" + inp.suffix)

font = r"C:\Windows\Fonts\Inter-Bold.ttf"
# normalize to forward slashes and escape the colon for ffmpeg filter parser
font_ff = font.replace("\\", "/").replace(":", r"\:")

text = "HOOK"
start = 10.2
end = 22.7

vf = (
    f"drawtext=fontfile='{font_ff}':"
    f"text='{text}':"
    f"fontsize=80:fontcolor=white:"
    f"borderw=8:bordercolor=black:"
    f"x=(w-text_w)/2:y=10:"
    f"enable='between(t,{start},{end})'"
)

cmd = [
    "ffmpeg",
    "-y",
    "-i", str(inp),
    "-vf", vf,
    "-c:v", "libx264",
    "-crf", "18",
    "-preset", "fast",
    "-c:a", "copy",
    str(out),
]

print("Running:", " ".join(cmd))
subprocess.run(cmd, check=True)
print("Wrote:", out)