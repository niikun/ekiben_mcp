import subprocess
from pathlib import Path 
from mcp.server.mcpserver import MCPServer

FREECADCMD = Path("/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe")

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
            [str(FREECADCMD), "-c", "import FreeCAD; print('FCOK', FreeCAD.Version()[0] +'.' + FreeCAD.Version()[1])"],
            capture_output=True, text=True, encoding="cp932",errors="replace",timeout=60
        )
    except subprocess.TimeoutExpired:
        return "FreeCADが60秒以内に応答しませんでした。3Dは作れません。2D成果物で終了します。"
    for line in proc.stdout.splitlines():
        if line.startswith("FCOK "):
            return f"FreeCADを起動できました（バージョン {line[5:]}）。3Dモデルを作れます。"    
    return f"FreeCADは見つかりましたが、動きませんでした（終了コード{proc.returncode}）。出力の最後：{proc.stdout[-200:]!r}"

if __name__=="__main__":
    mcp.run(transport="stdio")


