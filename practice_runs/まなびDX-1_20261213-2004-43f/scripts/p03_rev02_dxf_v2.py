from pathlib import Path
import ezdxf

path = Path("out/P03_溶接前_rev02_v2.dxf")
if path.exists():
    raise FileExistsError(f"{path} already exists")

W, H, T = 50, 138, 12       # width (from P02 face to free side), height, thickness
C = 20                      # top corner chamfer on the free side
HX, HZ = 16.5, 14           # M12 position: from P02 face, from bottom (hole contour is HOLD: Q07-Q09)
SIDE_X = W + 70

doc = ezdxf.new("R2010", setup=True)
doc.units = ezdxf.units.MM
for name, color in [("OUTLINE", 7), ("CENTER", 1), ("DIM", 3), ("NOTE", 5)]:
    doc.layers.add(name, color=color)
m = doc.modelspace()
a = lambda layer: {"layer": layer}

# front view: P02 face on the left (x=0), free side on the right (x=W) with the top corner chamfered
m.add_lwpolyline([(0, 0), (W, 0), (W, H - C), (W - C, H), (0, H)], close=True, dxfattribs=a("OUTLINE"))
# M12: position mark only (center cross), no hole contour
m.add_line((HX - 8, HZ), (HX + 8, HZ), dxfattribs=a("CENTER"))
m.add_line((HX, HZ - 8), (HX, HZ + 8), dxfattribs=a("CENTER"))
# side view: thickness
m.add_lwpolyline([(SIDE_X, 0), (SIDE_X + T, 0), (SIDE_X + T, H), (SIDE_X, H)], close=True, dxfattribs=a("OUTLINE"))

style = {"dimlfac": 1, "dimtxt": 6, "dimasz": 4, "dimdec": 0}
def dim(base, p1, p2, angle=0, dec=0):
    m.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle, dimstyle="EZDXF",
                     override={**style, "dimdec": dec}, dxfattribs=a("DIM")).render()
dim((0, -25), (0, 0), (W, 0))
dim((-40, 0), (0, 0), (0, H), 90)
dim((-20, 0), (0, 0), (0, HZ), 90)
dim((0, 40), (0, HZ), (HX, HZ), dec=1)
dim((SIDE_X, -25), (SIDE_X, 0), (SIDE_X + T, 0))
# rev02: C20 chamfer dimensions (20 horizontal on the top edge, 20 vertical on the free side)
# v2: the top (horizontal) dimension line is moved inward (H+15 -> H+2) so the drawing extent is within 175 mm
dim((0, H + 2), (W - C, H), (W, H))
dim((W + 35, 0), (W, H - C), (W, H), 90)
m.add_text("C20", height=6, dxfattribs=a("NOTE")).set_placement((W + 3, H - C + 4))

# rev02: M12 label moved outside the outline (right of the free side), joined to the cross by a leader line
m.add_line((HX + 8, HZ), (W + 4, HZ), dxfattribs=a("NOTE"))
m.add_text("M12 (HOLD)", height=5, dxfattribs=a("NOTE")).set_placement((W + 6, HZ - 2.5))

notes = [
    "DRAFT - REVIEW ONLY",
    "P03 SIDE PLATE  QTY 2 (P03-1, P03-2)  REV02  UNIT mm  PRE-WELD SHAPE",
    "MATL: SS400 (PROVISIONAL, Q03)",
    "PL THK 12",
    "M12 TAPPED HOLE: HOLD (Q07/Q08/Q09) - POSITION ONLY, NO HOLE CONTOUR",
    "POSITION: 16.5 FROM P02 FACE, 14 FROM BOTTOM",
    "P02 FACE ON THE LEFT, C20 ON THE FREE SIDE (P03-1/P03-2 SAME OR MIRRORED: Q08)",
    "BUY SIZE 138 x 50 x 12 (MASTER rev03 NO.15)",
    "REV02: M12 LABEL MOVED OUTSIDE OUTLINE, C20 DIMENSIONS ADDED (20 x 20)",
]
for i, s in enumerate(notes):
    m.add_text(s, height=7, dxfattribs=a("NOTE")).set_placement((-55, -60 - i * 12))

doc.saveas(path)

# read back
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
