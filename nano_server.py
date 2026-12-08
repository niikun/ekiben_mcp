import json
import os
import subprocess
from pathlib import Path
import pymupdf
from mcp.server.mcpserver import MCPServer, Image

OUT_DIR = Path(__file__).parent / "out"
FREECADCMD = "/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe"
INSPECT_SCRIPT = Path(__file__).parent /"freecad_inspect.py"
RUNS_DIR = Path("/mnt/c/Users/user/Desktop/ekiben2/成果物")
if not RUNS_DIR.exists():
    RUNS_DIR = Path(__file__).parent / "practice_runs"
CASES_DIR =Path(__file__).parent /"practice_cases"


mcp = MCPServer("ekiben-mcp")

@mcp.tool()
def add(a:int, b:int) -> int:
    """2つの整数a,bを足した値を返す"""
    return a + b

@mcp.tool()
def pdf_to_png(pdf_path:str, page:int, dpi: int = 150) -> str:
    """PDFの1ページをPNG画像にして保存し、保存先のパスを返す
    pdf_pathはWSLのパス（例：/mnt/c/Users/...。pageは1から数える。"""
    pdf = Path(pdf_path)
    if not pdf.exists():
        return f"ファイルが見つかりません： {pdf}"
    OUT_DIR.mkdir(exist_ok=True)
    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= doc.page_count:
            return f"pageは1-{doc.page_count}で指定してください。"
        pix = doc[page -1].get_pixmap(dpi=dpi)
        out = OUT_DIR/f"{pdf.stem}_p{page}.png"
        pix.save(out)
    return str(out)

@mcp.tool()
def view_pdf_page(pdf_path:str, page:int, dpi:int=100) -> Image| str:
    """PDFの１ページを画像にしてClaudeに見せる。図面の中身を確認したいときに使う
    pdf_pathはWSLのパス。pageは1から数える。エラーのときはstrを返す。"""
    pdf = Path(pdf_path)
    if not pdf.exists():
        return f"ファイルが見つかりません。{pdf}"
    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= doc.page_count:
            return f"pageは1-{doc.page_count}で指定してください。"
        pix = doc[page -1].get_pixmap(dpi=dpi)
        return Image(data=pix.tobytes("png"),format="png")

@mcp.tool()
def inspect_fcstd(fcstd_path: str, timeout: int = 60) -> str:
    """FreeCADのモデル(.FCStd)を開き、オブジェクトの数、位置、名前、サイズ(mm)を返す。
    fcstd_pathはWSLのパス（例：/mnt/c/Users/...）。ファイルは読むだけで変更しない。"""
    fcstd = Path(fcstd_path)
    if not fcstd.exists():
        return f"ファイルが見つかりません：{fcstd}"
    if fcstd.suffix != ".FCStd":
        return f".FCStdファイルを指定してください：{fcstd.name}"

    # ① スクリプトのパスをWindows形式に変換
    script_win = subprocess.run(
        ["wslpath", "-w", str(INSPECT_SCRIPT)], capture_output=True, text=True
    ).stdout.strip()
    # ② 開くファイルのパスは環境変数で渡す。WSLENVの「/p」でWindows形式に自動変換される
    env = {**os.environ, "FCSTD_PATH": str(fcstd), "WSLENV": "FCSTD_PATH/p"}

    # ③ FreeCADを起動して、終わるのを待つ（timeout秒で諦める）
    try:
        proc = subprocess.run(
            [FREECADCMD, script_win], env=env, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return f"FreeCADが{timeout}秒以内に終わりませんでした。ファイルが大きすぎるか、FreeCADが固まった可能性があります。"

    # ④ 出力から「RESULT 」の行だけ拾う
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            r = json.loads(line[len("RESULT "):])
            return (f"オブジェクト{r['objects']}個（うち形状あり{r['shapes']}個）、"
                    f"各オブジェクトの名前={r['object_names']} "
                    f"各オブジェクトの大きさ = {r['object_sizes']} mm "
                    f"各オブジェクトの位置(min=最小角, max=最大角) = {r['object_bbs']} mm")
    return f"FreeCADから結果が返りませんでした。終了コード{proc.returncode}、出力の最後：{proc.stdout[-300:]}"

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
        return "there is no json file in path"
    results = ""
    result_counts = 0
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if keyword in str(data):
            result = f"file_name: {path}\ncontents:{data}"
            results += result + "\n"
            result_counts += 1
    if results =="":
        return f"{keyword}を含む事例がありません。ほかの言葉で検索してください。"
    if result_counts >=10:
        return f"{keyword}を含む事例が10以上になりました。keywordを絞って検索してください。"
    return results

            
if __name__ == "__main__":
    mcp.run(transport="stdio")
