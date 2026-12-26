import re
import sys
import json
import os
import csv
import subprocess
from pathlib import Path
import hashlib
import secrets
import shutil
from datetime import datetime
from typing import Literal
from collections import Counter
import pymupdf
import ezdxf
from ezdxf.addons.drawing import Frontend, RenderContext, layout, config
from ezdxf.addons.drawing import pymupdf as dxf_pymupdf
from ezdxf.fonts import fonts
from ezdxf import bbox
from mcp.server.mcpserver import Image, MCPServer
from feature_png import draw_features_png
from record_md import format_record_md
from underlay_dxf import pdf_page_to_dxf

FREECADCMD = Path("/mnt/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe")
INSPECT_SCRIPT = Path(__file__).parent / "freecad_inspect.py"
OUT_DIR = Path(__file__).parent.parent / "out"
RUNS_DIR =  Path(__file__).parent.parent/ "practice_runs"
CASES_DIR =Path(__file__).parent.parent / "practice_cases"
NEXT_SUBSTAGE = {"①": "②", "②":"③","③":"④","④":"⑤","⑤":"⑥","⑥":"end"}
NEXT_ACTION = {
    "③":"view_pdf_pageを使って、全ページの確認、3表を作る。",
    "④":"3表(analysis/)と原図をもとに部品図DXFを作る。write_case_scriptで書き、run_pythonで実行し、view_dxfで寸法と文字を確認する。仮の値は図面の注記に書く。PDF・部品リストCSVなどを作る道具は未作成。",
    "⑤":"未設定",
    "⑥":"未設定"
}
SCALE_CHOICES = (1, 2, 5, 10)            
DRAWING_AREA = (190, 175)                
MM = 72 / 25.4                           
PDF_FONT = "/mnt/c/Windows/Fonts/msgothic.ttc"
LINE_WEIGHTS = {"OUTLINE": 50, "RECESS": 35}   
TITLE_X0, TITLE_X1, TITLE_Y0 = 206, 287, 24   
PENDING_CHARS = 24                        

mcp = MCPServer("ekiben")

@mcp.tool()
def build_record(run_id:str, rev:str, memo:str) ->dict | str:
    """成果物を作ったあと、rev ごとの区切りで1回使います。結果は各プロジェクトのrevごとに記録されます。
    （例：out/判断根拠と処理記録_rev01.md）など。道具は事実を記録し、Agentが採用理由や気づきをmemoに残して
    revの状況を人間にわかるように記録します。
    記録されるのは、
        道具が自動で書く事実：
            入力：input/ の PDF と、その場で計算した SHA-256
            3表・部位表：analysis/*.json の中身
            成果物一覧：out/ の rev（引数）のファイルと、サイズ・SHA-256（記録の md 自身は含めない）
            質問：unresolved の全件。open は「保留・仮採用」、answered は「回答（user_quote 付き）」
            実行履歴：script_runs（どのスクリプトを、いつ、成功か失敗か）
        Agent が書く部分：memo（採用理由や気づきを書いた文章（事実ではなくAgentの主張として記録される）。
        md では「Agentの記述（未検証）」という見出しで分けます。
    Args:
        run_id   プロジェクトのrun_id
        rev      進行中のバージョン番号（例：rev01 など）。
        memo     Agentが記録しているmemo
    Returns:
        dict:   "md":str       保存したfile名
                "output":int   成果物一覧の件数（md は除く）
                "open": int    未解決の疑問の個数
        エラーの場合はエラーを返す。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not re.fullmatch(r"\d{8}-\d{4}-[0-9a-z]+", run_id):
        return f"run_idの形が正しくありません(例:20261213-2004-43f)。現在の形:{run_id}"
    if not rev:
        return "revを指定してください。"
    if not re.fullmatch(r"rev\d{2,}",rev):
        return f"revを正しい形にしてください(例:rev01)。現在の形:{rev}"
    project_path = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_path:
        return f"{run_id}に合致するプロジェクトがありません。"
    input_path = list(project_path[0].glob("input/*.pdf"))
    if not input_path:
        return "input/にpdfがありません。"
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"workflow_state.jsonを取得できませんでした。エラー：{state}"
    input_sha256 = hashlib.sha256(input_path[0].read_bytes()).hexdigest()
    recorded_sha256 = state.get("input_sha256")
    if recorded_sha256 and recorded_sha256 != input_sha256:
        return (f"input/ の PDF の SHA-256（{input_sha256[:8]}）が、workflow_state.json の記録"
                f"（{recorded_sha256[:8]}）と違います。PDF が差し替わった可能性があります。人に確認してください。")
    analysis_path = list(project_path[0].glob("analysis/*.json"))
    if not analysis_path:
        return "analysisにjsonファイルがありませんでした。"
    analysis = {}
    for path in analysis_path:
        if path.suffix == ".json":
            with open(path, "r", encoding="utf-8") as f:
                analysis[path.stem] = json.load(f)
    out_path = project_path[0] / "out"
    out_datas = list(out_path.glob(f"*_{rev}.*"))
    out_datas += list(out_path.glob(f"*_{rev}_*"))
    outputs = []
    for out in out_datas:
        if out.suffix == ".md":
            continue
        sha = hashlib.sha256(out.read_bytes()).hexdigest()[:8]
        size = os.path.getsize(out)
        outputs.append({"file":out.name, "size":size, "hash":sha})
    if not outputs:
        return f"{out_path.name}に{rev}の生成物が、まだありません。"
    unresolved = state.get("unresolved",[])
    script_runs = state.get("script_runs",[])
    input_file = input_path[0].name
    process_path = out_path / f"判断根拠と処理記録_{rev}.md"
    if process_path.exists():
        return f"{process_path}がすでにあります。別のrevをつくるか、人に消してもらってください。"
    result = format_record_md(run_id, rev, input_file, input_sha256, analysis,
                              outputs, unresolved, script_runs, memo)
    open_counts = 0
    for ur in unresolved:
        if ur.get("status","") == "open":
            open_counts += 1
    process_path.write_text(result, encoding="utf-8")
    return {"md":process_path.name, "output":len(outputs),"open":open_counts}

@mcp.tool()
def check_outputs(run_id:str, rev:str) ->dict | str:
    """
    ④が終わったか確認するときに使います。必要なoutputがそろっているか確認するためのツール。
    ツールはpresent(すでにできている成果)とmissing(足りない成果)を返します。
    Args:
            run_id   プロジェクトのrun_id
            rev      進行中のバージョン番号（例：rev01 など）。
        Returns:
            dict:   "rev":str      確認したバージョン番号
                    "present":list すでにできている成果物list:[部品番号, 種類] の組（例 ["P01","dxf"]）
                    "missing":list まだできていない成果のlist:[部品番号, 種類] の組（例 ["P01","dxf"]）
                    presentに修正指示用のpngが入ることもある。
            エラーの場合はエラーを返す。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not re.fullmatch(r"\d{8}-\d{4}-[0-9a-z]+", run_id):
        return f"run_idの形が正しくありません(例:20261213-2004-43f)。現在の形:{run_id}"
    if not rev:
        return "revを指定してください。"
    if not re.fullmatch(r"rev\d{2,}",rev):
        return f"revを正しい形にしてください(例:rev01)。現在の形:{rev}"
    project_path = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_path:
        return f"{run_id}に合致するプロジェクトがありません。"
    parts_path = project_path[0] / "analysis/parts.json"
    if not parts_path.exists():
        return f"{run_id}のanalysisにparts.jsonがありません。"
    with open(parts_path, "r", encoding="utf-8") as f:
        parts = json.load(f)
    parts_names = [part["部品番号"] for part in parts]
    out_path = project_path[0] / "out"
    out_datas = list(out_path.glob(f"*_{rev}.*"))
    out_datas += list(out_path.glob(f"*_{rev}_*"))
    outputs = []
    for out in out_datas:
        outputs.append(out.name)
    file_types = ["dxf","pdf","png" ]
    goal = []
    for parts_name in parts_names:
        for type in file_types:
            goal.append((parts_name, type))
    presents = []
    missing = []
    for out in outputs:
        outs = out.split("_")
        if outs[0] in parts_names:
            if out.endswith(".dxf"):
                presents.append((outs[0],"dxf"))
            elif out.endswith(".png"):
                presents.append((outs[0],"png"))
            elif out.endswith(".pdf"):
                presents.append((outs[0],"pdf"))
            else:
                pass
    for g in goal:
        if not g in presents:
            missing.append(g)
    if f"部品リスト_{rev}.csv" in outputs:
        presents.append(("部品リスト","csv"))
    else:
        missing.append(("部品リスト","csv"))
    if f"判断根拠と処理記録_{rev}.md" in outputs:
        presents.append(("判断根拠と処理記録","md"))
    else:
        missing.append(("判断根拠と処理記録","md"))
    return {"rev":rev, "present":presents, "missing":missing}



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
def list_runs() -> list[str]:
    """最初に作業のrun_idを確認するために、過去の成果物のなかに含まれるすべての事例について、
    '図面ID_実行ID'をlistとして出力する。もし、成果物がなければ練習データを使う。"""
    paths = list(RUNS_DIR.glob("*"))
    return [path.name for path in paths if path.is_dir()]

@mcp.tool()
def get_state(run_id: str| None = None, project_name:str | None=None) -> str:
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
            return f"project name {project_name} に合致するフォルダが {RUNS_DIR} にありません。"
        if len(runs) > 1:
            return f"図面{project_name}のプロジェクトが{len(runs)}個あります。run_idを設定してください。"
        state_file = runs[0] / "workflow_state.json"
        if not state_file.exists():
            return f"{runs[0].name} に workflow_state.json がありません。"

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
    if len(state.get("unresolved",[])) > 0:
        for u in state.get("unresolved",[]):
            lines.append(f"{u.get('id','?')}({u.get('status','?') })"
                        f"課題:{u.get('text','?')},"
                        f"決定者:{u.get('decider','?')}"
                        f"回答:{u.get('answer', '?')}"
                                )
    else:
        lines.append("なし")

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

@mcp.tool()
def pdf_to_png(pdf_path:str, page:int, dpi: int = 150) -> str:
    """PDFの画像を読みたいときに、PNG画像にして保存し、保存先のパスを返す
    pdf_pathはWSLのパス（例：/mnt/c/Users/...。pageは1から数える。"""
    if pdf_path[-4:].lower() != ".pdf":
        return f"{pdf_path}がpdfではありません。.pdfファイルを指定してください。"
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
def make_underlay_dxf(run_id: str, page: int, pt_per_mm: float, scale_basis: str) -> dict | str:
    """
    原図pdfから下図を作成するときに使うツール。pdfの線・文字を尺度でmmに直して、dxfに直して写して灰色にする。
    Args:
        run_id       プロジェクトのrun_id
        page         対象のページ
        pt_per_mm    実物 1mm が紙の上で何 pt か。
        scale_basis  pt_per_mmを決めた根拠
    Returns:
        dict:   
            names:list[dict]   
                dxf  :           ファイルの名前のリスト
                lines:           描いたlineの数
                curves:          描いたcurveの数
                rects:      描いた四角形の数
                texts:           textの数
                page_size_mm:    1pageのサイズ
            pt_per_mm    寸法線の長さ(pt) / 寸法値(mm)
            scale_basis  pt_per_mmを決めた根拠
        エラーの場合は、strでエラーの理由を返す。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not re.fullmatch(r"\d{8}-\d{4}-[0-9a-z]+", run_id):
        return f"run_idの形が正しくありません(例:20261213-2004-43f)。現在の形:{run_id}"
    if not page:
        return "pageを指定してください。"
    if not pt_per_mm:
        return "pt_per_mmを指定してください。"
    if not 0 < pt_per_mm < 5:
        return f"{pt_per_mm}は0～5で指定してください。"
    if not scale_basis.strip():
        return "scale_basisを指定してください。"
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    input_dir = project_dir[0] / "input"
    if not input_dir.exists():
        return f"{run_id}に、{input_dir}がありません。"
    pdf_paths = list(input_dir.glob(f"*.pdf"))
    if not pdf_paths:
        return f"{input_dir}にpdfがありません。"
    with pymupdf.open(pdf_paths[0]) as doc:
        if not 1 <= page <= doc.page_count:
            return f"{pdf_paths[0]}の{page}は1-{doc.page_count}で指定してください。"
    outputs = []
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした。エラー:{state}"
    work_dir = project_dir[0] / "work"
    work_dir.mkdir(exist_ok=True)
    dst = work_dir / f"{pdf_paths[0].stem}_下図_p{page}.dxf"
    try:
        output = pdf_page_to_dxf(pdf_paths[0], page, pt_per_mm, dst)
        outputs.append(output)
    except Exception as e:
        return f"{pdf_paths[0]}のpdfをdxfにする際にエラーが生じました.同じ下図がある場合、作り直すなら人が消してください{e}"
    results = {"names":outputs, "pt_per_mm":pt_per_mm, "scale_basis":scale_basis}
    state["under_lay"] = results
    res = write_workflow_state(run_id, state)
    if isinstance(res, str):
        return f"workflow_state.jsonに{results}を保存できませんでした。エラー：{res}"
    return results


@mcp.tool()
def view_pdf_page(pdf_path:str, page:int, dpi:int=100) -> Image| str:
    """PDF図面を読みたいときに、PDFのうち指定した1ページを画像にしてClaudeに見せる。
    図面の中身を確認したいときに使う。
    pdf_pathはWSLのパス。pageは1から数える。エラーのときはstrを返す。"""
    if pdf_path[-4:].lower() != ".pdf":
        return f"{pdf_path}がpdfではありません。.pdfファイルを指定してください。"
    pdf = Path(pdf_path)
    if not pdf.exists():
        return f"ファイルが見つかりません。{pdf}"
    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= doc.page_count:
            return f"pageは1-{doc.page_count}で指定してください。"
        pix = doc[page -1].get_pixmap(dpi=dpi)
        return Image(data=pix.tobytes("png"),format="png")

@mcp.tool()
def render_features_png(run_id:str, part_id:str, name:str) -> dict | str:
    """features.jsonとdxfファイルの差を確認したいときに使う。
    features.jsonとdxfをpngにして一緒に配置するツール。
    Args:
        run_id: str   プロジェクトのrun_id
        part_id: str  パーツのid
        name:         重ねる先のdxfファイルの名前
    Returns:
        dict:
            "drawn": drawn      描いた部位ID
            "outside_outline":  図の外形の外にある部位ID
            "scale_px_per_mm":  表示尺度
            "size": [W, H]      サイズ
            "png":              保存したpngの名前
        エラーの場合は理由をstrで返す。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not part_id:
        return "part_idを指定してください。"
    if not name:
        return "dxfのファイル名を指定してください。"
    if not name.endswith(".dxf"):
        return f"{name}はdxfファイルではありません。"
    if "/" in name:
        return f"{name}に不正な文字が入っています。"
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    features_path = project_dir[0] / "analysis/features.json"
    if not features_path.exists():
        return f"{features_path}にfeatures.jsonがありません。"
    with open(features_path, "r", encoding="utf-8") as f:
        features = json.load(f)
    features_list = []
    for feature in features:
        if feature["部品"] == part_id:
            features_list.append(
                {"部位ID":feature["部位ID"],
                "種別":feature["種別"],
                "状態":feature["状態"],
                "採用値":feature["採用値"],
                "x_min":float(feature["x_min"]),
                "x_max":float(feature["x_max"]),
                "y_min":float(feature["y_min"]),
                "y_max":float(feature["y_max"])}
            )
    if not features_list:
        return f"{part_id}に当てはまる部品が{[feature["部品"] for feature in features]}ありませんでした。"
    dxf_path = project_dir[0] / "out" / f"{name}"
    if not dxf_path.name == name:
        return f"{name}が正しくありません。"
    if not dxf_path.exists():
        return f"{dxf_path}にファイルがありません。"
    dst = project_dir[0] / "out" / f"{name[:-4]}_部位.png" 
    if dst.exists():
        return f"{dst}にすでにファイルがあります。別のdxfを指定するか。どうしても、作成が必要なら、そのファイルを消すようにユーザーに相談してください。"
    headers = get_part_titleblocks(run_id)
    if isinstance(headers, str):
        return f"{run_id}のparts.jsonからヘッダーを抽出できませんでした。エラー:{headers}"
    for header in headers:
        if part_id == header["name"].split(" ")[0]:
            result = draw_features_png(dxf_path, features_list, dst, header["name"])
            result["png"] = dst.name
            return result
    return f"{part_id}に合致するtitleがparts.jsonにありません。"

def pick_scale(width:float, height: float) -> int | None:
    """外形（mm）が枠に収まる、いちばん大きい尺度の分母を返す。
    どれも入らなければ None。"""
    for n in SCALE_CHOICES:
        if width / n <= DRAWING_AREA[0] and height / n <= DRAWING_AREA[1]:
            return n
    return None

def dxf_to_drawing_pdf(dxf_path: Path) -> tuple:
    """DXFを読み、図だけのPDFにする。(PDF, 尺度の分母, (外形の幅, 高さ)) を返す。
    DXFのファイルは変えない（読んで、メモリの上だけで加工する）。"""
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    for e in list(msp.query("TEXT")):
        if e.dxf.layer == "NOTE" and e.dxf.insert.y < -50:
            msp.delete_entity(e)
    ext = bbox.extents(msp)
    if not ext.has_data:
        raise ValueError("DXFに図形がありません")
    width, height = ext.size.x, ext.size.y
    n = pick_scale(width, height)
    if n is None:
        raise ValueError(f"外形 {width:.0f}×{height:.0f} mm は、1:{SCALE_CHOICES[-1]} でも枠に入りません")
    for layer in doc.layers:
        layer.dxf.lineweight = LINE_WEIGHTS.get(layer.dxf.name, 18)
    cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
                               color_policy=config.ColorPolicy.BLACK)
    backend = dxf_pymupdf.PyMuPdfBackend()
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(msp)
    page = layout.Page(DRAWING_AREA[0], DRAWING_AREA[1], layout.Units.mm, margins=layout.Margins.all(0))
    data = backend.get_pdf_bytes(page, settings=layout.Settings(scale=1 / n, fit_page=False))
    return pymupdf.open("pdf", data), n, (width, height)

def put_text(sheet, rect_mm: tuple, text: str, sizes: tuple) -> bool:
    """枠に入る最大の文字サイズで書く。どの大きさでも入らなければ False（何も書かない）。"""
    rect = pymupdf.Rect(*[v * MM for v in rect_mm])
    for size in sizes:
        if sheet.insert_textbox(rect, text, fontsize=size, fontname="jp", fontfile=PDF_FONT) >= 0:
            return True
    return False

@mcp.tool()
def get_part_titleblocks(run_id:str) -> list | str:
    """
    各部品の表題欄の値と、その部品に関わる未解決の質問（pending）を返す。PDF は作らない。PDF にするのは render_part_pdf。
    Args:
        run_id: str    プロジェクトのrun_id
    Returns:
        list:  各partsの表題のdictをリストにして返す。
            dict:
                "name":str            パーツの名前
                "count":str           パーツの個数
                "material":str        パーツの材質  
                "thin":str            パーツの厚み
                "process":str         パーツの工程
                "part_mm":str         単位
                "pending":list[dict]  [{"id":質問番号,"text":未解決の質問}]。答えが出たら、除外される。
        エラーが出た場合はstrで理由を返す。
    """
    if not run_id:
        return f"run_idを指定してください。"
    project_path = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_path:
        return f"{run_id}に合致するプロジェクトがありません。"
    state_path = project_path[0] / "workflow_state.json"
    if not state_path.exists():
        return f"{run_id}にworkflow_state.jsonがありません。"
    with open(state_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    unresolved = state["unresolved"]
    parts_path = project_path[0] / "analysis/parts.json"
    if not parts_path.exists():
        return f"{parts_path}にparts.jsonがありません。"
    with open(parts_path, "r", encoding="utf-8") as f:
        parts_json = json.load(f)
    part_headers = []
    for i, part in enumerate(parts_json,start=1):
        part_unresolved = []
        for question in unresolved:
            if part["部品番号"] in question.get("parts",[part["部品番号"]]) or "全体" in question.get("parts",[]):
                if question["status"] == "open":
                    part_unresolved.append({"id":question["id"],"text":question["text"]})
        try:
            part_name = part["部品番号"] + " " + part["名称（仮）"] + " (名称は仮)"
            part_count = part["数量"]
            part_material = part["材質"]
            part_thin = part["板厚または断面"]
            part_process = "溶接前 購入素材: " + part["購入素材形状"]
            part_mm = "mm"
            # scaleは未設定            
            part_headers.append({
                "name":part_name,
                "count":part_count,
                "material":part_material,
                "thin":part_thin,
                "process":part_process,
                "part_mm":part_mm,
                "pending":part_unresolved
            })
        except Exception as e:
            return f"{i}番目の部品で、parts.jsonから表題を抽出できませんでした。エラー{e}"
    return part_headers
        
@mcp.tool()
def render_part_pdf(run_id: str, part_id: str, name: str) -> dict | str:
    """部品図DXFから、A4横の確認用PDFを out/ に作る。尺度は図の外形から自動で選ぶ。
    表題欄は analysis/parts.json から、保留欄は workflow_state.json の未解決の質問から作る
    （答えが出た質問は載らない）。DXFは変えない。同じ名前のPDFがあれば上書きせず断る。
    write_case_script と run_python で DXF を作り、view_dxf で確認したあとに使う。
    作ったあとは view_pdf_page で、寸法・文字の重なり・日本語の表示を目で確認すること。
    Args:
        run_id: str   プロジェクトのrun_id
        part_id: str  parts.json の部品番号（例："P02"）
        name: str     out/ にある部品図DXFのファイル名（例："P02_溶接前_rev01_v2.dxf"）
    Returns:
        dict: pdf（保存先のファイル名）、scale（例："1:2"）、extent_mm（図の外形 幅・高さ）、
              pending（載せた保留の質問の件数）
        エラーのときは理由を str で返す。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not part_id:
        return "part_idを指定してください。"
    if not name or name[-4:].lower() != ".dxf":
        return f"nameは .dxf のファイル名にしてください。受け取った値：{name!r}"
    if Path(name).name != name:
        return f"{name}はファイル名だけにしてください（フォルダは付けません）。"
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に該当するプロジェクトがありません。"
    out_dir = project_dir[0] / "out"
    dxf_path = out_dir / name
    if not dxf_path.exists():
        return f"{out_dir}に{name}がありません。"
    dst = out_dir / (Path(name).stem + ".pdf")
    if dst.exists():
        return f"{dst.name}はすでにあります。上書きしません。別のDXF名にするか、人が消してください。"
    titles = get_part_titleblocks(run_id)
    if isinstance(titles, str):
        return titles
    title = next((t for t in titles if t["name"].startswith(part_id + " ")), None)
    if title is None:
        return f"{part_id}がparts.jsonにありません。ある部品：{[t['name'].split()[0] for t in titles]}"
    try:
        drawing, n, (width, height) = dxf_to_drawing_pdf(dxf_path)
    except Exception as e:
        return f"{name}を図にできませんでした：{e}"

    drawing_name = project_dir[0].name[:-len(run_id) - 1]            # 「図面名_run_id」の図面名
    rev = next((t for t in Path(name).stem.split("_") if t.startswith("rev")), "rev?")
    scale_text = "1:1" if n == 1 else f"1:{n}（A4に収めるため縮小。図中の寸法値を使う）"
    rows = [
        ("図名", "部品図（溶接前の単品形状）"),
        ("図番／版", f"{drawing_name} ／ {rev}"),
        ("部品番号", title["name"]),
        ("数量", title["count"]),
        ("材質", title["material"]),
        ("板厚", title["thin"]),
        ("工程", title["process"]),
        ("単位", title["part_mm"]),
        ("尺度", scale_text),
        ("投影法", "第三角法（仮）"),
        ("断面", "なし"),
    ]
    sheet_doc = pymupdf.open()
    sheet = sheet_doc.new_page(width=297 * MM, height=210 * MM)
    sheet.draw_rect(pymupdf.Rect(8 * MM, 8 * MM, 289 * MM, 202 * MM), width=0.8)
    sheet.show_pdf_page(pymupdf.Rect(10 * MM, 24 * MM, (10 + DRAWING_AREA[0]) * MM, (24 + DRAWING_AREA[1]) * MM), drawing, 0)
    put_text(sheet, (10, 10, 287, 22), "確認用（未承認・加工／発注不可）  DRAFT - REVIEW ONLY", (14,))
    sheet.draw_rect(pymupdf.Rect(TITLE_X0 * MM, TITLE_Y0 * MM, TITLE_X1 * MM, 200 * MM), width=0.5)
    y = TITLE_Y0 + 2
    for key, value in rows:
        h = 4.5 * (1 + len(value) // 16) + 2
        sheet.draw_rect(pymupdf.Rect(TITLE_X0 * MM, y * MM, (TITLE_X0 + 16) * MM, (y + h) * MM), width=0.3)
        sheet.draw_rect(pymupdf.Rect((TITLE_X0 + 16) * MM, y * MM, TITLE_X1 * MM, (y + h) * MM), width=0.3)
        put_text(sheet, (TITLE_X0 + 1, y + 1, TITLE_X0 + 16, y + h), key, (8,))
        if not put_text(sheet, (TITLE_X0 + 17, y + 1, TITLE_X1, y + h), value, (8, 7, 6)):
            return f"表題欄の「{key}」の文が長すぎて入りません：{value[:30]}…"
        y += h
    pending = title["pending"]
    lines = [f"{q['id']} {q['text'][:PENDING_CHARS]}{'…' if len(q['text']) > PENDING_CHARS else ''}" for q in pending]
    memo = "【保留・未確定】（質問の全文は workflow_state.json）\n" + ("\n".join(lines) if lines else "なし")
    if not put_text(sheet, (TITLE_X0 + 1, y + 3, TITLE_X1 - 1, 199), memo, (7.5, 7, 6.5, 6, 5.5, 5)):
        return "保留の欄が、いちばん小さい文字でも入りません。質問の件数が多すぎます。"
    sheet_doc.subset_fonts()                     # 使った文字だけをフォントから残す（8.5MB → 約0.1MB）
    sheet_doc.save(dst, garbage=4, deflate=True)
    return {"pdf": dst.name, "scale": f"1:{n}", "extent_mm": [round(width), round(height)], "pending": len(pending)}


@mcp.tool()
def view_dxf(run_id:str, name:str, target:Literal["out","work"]="out") -> Image | str:
    """dxfファイルを作成したときに、中身を確認するために使うツール。
    targetで確認先を変更できる。
    Args: 
        run_id: str  プロジェクトのrun_id
        name : str  確認したいdxfのファイル名（例:example.dxf）
        target:Literal["out","work"]  out:部品図などの成果を確認、work: 下図を確認。
    Returns:
        img :Image  画像
        エラーのときはその理由をstrで返す。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not name:
        return "nameを指定してください"
    if name[-4:].lower() != ".dxf":
        return f"{name}はdxfファイルにしてください"
    if "/" in name or "\\" in name:
        return f"{name}に/または\\が含まれています。nameはファイル名だけにしてください。"    
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に該当するプロジェクトがありません。"
    target_dir = project_dir[0]/ target
    if not target_dir.exists():
        return f"{target_dir}がありません。"
    dxf_path = target_dir / f"{name}"
    if not dxf_path.exists():
        return f"{target_dir}に{name}がありません。確認してください。"
    if dxf_path.name != name:
        return f"{name}はファイル名だけにしてください。"
    try:
        fonts.font_manager.scan_folder(Path("/mnt/c/Windows/Fonts"))
        doc = ezdxf.readfile(dxf_path)
        for style in doc.styles:
            style.dxf.font = "msgothic.ttc"
        backend = dxf_pymupdf.PyMuPdfBackend()
        cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
                                color_policy=config.ColorPolicy.BLACK)
        Frontend(RenderContext(doc), backend,config=cfg).draw_layout(doc.modelspace())
        page = layout.Page(297,210,layout.Units.mm,margins=layout.Margins.all(10))
        png = backend.get_pixmap_bytes(page, fmt="png", dpi=100)
        return Image(data=png, format="png")
    except Exception as e:
        return f"{name}を読み込んでpngに変換できませんでした:{e}"
    
def get_text(e) -> str:
    # TEXT なら e.dxf.text、MTEXT なら e.text を返す
    if e.dxftype() == "TEXT":
        return e.dxf.text
    else:
        return e.text

@mcp.tool()
def check_dxf(run_id:str, name:str, target:Literal["out","work"]="out") -> dict | str:
    """
    保存済みのDXFファイルを、/analysisの3表（寸法対応表など）と照合したいとき、DXFに入った実際の情報を確認するために使うツール。
    run_python で DXF を保存したあとに使う。見た目は view_dxf、数値はこの道具で確認する。
    下図のdxf確認をしたいときは、target="work"にすれば、切り替えて使える。
    Args: 
        run_id : str                     projectのrun_id
        name: str                        dxfファイルの名前。
        target:Literal["out","work"]     out:部品図などの成果物。work:下図。
    Returns:
        dict:
            layers: dict[str,int]        レイヤー名ごとの図形の数
            outline_size: list[float]    OUTLINEレイヤー全体の幅と高さ(mm)。複数のビューを含む場合は全体の大きさ,OUTLINEレイヤーがない場合は空のリスト[]。
            circles: list                円の [レイヤー, 直径, 中心x, 中心y]
            dimensions: list[float]      寸法の測定値(mm)
            non_ascii: list[str]         半角以外の文字を含む文字列（図面と寸法ブロックの中） get_textを使います。
            outline_vertices             OUTLINEレイヤーの折れ線ごとの頂点の座標の一覧。頂点だけ。頂点の間の円弧（長穴の端など）は含まない。
            errorの場合は、strで理由を出力します。
    """
    if not run_id:
        return "run_idを指定してください。"
    if not name:
        return "確認するdxfのnameを指定してください。"
    if name[-4:].lower() != ".dxf":
        return f"{name}はdxfファイルにしてください"
    if "/" in name or "\\" in name:
        return f"{name}に/または\\が含まれています。nameはファイル名だけにしてください。"    
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    dxf_path = project_dir[0] / target / name
    if dxf_path.name != name:
        return f"{name}が不正なpathになっています。"
    if not dxf_path.exists():
        return f"{dxf_path}にファイルがありません。"
    try:
        doc = ezdxf.readfile(dxf_path)
        msp = doc.modelspace()
        layers = dict(Counter([e.dxf.layer for e in msp]))
        circles = []
        for c in msp.query("CIRCLE"):
            circles.append(
                [c.dxf.layer, round(c.dxf.radius*2, 1), round(c.dxf.center.x, 1), round(c.dxf.center.y, 1)]
            )
        outline = bbox.extents(msp.query("*[layer=='OUTLINE']"))
        if outline.has_data:
            outline_size = [round(outline.size.x,1), round(outline.size.y, 1)]
        else:
            outline_size = []
        dimensions = []
        for d in msp.query("DIMENSION"):
            dimensions.append(round(d.get_measurement(), 1))
        nonascii_text = []
        for e in msp.query("TEXT MTEXT"):
            current_text = get_text(e)
            if not current_text.isascii():
                nonascii_text.append(current_text)
        for d in doc.blocks:
            for e in d.query("TEXT MTEXT"):
                current_text = get_text(e)
                if not current_text in nonascii_text:
                    if not current_text.isascii():
                        nonascii_text.append(current_text)
        outline_vertices = []
        for e in msp.query("LWPOLYLINE[layer=='OUTLINE']"):
            points = e.get_points("xy")
            outline_vertices.append(points)
        return {"layers":layers, "circles":circles, "dimensions":dimensions, "outline_size":outline_size,  "non_ascii":nonascii_text, "outline_vertices":outline_vertices}
    except Exception as e:
        return f"{dxf_path}を確認することができませんでした。エラー：{e}"   
     
@mcp.tool()
def check_csv(run_id:str,name:str) -> dict | str:
    """
    run_python で CSV を保存したあとに使う。３表(parts.json)・材料表と部品表を照合するとき、
    out/にある部品表のデータを見た目ではなく、中身の値を確認する確認するために使うツール。
    Args:
        run_id: str     プロジェクトのrun_id
        name:str        csvのファイル名
    Returns:
        dict:
            header: list(str)       csvのheader[図番,部品ID,外形寸法X(mm),外形寸法Y(mm),外形寸法Z(mm),個数,部品体積(cm³),比重,単重(kg),合計重量(kg),単価,価格,注記]
            rows:list(dict)
                dict:
                    図番: str            図番の名前
                    部品ID: str          部品の名前
                    外形寸法X(mm):str    部品の寸法のうちx(mm)
                    外形寸法Y(mm):str    部品の寸法のうちy(mm)
                    外形寸法Z(mm):str    部品の寸法のうちz(mm)
                    個数:str             部品の個数
                    部品体積(cm³):str    体積（㎤）
                    比重:str             部品の比重
                    単重(kg):str         部品１個あたりの重量(kg)
                    合計重量(kg):str     部品の合計重量(kg)
                    単価:str             部品の単価（不明のときは空欄）空欄は０円ではない
                    価格:str             部品の価格（不明のときは空欄）空欄は０円ではない
                    注記:str             部品の注記（ない場合は"")
        エラーの場合は、理由をstrで返します。
    """
    if not run_id:
        return f"run_idを指定してください。"
    if not name:
        return f"nameを指定してください。"
    if name[-4:].lower() != ".csv":
        return f"{name}はcsvファイルにしてください"
    if "/" in name or "\\" in name:
        return f"{name}に/または\\が含まれています。nameはファイル名だけにしてください。"    
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    csv_path = project_dir[0] / "out"/ name
    if csv_path.name != name:
        return f"{name}が不正なpathになっています。"
    if not csv_path.exists():
        return f"{csv_path}にファイルがありません。"
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames
    return {
        "header": header,
        "rows":rows
    }

@mcp.tool()
def extract_page(run_id:str, page: int) ->dict | str:
    """図面の中で、寸法に悩んだ際、実際の図面の座標から判断するために使います。
    run_idの図面の指定pageに含まれる文字、線を座標付き数字で出力します。
    Args:
        run_id: str projectのrun_id
        page: int 読み込みたいpage
    Returns:
            dict:
                "words":list[文字,左上のx, 左上のy, 右下のx, 右下のy],
                "lines":list[始点のx, 始点のy, 終点のx, 終点のy],
                "curves":int  curvesの個数,
                "curve_boxes":list[width, height,左上のx, 左上のy]  曲線のまとまりを囲む四角の幅と高さと左上のx,y。円なら幅＝直径
            座標の単位はpt(1/72インチ)。紙の上の位置で実際のmmではない。
            view_pdf_page の画像と同じ向き。
    """
    run_id_path = list(RUNS_DIR.glob(f"*_{run_id}"))
    if len(run_id_path) == 0:
        return f"{run_id}を含むプロジェクトがありません。run_idを確認してください。"
    pdf = list(run_id_path[0].glob("input/*.pdf"))
    if not pdf:
        return f"{run_id_path[0]}/inputに、pdfが見つかりません。図面を確認してください。"
    with pymupdf.open(pdf[0]) as doc:
        if not 1 <= page <= doc.page_count:
            return f"pageは1-{doc.page_count}で指定してください。"
        p = doc[page -1]
        m = p.rotation_matrix # view_pdf_page の画像と同じ向きにする
        words = []
        lines = []
        curve_boxes = []
        curves = 0
        for w in p.get_text("words"):
            r = pymupdf.Rect(w[:4]) * m
            words.append([
                w[4],            # 文字
                round(r.x0, 1),  # 左上x
                round(r.y0, 1),  # 左上y 
                round(r.x1, 1),  # 右下x
                round(r.y1, 1),  # 右下y
                ])
        for d in p.get_drawings():
            has_curve = False
            for item in d["items"]:
                if item[0] == "l":      # lineの場合
                    a = item[1] * m
                    b = item[2] * m
                    lines.append([
                        round(a.x, 1),  # 始点のx
                        round(a.y, 1),  # 始点のy
                        round(b.x, 1),  # 終点のx
                        round(b.y, 1)   # 終点のy
                    ])
                else:
                    curves += 1         # 曲線の個数
                    has_curve = True
            if has_curve:
                r = d["rect"] * m
                curve_boxes.append([
                    round(r.width,1), 
                    round(r.height, 1),
                    round(r.x0,1),
                    round(r.y0,1)
                ])

    return {"words":words,
            "lines":lines,
            "curves":curves,
            "curve_boxes":curve_boxes,
            "unit":"pt"}


@mcp.tool()
def inspect_fcstd(fcstd_path: str, timeout: int = 60) -> str:
    """FreeCADのモデル(.FCStd)を開き、オブジェクトの数、位置、名前、サイズ(mm)を返す。
    fcstd_pathはWSLのパス（例：/mnt/c/Users/...）。ファイルは読むだけで変更しない。"""
    fcstd = Path(fcstd_path)
    if not fcstd.exists():
        return f"ファイルが見つかりません：{fcstd}"
    if fcstd.suffix != ".FCStd":
        return f".FCStdファイルを指定してください：{fcstd.name}"
    if not 5 <= timeout <= 300:
        return f"timeoutは5〜300秒で指定してください（今は{timeout}秒）。"

    # ① スクリプトのパスをWindows形式に変換
    script_win = subprocess.run(
        ["wslpath", "-w", str(INSPECT_SCRIPT)], capture_output=True, text=True
    ).stdout.strip()
    if not script_win:
        return f"スクリプトのパスをWindows形式に変換できませんでした：{INSPECT_SCRIPT}"
    # ② 開くファイルのパスは環境変数で渡す。WSLENVの「/p」でWindows形式に自動変換される
    env = {**os.environ, "FCSTD_PATH": str(fcstd), "WSLENV": "FCSTD_PATH/p"}

    # ③ FreeCADを起動して、終わるのを待つ（timeout秒で諦める）
    try:
        proc = subprocess.run(
            [str(FREECADCMD), script_win], env=env, capture_output=True, text=True, timeout=timeout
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
def create_run(pdf_path:str) -> dict | str:
    """
    プロジェクトを開始する最初に使います。図面のpdfのpathを受け取り、
    - run_id（このプロジェクトのid）を作成。
    - RUNS_DIRにプロジェクト専用のフォルダを作成して、図面pdfを保存する。
    図面のsha256とページ数を計算する。
    run_id,フォルダ,sha256,ページ数をdictで返す。
    """
    if pdf_path[-4:].lower() != ".pdf":
        return f"{pdf_path}はpdfファイルではありません。pdfファイルを指定してください。"
    pdf = Path(pdf_path)
    if not pdf.exists():
        return f"{pdf}は存在しません。正しいファイルを指定してください。"    
    run_id = datetime.now().strftime("%Y%m%d-%H%M-") + secrets.token_hex(2)[:3]
    folder_name = f"{RUNS_DIR}/{pdf.stem}_{run_id}"
    pdf_file_name = folder_name + f"/input/{pdf.name}"
    Path(folder_name+"/input").mkdir(parents=True)
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    shutil.copy2(pdf, Path(pdf_file_name))
    with pymupdf.open(pdf) as doc:
        if doc.page_count <= 0:
            return f"pdfのページ数が{doc.page_count}です。"
        pages = doc.page_count
    workflow_state_path = f"{folder_name}/workflow_state.json"
    with open(workflow_state_path,"w",encoding="utf-8") as f:
        f.write(json.dumps({"run_id":run_id,
         "drawing_id":pdf.stem,
         "stage":"INPUT_REVIEW",
         "substage":"③",
         "input_sha256":sha,
         "model_revision":None,
         "approval":None,
         "unresolved":[],
         "references_read":[],
         "next_action":"search_section_from_promptsに③を渡して③のやり方を確認する。"
         },ensure_ascii=False,indent=2))
    return {"run_id":run_id,"folder":folder_name,"sha256":sha,"pages":pages}

@mcp.tool()
def search_section_from_prompts(run_id:str, word:str) -> dict | str:
    """各工程を始める前に、chat_promptから指示を確認する必要があります。
    そのために、必要な作業、資料などに関するword("②"や"製作ルール"など) が
    chat_promptのheadingに記載されているか探すツールです。
    Args:
        run_id: str 対象とするrun_id
        word: str promptから抽出したいword
    Returns:
        dict:
            is_found: bool wordがheadingの中にあったかどうか。
            section: list(str) headingにwordが含まれていたsectionの全文のリスト
    もし、該当するheadingがなければ、すべてのheadingのリストとFalseを返します。
    """
    if not word:
        return "検索するための言葉を引数に入れてください。"
    prompt_path = Path(__file__).parent.parent /"refs/prompts/chat_prompt.md"
    with open(prompt_path, "r", encoding="utf-8") as f:
        prompt = f.read()
        prompt = "\n" + prompt
    sections = prompt.split("\n### ")[1:]
    headings = [section.splitlines()[0] for section in sections]
    is_found = False
    results = []
    heading_results = []
    for (section, heading) in zip(sections,headings):
        if word in heading:
            results.append(section)
            heading_results.append(heading)
            is_found = True
    if not is_found:
        return {"is_found":is_found,"headings":headings}
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした。:{state}"
    for heading_result in heading_results:
        if not heading_result in state["references_read"]:
            state["references_read"].append(heading_result)
            if heading_result.startswith(state["substage"]):
                state["next_action"]= NEXT_ACTION[state["substage"]]
    result = write_workflow_state(run_id, state)
    if isinstance(result, str):
        return "workflow_state.jsonを保存できませんでした。"
    return {"is_found":is_found,"sections":results}

@mcp.tool()
def add_question(run_id:str, question:str, decider:Literal["自社","客先","外注先"],parts:list[str]) -> dict | str:
    """作業中に疑問や確認したいことができたときに、未解決の課題として、
    workflow_state.jsonの"unresolved"に、記録しておくためのツール。
    Args: 
        run_id: str  対象となるプロジェクトのrun_id
        question: str                             作業中に発生した疑問
        decider:Literal["自社", "客先", "外注先"]  疑問を誰が判断するか
        parts:list[str]                           課題がどの部品に関することかをリストで知らせる。例（["P02"]、["全体"])。[]は断る。
    Returns:
        dict: 未解決の課題として記録した項目をdictで返す。
        エラーがある場合は、それが分かるstrを返す。
    """
    if not run_id:
        return "run_idを指定して下さい。"
    if not question.strip():
        return "questionを入力してください。"
    project_path = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_path:
        return f"{run_id}に合致するプロジェクトがありません。"
    parts_path = project_path[0] / "analysis/parts.json"
    if not parts:
        return "partsを指定してください。"
    if parts_path.exists():
        with open(parts_path, "r", encoding="utf-8") as f:
                parts_json = json.load(f) 
        parts_json_names = []
        for part in parts_json:
            parts_json_names.append(part["部品番号"])
        for part in parts:
            if part == "全部" or part == "全体":
                continue
            elif not part in parts_json_names:
                return f"{part}が{parts_json_names}にはありません。"
        is_parts_json = True
    else:
        is_parts_json = False
    
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした。:{state}"
    current_len = len(state["unresolved"])
    new_id = f"Q{current_len + 1:02d}"
    new_item = {"id":new_id,"text":question, "decider":decider,"parts":parts, "is_parts_json":is_parts_json,"status":"open"}   
    state["unresolved"].append(new_item)
    result = write_workflow_state(run_id, state)
    if isinstance(result, str):
        return "workflow_state.jsonを保存できませんでした。"
    return new_item

@mcp.tool()
def submit_table(
    run_id:str, kind:Literal["dimensions", "views", "parts","features"], rows:list[dict[str, str]]
    ) ->dict | str:
    """
    寸法、ビュー対応、部品について、発見した時に記録する関数です。
    Args:
        run_id:str  プロジェクトのrun_id
        kind: Literal["dimensions", "views", "parts", "features"] (寸法対応表・ビュー対応表・部品対応表・加工部位対応表）
        rows: list[dict[str,str]]  各表をdictのlistとして保持している。各表に含まれる項目は以下の通り。
            REQUIRED_COLUMNS = {
                "dimensions": {"部品", "特徴", "ビュー", "共通軸", "寸法の種類", "原図値", "溶接前採用値", "出典"},
                "views": {"ビュー", "視線方向", "共通軸", "対応する特徴"},
                "parts": {"部品番号", "輪郭", "数量", "材質", "板厚または断面", "配置", "接合先", "購入素材形状"},
                "features":{"部位ID","部品","種別","ビュー","位置","採用値","状態","x_min","x_max","y_min","y_max"}
            }
            featuresの種別:Literal["H","M","J","B","G"]のいずれか
            featuresの位置:x_max,x_min,y_max,y_minの4つの値（四角）で位置を決める。入力は文字、関数内で変換して出力はfloat。
            （例:斜めの辺（x_max=50,x_min=10,y_max=138,y_min=118） 
                 穴の場合(（x_max=50,x_min=50,y_max=138,y_min=138）最大=最小にして中心の座標を表現する。
            featuresの状態:Literal["確定","仮採用","保留"]のいずれか
            座標系について、部品ごとの DXF の座標（mm）、左下が原点、x が横、y が縦とします。
    Returns:
        dict[path:str, rows:int] 保存先と行数の dictをかえす
        もし、途中でエラーがあったらstrで問題点を返す
    """
    REQUIRED_COLUMNS = {
        "dimensions": {"部品", "特徴", "ビュー", "共通軸", "寸法の種類", "原図値", "溶接前採用値", "出典"},
        "views": {"ビュー", "視線方向", "共通軸", "対応する特徴"},
        "parts": {"部品番号", "輪郭", "数量", "材質", "板厚または断面", "配置", "接合先", "購入素材形状"},
        "features":{"部位ID","部品","種別","ビュー","位置","採用値","状態","x_min","x_max","y_min","y_max"}
    }
    if not run_id:
        return "run_idを指定してください"
    if not rows:
        return "rowsに何も入っていません"
    ## 列を調べる
    for i, row in enumerate(rows, start=1):
        missing = REQUIRED_COLUMNS[kind] - row.keys()
        if missing:
            return f"{i}行目に足りない列:{'、'.join(sorted(missing))}"
    if kind == "features":
        for i, row in enumerate(rows, start=1):
            try:
                row["x_min"] = float(row["x_min"])
            except Exception as e:
                return f"{i}行目のx_minをfloatにできませんでした。:{e}"
            try:
                row["x_max"] = float(row["x_max"])
            except Exception as e:
                return f"{i}行目のx_maxをfloatにできませんでした。:{e}"
            try:
                row["y_min"] = float(row["y_min"])            
            except Exception as e:
                return f"{i}行目のy_minをfloatにできませんでした。:{e}"
            try:
                row["y_max"] = float(row["y_max"]) 
            except Exception as e:
                return f"{i}行目のy_maxをfloatにできませんでした。:{e}"
            if row["x_min"] > row["x_max"]:
                return f"{i}行目のx_min:{row["x_min"]}がx_max:{row["x_max"]}より大きい。"
            if row["y_min"] > row["y_max"]:
                return f"{i}行目のy_min:{row["y_min"]}がy_max:{row["y_max"]}より大きい。"   
    ## フォルダを作る
    project_paths = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_paths:
            return f"{run_id}を含むプロジェクトがありません。"
    project_path = project_paths[0]
    analysis_path = Path(f"{project_path}/analysis")
    analysis_path.mkdir(exist_ok=True)

    ## jsonを記録する
    file_path = Path(f"{project_path}/analysis/{kind}.json")
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    ## workflow_state.jsonを更新する
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした。:{state}"
    remaining = [k for k in ["dimensions", "views", "parts", "features"] 
    if not Path(f"{project_path}/analysis/{k}.json").exists()]
    if len(remaining)== 0:
        state["next_action"] = "4表の作成終了"
    else:
        state["next_action"] = f"残りの表（{'、'.join(remaining)}）を submit_table で保存する。"
    result = write_workflow_state(run_id, state)
    if isinstance(result, str):
        return f"workflow_state.jsonを保存することができませんでした。:{result}"
    return {"analysis_path":file_path,"row_counts":len(rows)}

@mcp.tool()
def record_answer(run_id:str, question_id:str, answer:str, user_quote:str) -> dict[str,str] | str:
    """
    workflow_state.jsonにたまった質問に対して、人間が答えた結果を記録するツール。
    Args:
        run_id: str  プロジェクトのrun_id
        question_id: str  workflow_state.jsonの"unresolved"に入っているquestionのid 例：Q01など
        answer:str  会話の中で決まった質問にたいする答え(例：「立板の幅は220」など)
        user_quote: str ユーザーが言った言葉そのまま。
    Returns:
        dict:
            question_id: str  解決したquestionのid
            answer:str  会話の中で決まった答え
    """
    if not question_id:
        return "question_idを指定してください"
    if not answer.strip():
        return "answerを入力してください"
    if not user_quote.strip():
        return "user_quoteを入力してください"
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことできませんできた:{state}"
    for question in state["unresolved"]:
        if question["id"] == question_id:
            if question["status"] == "answered":
                return f"{run_id}の{question["id"]}は回答済みです。"
            question["answer"] = answer
            question["user_quote"] = user_quote
            question["status"] = "answered"
            result = write_workflow_state(run_id, state)
            if isinstance(result, str):
                return f"{run_id}のworkflow_state.jsonを保存できませんできた:{result}"
            return {"question_id":question_id, "answer":question["answer"]}
            
    return f"{question_id}がworkflos_state.jsonの'unresolved'のなかにありません。"

@mcp.tool()
def advance(run_id: str) -> dict | str:
    """現在のsubstageを進めたいときに、進めてよいか確認するために使うツール
    workflow_state.jsonを確認して、進めてよいかの条件を確認して、問題なければ進めます。
    Args:
        run_id :str  どのプロジェクトに関することが指定する。
    Returns:
        dict:
            missing: str  まだ足りていないことをstrで返します。
            next_action:str  次のアクションをstrで返します。
        もし、エラーがあったら、エラー内容をstrで返します。
    """
    missing = []
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした。:{state}"
    if not state["substage"].strip():
        return "workflow_state.jsonにsubstageがありません。"
    read = any(ref.startswith(state["substage"]) for ref in state["references_read"])
    if not read:
        missing.append(f"search_section_from_promptsを使って{state['substage']}に関連する情報をprompt.mdから読み取る")
    if state["substage"] == "③":
        project_path = list(RUNS_DIR.glob(f"*_{run_id}"))
        if not project_path:
            return f"{run_id}に合致するプロジェクトがありません。"
        for analysis in ["dimensions", "views", "parts","features"]:
            file_path = Path(f"{project_path[0]}/analysis/{analysis}.json")
            if not file_path.exists():
                missing.append(f"{analysis}を作成する。")
    else:
        missing.append(NEXT_ACTION[state["substage"]])
    if not missing:
        state["substage"] = NEXT_SUBSTAGE[state["substage"]] 
        state["next_action"]= NEXT_ACTION[state["substage"]]
        result = write_workflow_state(run_id, state)
        if isinstance(result, str):
            return f"{state['substage']}が終了しましたが、workflow_state.jsonに保存できませんでした:{result}"
        return {"missing":"なし", "next_action":state["next_action"]}
    else:
        next_action = f"次の{len(missing)}点を済ませてから、advanceを呼ぶ:" + " / ".join(missing)
        return {"missing":missing, "next_action":next_action}

   
@mcp.tool()
def write_case_script(run_id:str, name:str, code:str) -> dict | str :
    """FreeCADやezdxfを使って、pythonで作業を行う前に、保存するためのツール。
    保存後、FreeCAD用コードはrun_freecad、ezdxf用のコードはrun_pythonで実行する。
    Args:
        run_id: str  プロジェクトのrun_id
        name: str  作成したプログラムの名前
        code: str  作成したプログラムのコード
    Returns:
        dict:
            path: str  保存先のpath
            hash: コードの先頭8文字のsha256
        エラーの場合は理由の文章を返す    
    """
    if not run_id:
        return "run_idを入力してください。"
    if not name.strip():
        return "nameを入力してください。"
    if not code.strip():
        return "codeを入力してください。"
    if not name.endswith(".py"):
        return "pythonでcodeを作成してください。"
    if len(name) <= 3:
        return "名前が短すぎます。人間にも分かりやすい名前を付けてください。"
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    script_dir = project_dir[0] / "scripts"
    path = script_dir / f"{name}"
    if "/" in name or "\\" in name:
        return f"{name}に/または\\が含まれています。nameはファイル名だけにしてください。"
    if path.name != name:
        return f"{name}はファイル名だけにしてください。"
    if path.exists():
        return f"{path}がすでにあります。{name}を変更してください。"
    script_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()[:8]
    script_dir.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    return {"path":str(path), "hash":script_hash}

@mcp.tool()
def run_freecad(run_id:str, name:str) -> dict | str:
    """
    FreeCADで、scripts/nameとして保存したpythonプログラムを実行するときに使うツール。
    プログラムは「write_case_script」で保存してから使う。結果はprintで出すと読めます。
    日本語path対応のため、freecad_runner.pyを通じてプログラムを実行する。
    Args:
        run_id: str  プロジェクトのrun_id
        name: str  実行するコードの名前
    Returns:
        dict:
            name :str  プログラムの名前
            script_hash: str  codeのsha256の最初の８文字
            ok: bool  プログラムを実行できたかどうか。
            output: str  プログラムを実行したときの出力
            error: str  errorが出たときだけ出力されます。エラーの内容です。
            on: freecad  freecadを使った結果であることがわかるように明記(not ezdxf)
        エラーが出たときは、理由をstrで戻す。
    """
    if not run_id.strip():
        return "run_idを指定してください。"
    if not name.strip():
        return "実行するプログラムのnameを指定してください。"
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした:{state}"
    if "/" in name or "\\" in name:
        return f"{name}に/または\\が含まれています。nameはファイル名だけにしてください。"
    script_path = project_dir[0]/f"scripts/{name}"
    if script_path.name != name:
            return f"{name}はファイル名だけにしてください。"
    if not script_path.exists():
        return f"{script_path}にfileがありません。{name}を確認してください。"
    env = {**os.environ, "SCRIPT_PATH": str(script_path), "WSLENV": "SCRIPT_PATH/p"}
    runner_path = Path(__file__).parent / "freecad_runner.py"
    if not runner_path.exists():
        return f"{runner_path}にfreecad_runnerがありません。"
    timeout = 60
    runner_path_win = subprocess.run(
            ["wslpath", "-w", str(runner_path)], capture_output=True, text=True
    ).stdout.strip()
    try:
        proc = subprocess.run(
            [str(FREECADCMD), runner_path_win],
            env=env,
            cwd=project_dir[0],
            capture_output=True,
            text=True,
            timeout=timeout, 
            encoding="cp932", 
            errors="replace"
        )
    except subprocess.TimeoutExpired:
        return f"{timeout}秒 内でプログラムが完了しませんでした。"
    
    script_hash = hashlib.sha256(script_path.read_bytes()).hexdigest()[:8]
    if not "RESULT " in proc.stdout:
        return "freecad_runnerが正しく処理できませんでした。"
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            r = json.loads(line[len("RESULT "):])
            if r["ok"] == True:
                ok = True
                response =  {"name":name,
                        "script_hash":script_hash,
                        "ok":ok,
                        "output":proc.stdout.strip()[-500:],
                        "on":"freecad" 
                        }
            else:
                ok = False
                response = {"name":name,
                        "script_hash":script_hash,
                        "ok": ok,
                        "output":proc.stderr.strip()[-500:],
                        "error":r["error"],
                        "on":"freecad"
                        }
    state["script_runs"] = state.get("script_runs", [])
    state["script_runs"].append(response)
    result = write_workflow_state(run_id, state)
    if isinstance(result, str):
        return f"workflow_state.jsonに保存できませんでした。:{result}"
    return response 

@mcp.tool()
def run_python(run_id:str, name:str) -> dict | str:
    """
    ezdxfを使ったpythonプログラムを実行するときに使うツール。codeは各プロジェクトの/scriptsから動かします。
    プログラムはWSL側のpythonで動かします。FreeCADは使うことができません。
    Args:
        run_id: str  プロジェクトのrun_id
        name: str  実行するコードの名前
    Returns:
        dict:
            name :str  プログラムの名前
            script_hash: str  codeのsha256の最初の８文字
            ok: bool  プログラムを実行できたかどうか。
            output: str  プログラムを実行したときの出力
            error: str  errorが出たときだけ出力されます。エラーの内容です。
            on: "ezdxf"  ezdxfを使った結果であることがわかるように明記(not freecad)
        エラーが出たときは、理由をstrで戻す。
    """
    if not run_id.strip():
        return "run_idを指定してください。"
    if not name.strip():
        return "実行するプログラムのnameを指定してください。"
    project_dir = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_dir:
        return f"{run_id}に合致するプロジェクトがありません。"
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした:{state}"
    if "/" in name or "\\" in name:
        return f"{name}に/または\\が含まれています。nameはファイル名だけにしてください。"
    script_path = project_dir[0]/f"scripts/{name}"
    if script_path.name != name:
            return f"{name}はファイル名だけにしてください。"
    if not script_path.exists():
        return f"{script_path}にfileがありません。{name}を確認してください。"
    timeout = 60
    try:
        proc = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=project_dir[0],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=timeout, 
            encoding="utf-8", 
            errors="replace"
        )
    except subprocess.TimeoutExpired:
        return f"{timeout}秒 内でプログラムが完了しませんでした。"
    
    script_hash = hashlib.sha256(script_path.read_bytes()).hexdigest()[:8]
    if proc.returncode != 0:
        ok = False
        response = {"name":name,
                    "script_hash":script_hash,
                    "ok": ok,
                    "output":proc.stdout.strip()[-500:],
                    "error":proc.stderr.strip()[-500:],
                    "on":"ezdxf"
                }
    else:
        ok = True
        response =  {"name":name,
                    "script_hash":script_hash,
                    "ok":ok,
                    "output":proc.stdout.strip()[-500:],
                    "on":"ezdxf"
                    }
               
    state["script_runs"] = state.get("script_runs", [])
    state["script_runs"].append(response)
    result = write_workflow_state(run_id, state)
    if isinstance(result, str):
        return f"workflow_state.jsonに保存できませんでした。:{result}"
    return response 

@mcp.tool()
def place_part(run_id:str, part_id:str, dxf_name:str, x:float, y:float, rotation:Literal[0, 90, 180, 270], basis:str) -> dict | str:
    """
    部品図を下図に作成するときに、置き方を記録するためのツール。
    置くときは、原点を中心に反時計回りに回して（rotation）から、(x,y)動かす
    Args:
        run_id:    プロジェクトのrun_id
        part_id:   部品のID
        dxf_name:  置く部品図のdxfの名前。
        x:         部品図の原点を置く下図の位置（ｘ方向　単位mm）
        y:         部品図の原点を置く下図の位置（ｙ方向　単位mm）
        rotation:  部品を反時計回りに回す角度（単位：°）
        basis:     配置する根拠
    Returns:
        dict:
            part_id:   置いた部品のID
            dxf_name:  置いた部品図のdxfの名前。
            x:         部品図の原点を置いた下図の位置（ｘ方向　単位mm）
            y:         部品図の原点を置いた下図の位置（ｙ方向　単位mm）
            rotation:  部品を反時計回りに回した角度（単位：°）
            basis:     配置した根拠
        エラーの場合は理由をstrで戻す。
    """
    if not run_id:
        return "run_idを指定してください。"    
    if not re.fullmatch(r"\d{8}-\d{4}-[0-9a-z]+", run_id):
        return f"run_idの形が正しくありません(例:20261213-2004-43f)。現在の形:{run_id}"
    project_paths = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_paths:
        return f"{run_id}が含まれるプロジェクトがありません。"
    analysis_paths = project_paths[0] / "analysis"
    if not analysis_paths.exists():
        return f"{analysis_paths}がありません。"
    parts_path = analysis_paths / "parts.json"
    if not parts_path.exists():
        return f"{parts_path}にparts.jsonがありません。"
    with open(parts_path, "r", encoding="utf-8") as f:
        parts = json.load(f)
    parts_ids = [part["部品番号"] for part in parts]    
    if not part_id:
        return f"part_idを指定してください。"
    if not part_id in parts_ids:
        return f"{part_id}に合致する部品がありません。存在している部品:{parts_ids}"
    if not dxf_name:
        return f"dxf_fileを指定してください。"
    if not dxf_name.endswith(".dxf"):
        return f"{dxf_name}がdxfファイルではありません。"
    if not dxf_name.startswith(f"{part_id}_"):
        return f"dxfファイルの名前:{dxf_name}と、部品ID:{part_id}が適合しません。"
    out_path = project_paths[0] / "out"
    if not out_path.exists():
        return f"{out_path}がありません。"
    dxf_path = out_path / dxf_name
    if dxf_path.name != dxf_name:
        return f"{dxf_name}が不正です。"
    if not dxf_path.exists():
        return f"{dxf_path}にファイルがありません。"
    if not basis.strip():
        return "basisを指定してください。"
    state = open_workflow_state(run_id)
    if isinstance(state, str):
        return f"{run_id}のworkflow_state.jsonを開くことができませんでした。エラー:{state}"
    state_placements = state.get("placements",[])
    new_placements = []
    for placement in state_placements:
        if placement["part_id"] != part_id:
            new_placements.append(placement)
    new_placement = {"part_id":part_id, "dxf_name":dxf_path.name, "x":x, "y":y, "rotation": rotation, "basis":basis}
    new_placements.append(new_placement)
    state["placements"] = new_placements
    output = write_workflow_state(run_id, state)
    if isinstance(output, str):
        return f"{run_id}のworkflow_state.jsonを保存することができませんでした。エラー:{output}"
    return new_placement

@mcp.tool()
def find_underlay_lines(run_id: str, dxf_name:str, length: float, tolerance: float = 0.5) -> dict | str:
    """
    place_partツールの、ｘ、ｙを決めるときに使います。下図の中から、ほしい線の長さと許容範囲をもとに、候補の線の始点と終点の座標と線の長さなどを返します。
    座標の単位：mm　下図の左下が原点。yは上向き。
    図面の1本の辺が、中心線などで途中から2本以上の線に分かれていることがある。0件のときは、短い長さ（半分など）でも探す。
        Args:
        run_id:    プロジェクトのrun_id
        dxf_name:  下図のdxfファイルの名前。
        length:    探したい線の長さ（mm）。
        tolerance: 長さについて許容する誤差（mm）。
    Returns:
        length:    探したい線の長さ
        tolerance: 長さの許容誤差
        count:     候補の線の数
        lines:list[dict]
            start:     候補の線の始点の座標
            end:       候補の線の終点の座標
            length:    候補の線の長さ
    """
    if not run_id:
        return "run_idを指定してください。"    
    if not re.fullmatch(r"\d{8}-\d{4}-[0-9a-z]+", run_id):
        return f"run_idの形が正しくありません(例:20261213-2004-43f)。現在の形:{run_id}"
    if length < tolerance:
        return f"length:{length}は、tolerance:{tolerance}より大きくないといけません。"
    if tolerance < 0 or tolerance >= 5:
        return f"tolerance:{tolerance}は0~5までの数字でないといけません。"
    project_paths = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_paths:
        return f"{run_id}が含まれるプロジェクトがありません。"
    work_path = project_paths[0] / "work"
    if not work_path.exists():
        return f"{run_id}のプロジェクトにworkフォルダがありません。"
    dxf_path = work_path / dxf_name
    if not dxf_path.name == dxf_name:
        return f"dxf_name:{dxf_name}が不正です。"
    if not dxf_name.endswith(".dxf"):
        return f"dxf_name:{dxf_name}がdxfファイルではありません。"
    if not dxf_path.exists():
        return f"workフォルダに、{dxf_name}ファイルがありません。"
    expected = []
    line_count = 0
    try:
        doc = ezdxf.readfile(dxf_path)
        msp = doc.modelspace()
        for line in msp.query("LINE"):
            start = (round(line.dxf.start.x, 1), round(line.dxf.start.y, 1))
            end = (round(line.dxf.end.x, 1), round(line.dxf.end.y, 1))
            line_length = round(line.dxf.start.distance(line.dxf.end),1)
            if length - tolerance <= line_length and line_length <= length + tolerance:
                expected.append({"start":start, "end":end, "length":line_length})
                line_count += 1
    except Exception as e:
        return f"{dxf_name}からLINEの抽出に失敗しました。エラー：{e}"
    if line_count > 30:
        return f"候補の線が、{line_count}本になりました。{tolerance}を小さくしてください。"
    return {"length":length, "tolerance":tolerance, "count":line_count, "lines":expected}


def open_workflow_state(run_id: str) ->dict | str :
    """
    タスクの状態を確認するときやタスクの状況を更新するとき、
    プロジェクトの状況を記録しているworkflow_state.jsonを開く必要がある。
    その際に使うツール。
    Args:
        run_id:str  プロジェクトのrun_id
    Returns:
        dict[str,str]  workflow_state.jsonの中身をdictで返す
        エラーがあった場合は、strで内容を戻す。
    """
    if not run_id:
        return "run_idを指定してください。"    
    project_paths = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_paths:
        return f"{run_id}が含まれるプロジェクトがありません。"
    workflow_state_path = Path(f"{project_paths[0]}/workflow_state.json")
    if not workflow_state_path.exists():
        return f"{project_paths[0]}にworkflow_state.jsonがありません。"
    with open(workflow_state_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    return state

def write_workflow_state(run_id:str, state: dict) -> None | str:
    """
    タスクが進んだとき、workflow_state.jsonに状況を保存する。
    その際に使うツール。
    Args:
        run_id:str  プロジェクトのrun_id
        state: dict[str, str]  プロジェクトの状況を更新したdict
    Returns:
        成功したらなにも返さないが、エラーがあった場合は、strで内容を戻す。
    """
    if not run_id:
        return "run_idを指定してください。"    
    project_paths = list(RUNS_DIR.glob(f"*_{run_id}"))
    if not project_paths:
        return f"{run_id}が含まれるプロジェクトがありません。"
    workflow_state_path = Path(f"{project_paths[0]}/workflow_state.json")
    if not workflow_state_path.exists():
        return f"{project_paths[0]}にworkflow_state.jsonがありません。"
    text = json.dumps(state,ensure_ascii=False, indent=2)
    workflow_state_path.write_text(text, encoding="utf-8")
    return None

if __name__=="__main__":
    mcp.run(transport="stdio")
