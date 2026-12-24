"""原図PDFの1ページを、灰色の下図DXF（単位mm、実物の大きさ）に写す。

MCPの道具ではなく、道具から呼ばれる描画の部分。
道具側（ekiben_server.py）が、実行フォルダ・ページ・尺度の確認、記録、エラー文を受け持つ。
ここは「PDFのパス・ページ・尺度・保存先」を受け取ってDXFにするだけ。

座標の決まり：
- PDFの座標は pt（1/72インチ）、左上が原点、yは下向き。view_pdf_page・extract_page と同じ向き（ページの回転を反映）。
- DXFの座標は mm、ページの左下が原点(0,0)、yは上向き。
- 換算は「mm = pt / pt_per_mm」。pt_per_mm は「実物1mmが紙の上で何ptか」（道具の引数）。
"""
from pathlib import Path
import math
import ezdxf
import pymupdf

LAYER = "UNDERLAY"          # 下図はすべてこのレイヤー
GRAY = 0x808080             # RGB(128,128,128)。手順書の指定
STYLE = "UNDERLAY_JP"       # 日本語も表示できる文字スタイル
FONT = "msgothic.ttc"
BEZIER_STEPS = 16           # 曲線（ベジェ）を何本の短い線に分けるか
TEXT_RATIO = 0.75           # PDFの文字サイズ（全角の高さ）→ DXFの文字高さの割合


def _bezier(p0, p1, p2, p3, n=BEZIER_STEPS):
    """3次ベジェ曲線を n 本の線に分けた点のリスト。"""
    pts = []
    for i in range(n + 1):
        t = i / n
        a = (1 - t) ** 3
        b = 3 * (1 - t) ** 2 * t
        c = 3 * (1 - t) * t ** 2
        d = t ** 3
        pts.append(pymupdf.Point(a * p0.x + b * p1.x + c * p2.x + d * p3.x,
                                 a * p0.y + b * p1.y + c * p2.y + d * p3.y))
    return pts


def pdf_page_to_dxf(pdf_path, page, pt_per_mm, dst):
    """PDFの page ページ目（1始まり）を dst に下図DXFとして保存し、描いた数などの事実を返す。

    dst がすでにあれば FileExistsError（上書きしない）。
    """
    dst = Path(dst)
    if dst.exists():
        raise FileExistsError(f"{dst.name} はすでにあります")

    doc = ezdxf.new("R2010", setup=True)        # R2004以降（True Color を保存できる版）
    doc.units = ezdxf.units.MM
    layer = doc.layers.add(LAYER)
    layer.rgb = (128, 128, 128)                 # 図形は BYLAYER で、この色を受け継ぐ
    doc.styles.add(STYLE, font=FONT)
    msp = doc.modelspace()
    attribs = {"layer": LAYER}

    with pymupdf.open(pdf_path) as pdf:
        p = pdf[page - 1]
        m = p.rotation_matrix                   # extract_page と同じ向きにする
        page_h = p.rect.height                  # 回転後のページの高さ（pt）

        def mm(point):
            """PDFの点（pt、回転前）→ DXFの点（mm、左下原点、y上向き）。"""
            q = point * m
            return (q.x / pt_per_mm, (page_h - q.y) / pt_per_mm)

        n_lines = n_curves = n_rects = 0
        for d in p.get_drawings():
            for item in d["items"]:
                kind = item[0]
                if kind == "l":                 # 直線
                    msp.add_line(mm(item[1]), mm(item[2]), dxfattribs=attribs)
                    n_lines += 1
                elif kind == "c":               # 曲線 → 短い線の集まり
                    pts = [mm(q) for q in _bezier(*item[1:5])]
                    msp.add_lwpolyline(pts, dxfattribs=attribs)
                    n_curves += 1
                elif kind == "re":              # 四角
                    r = item[1]
                    pts = [mm(q) for q in (r.tl, r.tr, r.br, r.bl)]
                    msp.add_lwpolyline(pts, close=True, dxfattribs=attribs)
                    n_rects += 1
                elif kind == "qu":              # 四角形（回転しているもの）
                    qd = item[1]
                    pts = [mm(q) for q in (qd.ul, qd.ur, qd.lr, qd.ll)]
                    msp.add_lwpolyline(pts, close=True, dxfattribs=attribs)
                    n_rects += 1

        n_texts = 0
        for block in p.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                dx, dy = line["dir"]            # 文字の進む向き（回転前）
                v = pymupdf.Point(dx, dy) * m - pymupdf.Point(0, 0) * m
                angle = math.degrees(math.atan2(-v.y, v.x))   # yを上向きにしたので符号を反転
                for span in line["spans"]:
                    text = span["text"].strip()
                    if not text:
                        continue
                    msp.add_text(text, height=span["size"] * TEXT_RATIO / pt_per_mm,
                                 rotation=angle,
                                 dxfattribs={**attribs, "style": STYLE}
                                 ).set_placement(mm(pymupdf.Point(span["origin"])))
                    n_texts += 1

        size = [round(p.rect.width / pt_per_mm, 1), round(page_h / pt_per_mm, 1)]

    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(dst)
    return {"dxf": dst.name, "lines": n_lines, "curves": n_curves, "rects": n_rects,
            "texts": n_texts, "page_size_mm": size}
