import os
import subprocess
from pathlib import Path

FREECADCMD = Path("/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe")
def main() ->subprocess.Proc | str:
    timeout = 60
    script_path = os.environ["SCRIPT_PATH"]
    script_win = subprocess.run(
            ["wslpath", "-w", str(script_path)], capture_output=True, text=True
        ).stdout.strip()
    if not script_win:
        return f"スクリプトのパスをWindows形式に変換できませんでした：{INSPECT_SCRIPT}"
    try:
        proc = subprocess.run(
                [str(FREECADCMD), script_win], env=env, capture_output=True, text=True, timeout=timeout, encoding="cp932", errors="replace"
            )
    except subprocess.TimeoutExpired:
            return f"FreeCADが{timeout}秒以内に終わりませんでした。ファイルが大きすぎるか、FreeCADが固まった可能性があります。"
    return proc

if __name__ == "__main__":
     main()    