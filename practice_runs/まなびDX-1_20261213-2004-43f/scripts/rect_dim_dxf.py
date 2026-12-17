from pathlib import Path
import ezdxf
from ezdxf import units

out = Path("out")
out.mkdir(exist_ok=True)
path = out / "rect_250x150_dim.dxf"
if path.exists():
    raise FileExistsError(f"{path} はすでにあります。別の名前にしてください。")

doc = ezdxf.new("R2010", setup=True)
doc.units = units.MM
msp = doc.modelspace()
msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)

# 幅の寸法（下側に25mm離す）。寸法スタイルは標準の EZDXF
dim = msp.add_linear_dim(
    base=(0, -25), p1=(0, 0), p2=(250, 0), dimstyle="EZDXF",
    override={"dimtxt": 8, "dimasz": 6},
)
dim.render()
doc.saveas(path)

for d in ezdxf.readfile(path).modelspace().query("DIMENSION"):
    print("measurement:", d.get_measurement())
