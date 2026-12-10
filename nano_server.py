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


            
if __name__ == "__main__":
    mcp.run(transport="stdio")
