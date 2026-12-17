from pathlib import Path
import ezdxf

path = Path("out/P01_溶接前_rev01.dxf")
if path.exists():
    raise FileExistsError(f"{path} already exists")

W, L = 150, 250           # P01 outline (analysis/dimensions.json)
T = 17                    # PROVISIONAL: finish 12 + 5 (Q05)
SW, SS = 14, 20           # slot width, straight length
XS, YS = (20, 130), (25, 225)  # slot centers

doc = ezdxf.new("R2010", setup=True)
doc.units = ezdxf.units.MM
for name, color, lt in [("OUTLINE", 7, "CONTINUOUS"), ("CENTER", 1, "CENTER"),
                        ("DIM", 3, "CONTINUOUS"), ("NOTE", 5, "CONTINUOUS")]:
    doc.layers.add(name, color=color, linetype=lt)
m = doc.modelspace()

def rect(x0, y0, x1, y1):
    m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True,
                     dxfattribs={"layer": "OUTLINE"})

rect(0, 0, W, L)          # plan view
rect(W + 70, 0, W + 70 + T, L)  # side view (thickness)

r, h = SW / 2, SS / 2
for x in XS:
    for y in YS:
        m.add_lwpolyline([(x + r, y - h, 0), (x + r, y + h, 1), (x - r, y + h, 0), (x - r, y - h, 1)],
                         format="xyb", close=True, dxfattribs={"layer": "OUTLINE"})
        m.add_line((x - 12, y), (x + 12, y), dxfattribs={"layer": "CENTER", "ltscale": 0.3})
        m.add_line((x, y - h - r - 4), (x, y + h + r + 4), dxfattribs={"layer": "CENTER", "ltscale": 0.3})

style = {"dimlfac": 1, "dimtxt": 6, "dimasz": 4, "dimdec": 0}

def dim(base, p1, p2, angle=0, text="<>"):
    m.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle, text=text, dimstyle="EZDXF",
                     override=style, dxfattribs={"layer": "DIM"}).render()

dim((0, -45), (0, 0), (W, 0))                      # 150
dim((0, -25), (20, 25), (130, 25))                 # 110
dim((0, -25), (0, 0), (20, 25))                    # 20
dim((-50, 0), (0, 0), (0, L), 90)                  # 250
dim((-32, 0), (20, 25), (20, 225), 90)             # 200
dim((-16, 0), (0, 0), (20, 25), 90, "(<>)")        # (25) reference
dim((175, 0), (130, 215), (130, 235), 90)          # slot straight 20
dim((0, 265), (13, 235), (27, 235))                # slot width 14
dim((0, -25), (W + 70, 0), (W + 70 + T, 0))        # thickness

notes = [
    "DRAFT - REVIEW ONLY",
    "P01 BASE PLATE  QTY 1  REV01  UNIT mm  PRE-WELD SHAPE",
    "MATL: SS400 (PROVISIONAL, Q03)",
    "SLOT 4x: W14 x L34 (STRAIGHT 20)",
    "PL THK 17 (PROVISIONAL, Q05): FINISH 12 + 5 ON BOTTOM FACE",
    "MAT-D01: REQ BUY T17; BUY T19 (MASTER rev03 NO.20)",
    "MAT-D01: EXTRA MACH 2mm - NOT CONFIRMED",
    "BUY SIZE 250 x 150 x 19",
]
for i, s in enumerate(notes):
    m.add_text(s, height=7, dxfattribs={"layer": "NOTE"}).set_placement((-55, -68 - i * 12))

doc.saveas(path)

# read back and check
d = ezdxf.readfile(path)
pl = list(d.modelspace().query("LWPOLYLINE[layer=='OUTLINE']"))
print("outlines:", len(pl), "(expect 6)")
print("dims:", [round(e.get_measurement(), 1) for e in d.modelspace().query("DIMENSION")])
