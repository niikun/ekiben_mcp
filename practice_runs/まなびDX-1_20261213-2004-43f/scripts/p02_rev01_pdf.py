from pathlib import Path
import ezdxf
import pymupdf
from ezdxf.addons.drawing import Frontend, RenderContext, layout
from ezdxf.addons.drawing import pymupdf as ezpdf
from ezdxf.addons.drawing.config import Configuration, BackgroundPolicy, ColorPolicy

SRC = Path("out/P02_溶接前_rev01_v2.dxf")
DST = Path("out/P02_溶接前_rev01.pdf")
FONT = "/mnt/c/Windows/Fonts/msgothic.ttc"
SCALE = 0.5  # 1:2 (drawing extents 351 x 294 mm do not fit the 190 x 175 mm area at 1:1)
if DST.exists():
    raise FileExistsError(f"{DST} already exists")
if not SRC.exists():
    raise FileNotFoundError(SRC)

# 1. DXF -> drawing PDF. The English memo block (NOTE, y < -50) is replaced by the Japanese title block.
doc = ezdxf.readfile(SRC)
msp = doc.modelspace()
for e in list(msp.query("TEXT")):
    if e.dxf.layer == "NOTE" and e.dxf.insert.y < -50:
        msp.delete_entity(e)
# print style (not geometry): outline thick, others thin
for name, lw in [("OUTLINE", 50), ("RECESS", 35), ("REF", 18), ("CENTER", 18), ("DIM", 18), ("NOTE", 18)]:
    doc.layers.get(name).dxf.lineweight = lw
cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK)
ctx = RenderContext(doc)
backend = ezpdf.PyMuPdfBackend()
Frontend(ctx, backend, config=cfg).draw_layout(msp)
DW, DH = 190, 175  # drawing area (mm)
page = layout.Page(DW, DH, layout.Units.mm, margins=layout.Margins.all(0))
drawing_pdf = backend.get_pdf_bytes(page, settings=layout.Settings(scale=SCALE, fit_page=False))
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
    ("部品番号", "P02 立板（名称は仮）"),
    ("数量", "1個"),
    ("材質", "SS400（仮採用・Q03）"),
    ("板厚", "12 mm（仮・Q05、Q06。代案15または17）"),
    ("工程", "溶接前（購入素材 238×220×12、材料表rev03 No.15。穴・C50・凹みは購入後に加工）"),
    ("単位", "mm"),
    ("尺度", "1:2（A4に収めるため縮小。図中の寸法値を使う）"),
    ("投影法", "第三角法（仮・原図に記載なし、Q16）"),
    ("断面", "なし"),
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
     "・幅220：原図に230の表記もあり、220で作った（Q01）。\n"
     "・丸穴：溶接前φ95.7（細線の円は仕上げφ105.7の参考）。仕上げ径Q02、加工代の扱いQ05。\n"
     "・凹み：深さ2・幅180・隅R25・片面。どちらの面か、深さ、形はQ04。深さ2は側面図に描いていない。\n"
     "・板厚：凹み底の▽▽に加工代を足すと15、代案17（Q06）。\n"
     "・接合辺（下端・P03が当たる面）と溶接記号・開先：原図の指示は未確認。図には描いていない（Q15）。\n"
     "・図枠・用紙・表題欄の様式は仮（Q17）。\n"
     "・縮小図のため、この図から尺度で測らず、図中の寸法値を使う。", 7.5)
out.save(DST)

# 3. read back
chk = pymupdf.open(DST)
p = chk[0]
print("pages", len(chk), "size_mm", round(p.rect.width / mm, 1), round(p.rect.height / mm, 1))
print("jp text sample:", [w for w in p.get_text().split("\n") if "立板" in w][:2])
print("fonts:", [f[3] for f in p.get_fonts()])
