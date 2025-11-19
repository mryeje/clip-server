import importlib,traceback,sys
try:
    importlib.import_module("clip_server.app")
    print("IMPORT OK: clip_server.app")
except Exception:
    traceback.print_exc()
    sys.exit(1)
