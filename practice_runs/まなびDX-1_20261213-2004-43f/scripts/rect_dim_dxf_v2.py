from pathlib import Path
import ezdxf
from ezdxf import units

out = Path("out")
out.mkdir(exist_ok=True)
path = out / "rect_250x150_dim_v2.dxf"
if path.exists():
    raise FileExistsError(f"{path} はすでにあります。別の名前にしてください。")

doc = ezdxf.new("R2010", setup=True)
doc.units = units.MM
msp = doc.modelspace()
msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)

# dimlfac=1: 測った長さをそのまま表示する（標準の EZDXF は100倍）
dim = msp.add_linear_dim(
    base=(0, -25), p1=(0, 0), p2=(250, 0), dimstyle="EZDXF",
    override={"dimtxt": 8, "dimasz": 6, "dimlfac": 1},
)
dim.render()
doc.saveas(path)

# 寸法として実際に描かれる文字も読み直す
for d in ezdxf.readfile(path).modelspace().query("DIMENSION"):
    print("measurement:", d.get_measurement())
    for e in d.virtual_entities():
        if e.dxftype() in ("TEXT", "MTEXT"):
            print("表示文字:", e.dxf.text)
