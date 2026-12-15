import FreeCAD as App
import Part

# 板を1枚作る試験用スクリプト（単位 mm）
# 幅100 x 奥行50 x 厚み12 の直方体
doc = App.newDocument("plate_test")
plate = doc.addObject("Part::Box", "Plate")
plate.Length = 100
plate.Width = 50
plate.Height = 12
doc.recompute()
