from pathlib import Path

import ezdxf
from ezdxf import bbox, units

out = Path("out/plate_250x150_v2.dxf")
if out.exists():
    raise SystemExit(f"{out} はもうあるので、上書きしません。")
out.parent.mkdir(exist_ok=True)

doc = ezdxf.new("R2010")
doc.units = units.MM
msp = doc.modelspace()
msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
doc.saveas(out)

# 保存したファイルを読み直して確かめる
saved = ezdxf.readfile(out).modelspace()
box = bbox.extents(saved)
print("saved:", out)
print("entities:", [e.dxftype() for e in saved])
print("width:", box.size.x, "height:", box.size.y)
