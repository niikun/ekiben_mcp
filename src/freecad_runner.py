import os
import json
import runpy
import traceback

def main():
    script_path = os.environ["SCRIPT_PATH"]
    result = {"ok":True}
    try:
        proc = runpy.run_path(script_path, run_name="__main__")
    except Exception:
        result = {"ok":False, "error":traceback.format_exc()[-500:]}
    print("RESULT " + json.dumps(result))

main()

