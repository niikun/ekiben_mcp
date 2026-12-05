from pathlib import Path
import pymupdf
from mcp.server.mcpserver import MCPServer, Image

OUT_DIR = Path(__file__).parent / "out"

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

if __name__ == "__main__":
    mcp.run(transport="stdio")
