import json, os, sys
p = os.path.abspath(r".\overlays_for_clip01_with_icon.json")
print("Opening:", p)
if not os.path.exists(p):
    print("MISSING:", p)
    sys.exit(2)
# show raw first bytes and first 400 chars
with open(p, "rb") as f:
    b = f.read(6)
print("First 6 bytes (ints):", list(b))
try:
    with open(p, "r", encoding="utf-8") as f:
        raw = f.read()
    print("Read with utf-8 OK. Length:", len(raw))
    print("Raw first 400 chars:")
    print(raw[:400])
except Exception as e:
    print("utf-8 read error:", repr(e))
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            raw2 = f.read()
        print("Read with utf-8-sig OK. Length:", len(raw2))
        print("Raw (utf-8-sig) first 400 chars:")
        print(raw2[:400])
    except Exception as e2:
        print("utf-8-sig read error:", repr(e2))
        raise
# try json parse
try:
    data = json.loads(raw if 'raw' in locals() else raw2)
    print("Parsed type:", type(data).__name__)
    if isinstance(data, dict):
        print("Top-level keys:", list(data.keys())[:20])
    elif isinstance(data, list):
        print("List length:", len(data))
except Exception as e:
    print("JSON parse failed:", repr(e))
    sys.exit(3)