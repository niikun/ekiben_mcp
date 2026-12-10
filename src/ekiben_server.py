import subprocess
from pathlib import Path 
from typing import List
from mcp.server.mcpserver import MCPServer

FREECADCMD = Path("/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe")

RUNS_DIR = Path("/mnt/c/Users/user/Desktop/ekiben2/成果物")
if not RUNS_DIR.exists():
    RUNS_DIR = Path(__file__).parent.parent/ "practice_runs"
    
mcp = MCPServer("ekiben")

@mcp.tool()
def check_environment() -> str:
    """このPCでFreeCADを実際に起動できるか確認し、結果を文章で返す。
    3Dモデルを作る工程（⑥）に進む前に、必ず最初に使う。
    確認だけで、ファイルは作らない・変更しない。"""
    if not FREECADCMD.exists():
        return f"FreeCADが見つかりません：{FREECADCMD}。FreeCADが入っていないため、3Dは作れません。2D成果物で終了します。"

    try:
        proc = subprocess.run(
            [str(FREECADCMD), "-c", "import FreeCAD; print('FCOK', FreeCAD.Version()[0] +'.' + FreeCAD.Version()[1]+'.' + FreeCAD.Version()[2])"],
            capture_output=True, text=True, encoding="cp932",errors="replace",timeout=60
        )
    except subprocess.TimeoutExpired as e:
        return f"FreeCADが60秒以内に応答しませんでした。3Dは作れません。2D成果物で終了します。エラー：{e}"
    for line in proc.stdout.splitlines():
        if line.startswith("FCOK "):
            return f"FreeCADを起動できました（バージョン {line[5:]}）。3Dモデルを作れます。"    
    return f"FreeCADは見つかりましたが、動きませんでした（終了コード{proc.returncode}）。出力の最後：{proc.stdout[-200:]}。エラー出力：{proc.stderr}"

@mcp.tool()
def list_runs() -> List[str]:
    """最初に作業のrun_idを確認するために、過去の成果物のなかに含まれるすべての事例について、
    '図面ID_実行ID'をlistとして出力する。もし、成果物がなければ練習データを使う。"""
    paths = list(RUNS_DIR.glob("*"))
    return [path.name for path in paths if path.is_dir()]


if __name__=="__main__":
    mcp.run(transport="stdio")


