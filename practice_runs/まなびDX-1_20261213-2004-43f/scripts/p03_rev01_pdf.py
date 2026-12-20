from pathlib import Path
import ezdxf
import pymupdf
from ezdxf.addons.drawing import Frontend, RenderContext, layout
from ezdxf.addons.drawing import pymupdf as ezpdf
from ezdxf.addons.drawing.config import Configuration, BackgroundPolicy, ColorPolicy

SRC = Path("out/P03_溶接前_rev01.dxf")
DST = Path("out/P03_溶接前_rev01.pdf")
FONT = "/mnt/c/Windows/Fonts/msgothic.ttc"
if DST.exists():
    raise FileExistsError(f"{DST} already exists")
if not SRC.exists():
    raise FileNotFoundError(SRC)

# 1. DXF -> drawing PDF (1:1). The English memo block (NOTE, y < -50) is replaced by the Japanese title block.
doc = ezdxf.readfile(SRC)
msp = doc.modelspace()
for e in list(msp.query("TEXT")):
    if e.dxf.layer == "NOTE" and e.dxf.insert.y < -50:
        msp.delete_entity(e)
# print style (not geometry): outline thick, others thin. Move the M12/C20 labels off the outline.
for name, lw in [("OUTLINE", 50), ("CENTER", 18), ("DIM", 18), ("NOTE", 18)]:
    doc.layers.get(name).dxf.lineweight = lw
for e in msp.query("TEXT"):
    if e.dxf.text.startswith("M12"):
        e.set_placement((56, 11.5))
        msp.add_line((24.5, 14), (55, 14), dxfattribs={"layer": "NOTE"})
    elif e.dxf.text == "C20":
        e.set_placement((43, 131))
cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK)
ctx = RenderContext(doc)
backend = ezpdf.PyMuPdfBackend()
Frontend(ctx, backend, config=cfg).draw_layout(msp)
DW, DH = 190, 175  # drawing area (mm)
page = layout.Page(DW, DH, layout.Units.mm, margins=layout.Margins.all(0))
drawing_pdf = backend.get_pdf_bytes(page, settings=layout.Settings(scale=1, fit_page=False))
dp = pymupdf.open("pdf", drawing_pdf)

# 2. A4 landscape sheet
mm = 72 / 25.4
out = pymupdf.open()
sheet = out.new_page(width=297 * mm, height=210 * mm)
sheet.draw_rect(pymupdf.Rect(8 * mm, 8 * mm, 289 * mm, 202 * mm), width=0.8)
sheet.show_pdf_page(pymupdf.Rect(10 * mm, 24 * mm, (10 + DW) * mm, (24 + DH) * mm), dp, 0)

def text(rect, s, size):
    r = sheet.insert_textbox(pymupdf.Rect(*[v * mm for v in rect]), s, fontsize=size, fontname="jp", fontfile=FONT)
    if r < 0:
        raise RuntimeError(f"text overflow: {s[:20]} ({r})")

text((10, 10, 287, 22), "確認用（未承認・加工／発注不可）  DRAFT - REVIEW ONLY", 14)
sheet.draw_rect(pymupdf.Rect(206 * mm, 24 * mm, 287 * mm, 200 * mm), width=0.5)
rows = [
    ("図名", "部品図（溶接前の単品形状）"),
    ("図番／版", "まなびDX-1 ／ rev01"),
    ("部品番号", "P03 側板（名称は仮）"),
    ("数量", "2個（P03-1、P03-2）"),
    ("材質", "SS400（仮採用・Q03）"),
    ("板厚", "12 mm"),
    ("工程", "溶接前（機械加工前の購入素材 138×50×12、材料表rev03 No.15、材料差異なし）"),
    ("単位", "mm"),
    ("尺度", "1:1"),
    ("投影法", "第三角法（仮・原図に記載なし、Q16）"),
    ("断面", "なし（開先・穴の輪郭の指定がないため）"),
]
y = 26
for k, v in rows:
    n = 1 + len(v) // 16
    h = 4.5 * n + 2
    sheet.draw_rect(pymupdf.Rect(206 * mm, y * mm, 222 * mm, (y + h) * mm), width=0.3)
    sheet.draw_rect(pymupdf.Rect(222 * mm, y * mm, 287 * mm, (y + h) * mm), width=0.3)
    text((207, y + 1, 222, y + h), k, 8)
    text((223, y + 1, 287, y + h), v, 8)
    y += h
text((207, y + 3, 286, 199),
     "【保留・未確定】\n"
     "・M12ねじ穴：位置のみ（P02の面から16.5、下端から14）。貫通／止まり・径はQ07、2個の向きはQ08、加工時期はQ09。穴の輪郭は描いていない。\n"
     "・上端C20：自由側（P02の面が左）。P03-1とP03-2が同じ向きか鏡像かはQ08。\n"
     "・開先：原図に指示なし。推定の開先は加えていない（Q13）。\n"
     "・図枠・用紙・表題欄の様式は仮（Q17）。\n"
     "・寸法はmm。この図から尺度で測らず、図中の寸法値を使う。", 7.5)
out.save(DST)

# 3. read back
chk = pymupdf.open(DST)
p = chk[0]
print("pages", len(chk), "size_mm", round(p.rect.width / mm, 1), round(p.rect.height / mm, 1))
print("jp text sample:", [w for w in p.get_text().split("\n") if "側板" in w][:2])
print("fonts:", [f[3] for f in p.get_fonts()])
