from pathlib import Path
import ezdxf
from ezdxf import units

out = Path("out")
out.mkdir(exist_ok=True)
path = out / "text_sokoita.dxf"
if path.exists():
    raise FileExistsError(f"{path} はすでにあります。別の名前にしてください。")

doc = ezdxf.new("R2010")
doc.units = units.MM
doc.styles.new("JP", dxfattribs={"font": "msgothic.ttc"})
msp = doc.modelspace()

# 250x150 の外形と、その中の文字
msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
msp.add_text("底板", height=20, dxfattribs={"style": "JP"}).set_placement(
    (125, 75), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER
)
doc.saveas(path)

# 読み直して確認
for t in ezdxf.readfile(path).modelspace().query("TEXT"):
    print("text:", t.dxf.text, "height:", t.dxf.height, "style:", t.dxf.style)
