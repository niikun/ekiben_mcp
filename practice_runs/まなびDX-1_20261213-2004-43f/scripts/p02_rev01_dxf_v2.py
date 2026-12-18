from pathlib import Path
import ezdxf

path = Path("out/P02_溶接前_rev01_v2.dxf")
if path.exists():
    raise FileExistsError(f"{path} already exists")

W, H, T = 220, 238, 12      # width(Y) PROVISIONAL Q01, height(Z), thickness PROVISIONAL Q05/Q06
C = 50                      # top corner chamfer
HOLE_Z, HOLE_PRE, HOLE_FIN = 148, 95.7, 105.7   # pre-weld = finish - 10 (rule 4, PROVISIONAL Q02/Q05)
RW, RZ, RR, RD = 180, 48, 25, 2   # recess width, bottom height, corner R, depth (PROVISIONAL Q04)
SIDE_X = W + 70

doc = ezdxf.new("R2010", setup=True)
doc.units = ezdxf.units.MM
for name, color in [("OUTLINE", 7), ("RECESS", 6), ("REF", 8), ("CENTER", 1), ("DIM", 3), ("NOTE", 5)]:
    doc.layers.add(name, color=color)
m = doc.modelspace()
a = lambda layer: {"layer": layer}

m.add_lwpolyline([(0, 0), (W, 0), (W, H - C), (W - C, H), (C, H), (0, H - C)], close=True, dxfattribs=a("OUTLINE"))
cx = W / 2
m.add_circle((cx, HOLE_Z), HOLE_PRE / 2, dxfattribs=a("OUTLINE"))
m.add_circle((cx, HOLE_Z), HOLE_FIN / 2, dxfattribs=a("REF"))
m.add_line((cx - 65, HOLE_Z), (cx + 65, HOLE_Z), dxfattribs=a("CENTER"))
m.add_line((cx, HOLE_Z - 65), (cx, HOLE_Z + 65), dxfattribs=a("CENTER"))

# recess boundary: runs up to the chamfer line (x0 < C, so the chamfer is at z = H - C + x0)
x0, x1 = cx - RW / 2, cx + RW / 2
z_top = (H - C) + x0
b = 0.41421356  # tan(90deg/4): quarter arc, counter-clockwise
m.add_lwpolyline(
    [(x0, z_top, 0), (x0, RZ + RR, b), (x0 + RR, RZ, 0), (x1 - RR, RZ, b), (x1, RZ + RR, 0), (x1, z_top, 0)],
    format="xyb", dxfattribs=a("RECESS"))
m.add_lwpolyline([(SIDE_X, 0), (SIDE_X + T, 0), (SIDE_X + T, H), (SIDE_X, H)], close=True, dxfattribs=a("OUTLINE"))

style = {"dimlfac": 1, "dimtxt": 6, "dimasz": 4, "dimdec": 0}
def dim(base, p1, p2, angle=0, text="<>"):
    m.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle, text=text, dimstyle="EZDXF",
                     override=style, dxfattribs=a("DIM")).render()
dim((0, -25), (0, 0), (W, 0))
dim((-40, 0), (0, 0), (0, H), 90)
dim((-20, 0), (0, 0), (0, RZ), 90)
dim((W + 25, 0), (W, 0), (W, HOLE_Z), 90)
dim((0, H + 22), (x0, z_top), (x1, z_top))
dim((SIDE_X, -25), (SIDE_X, 0), (SIDE_X + T, 0))
# literal text: no diameter symbol (non-ASCII), and keeps one decimal (95.7)
m.add_diameter_dim(center=(cx, HOLE_Z), radius=HOLE_PRE / 2, angle=30, text="DIA 95.7",
                   dimstyle="EZDXF", override=style, dxfattribs=a("DIM")).render()
m.add_radius_dim(center=(x0 + RR, RZ + RR), radius=RR, angle=225, text="R25",
                 dimstyle="EZDXF", override=style, dxfattribs=a("DIM")).render()
m.add_text("C50 x2", height=6, dxfattribs=a("NOTE")).set_placement((W - 5, H + 2))
m.add_text("FINISH DIA 105.7 (REF)", height=5, dxfattribs=a("NOTE")).set_placement((cx - 55, HOLE_Z - 62))

notes = [
    "DRAFT - REVIEW ONLY",
    "P02 UPRIGHT PLATE  QTY 1  REV01  UNIT mm  PRE-WELD SHAPE",
    "MATL: SS400 (PROVISIONAL, Q03)",
    "WIDTH 220 (PROVISIONAL, Q01: DRAWING SHOWS 230 FOR ASSY)",
    "PL THK 12 (PROVISIONAL, Q05/Q06: ALT 15 OR 17)",
    "HOLE DIA 95.7 PRE-WELD = FINISH 105.7 - 10 (PROVISIONAL, Q02/Q05)",
    "RECESS DEPTH 2, R25, ONE FACE (PROVISIONAL, Q04)",
    "BUY SIZE 238 x 220 x 12 (MASTER rev03 NO.15) - HOLE, C50, RECESS AFTER BUY",
]
for i, s in enumerate(notes):
    m.add_text(s, height=7, dxfattribs=a("NOTE")).set_placement((-55, -60 - i * 12))

doc.saveas(path)

# read back: dimension values, and every TEXT/MTEXT in modelspace AND dimension blocks
d = ezdxf.readfile(path)
msp = d.modelspace()
print("dims:", [round(e.get_measurement(), 1) for e in msp.query("DIMENSION")])
bad = []
for layout in [msp] + list(d.blocks):
    for e in layout:
        if e.dxftype() in ("TEXT", "MTEXT"):
            t = e.dxf.text if e.dxftype() == "TEXT" else e.text
            if not all(0x20 <= ord(c) <= 0x7E for c in t):
                bad.append(t)
print("non-ascii strings:", bad)
print("dim texts:", sorted({(e.dxf.text) for e in msp.query("DIMENSION")}))
