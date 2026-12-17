from pathlib import Path
import ezdxf

path = Path("out/plate_dim_v2.dxf")
if path.exists():
    raise FileExistsError(f"{path} は既にあります")

doc = ezdxf.new(setup=True)
msp = doc.modelspace()
msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
dim = msp.add_linear_dim(
    base=(0, -25), p1=(0, 0), p2=(250, 0), dimstyle="EZDXF",
    override={"dimtxt": 8, "dimasz": 6, "dimlfac": 1},  # 表示の倍率を1にする
)
dim.render()
doc.saveas(path)
print("saved", path, "measurement:", dim.dimension.get_measurement())
