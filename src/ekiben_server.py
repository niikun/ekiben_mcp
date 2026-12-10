import json
import os
import subprocess
from pathlib import Path 
from typing import List
from mcp.server.mcpserver import MCPServer

FREECADCMD = Path("/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe")

RUNS_DIR = Path("/mnt/c/Users/user/Desktop/ekiben2/成果物")
if not RUNS_DIR.exists():
    RUNS_DIR = Path(__file__).parent.parent/ "practice_runs"
CASES_DIR =Path(__file__).parent.parent /"practice_cases"
    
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


@mcp.tool()
def get_state(run_id: str| None = None, project_name:str=None) -> str:
    """ekiben2の実行（案件）の今の状態を返す：工程、モデルの版、承認の状態、未解決事項、次にやること。
    run_idまたはproject_nameで検索することができる。
    run_idは実行ID（例：20261129-0820-a7k）。project_nameは図面名で確認できます。
    状態ファイルは読むだけで変更しない。"""
    # ① 実行IDからフォルダを探す（フォルダ名は「図面ID_実行ID」）
    if run_id :
        runs = list(RUNS_DIR.glob(f"*_{run_id}"))
        if not runs:
            return f"実行ID {run_id} のフォルダが {RUNS_DIR} にありません。project_nameで検索してみてください"

        state_file = runs[0] / "workflow_state.json"
    
        if not state_file.exists():
            return f"{runs[0].name} に workflow_state.json がありません。"
    elif not run_id and project_name:
        runs = list(RUNS_DIR.glob(f"{project_name}_*"))
        if not runs:
            return f"実行ID {project_name} に合致するフォルダが {RUNS_DIR} にありません。"
        if len(runs) > 1:
            return f"図面{project_name}のプロジェクトが{len(runs)}個あります。run_idを設定してください。"
        state_file = runs[0] / "workflow_state.json"
    else:       
        return "run_idまたはproject_nameを指定してください。"


    # ② JSONを読んで、Pythonの辞書にする
    state = json.loads(state_file.read_text(encoding="utf-8"))

    # ③ 承認は「読むだけ」。まだなければ「未承認」
    approval = state.get("approval")
    if approval:
        approval_text = f"{approval.get('status')}（{approval.get('revision')}、{approval.get('time')}）"
    else:
        approval_text = "未承認"

    # ④ 必要な項目だけを選んで、短い文章にする
    lines = [
        f"図面ID：{state.get('drawing_id')}",
        f"工程：{state.get('stage')}（{state.get('substage')}）",
        f"モデルの版：{state.get('model_revision')}",
        f"承認：{approval_text}",
        f"次にやること：{state.get('next_action')}",
        "未解決事項：",
    ]
    lines += [f"- {u}" for u in state.get("unresolved", [])] or ["- なし"]
    return "\n".join(lines)

@mcp.tool()
def search_cases(keyword:str)->str:
    """似た部品を作成するときに、過去の事例を確認したくなります。
    過去の事例を/practice_casesの中のjsonから、keywordをもとに検索して、
    file名と中身のjsonの値をstrで返す。
        Args: keyword: str,
        Returns: str
        出力は file_name:該当するファイルの名前と,contents:中身で構成される
        検索結果が複数の場合は、改行して返す
    """
    paths = list(CASES_DIR.glob("*.json"))
    if not paths:
        return f"{CASES_DIR}にファイルがありません。"
    results = ""
    result_counts = 0
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if keyword in str(data):
            result = f"file_name: {path}\ncontents:{data}"
            results += result + "\n"
            result_counts += 1
    if results =="":
        return f"{len(paths)}個のファイルのなかに、{keyword}を含む事例がありません。ほかの言葉で検索してください。"
    if result_counts >=10:
        return f"{keyword}を含む事例が10以上になりました。keywordを絞って検索してください。"
    return results

if __name__=="__main__":
    mcp.run(transport="stdio")


