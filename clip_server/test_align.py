import importlib.metadata as md
import torch

try:
    whisperx_ver = md.version("whisperx")
except Exception:
    whisperx_ver = "<not-found-or-no-metadata>"

print("whisperx:", whisperx_ver)
print("torch:", getattr(torch, "__version__", "<no-version>"), "cuda:", torch.cuda.is_available())

try:
    import whisperx
    print("Trying to load align model (may download files)...")
    try:
        loaded = whisperx.load_align_model(language_code="en", device="cpu")
    except TypeError:
        loaded = whisperx.load_align_model("en", "cpu")
    print("load_align_model returned type:", type(loaded))
    if isinstance(loaded, tuple):
        print("tuple element types:", [type(x).__name__ for x in loaded])
    else:
        # show a short repr to help debugging
        print("repr(loaded) (short):", repr(loaded)[:400])
except Exception as e:
    print("load_align_model error:", e)