# FreeCADの中で動くスクリプト。ekiben_server.py から freecadcmd.exe 経由で呼ばれる。
# 開くファイルのパスは環境変数 FCSTD_PATH で受け取る（Windows形式に変換済み）。
import json
import os

import FreeCAD

doc = FreeCAD.openDocument(os.environ["FCSTD_PATH"])
shapes = [o for o in doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull()]
object_sizes = []
object_names = []
object_bbs = []
for o in shapes:
    bb = o.Shape.BoundBox
    size = (round(bb.XLength, 1), round(bb.YLength, 1), round(bb.ZLength, 1))
    # BoundBoxはそのままJSONにできないので、最小角と最大角の数値だけ取り出す
    object_bbs.append({
        "min": (round(bb.XMin, 1), round(bb.YMin, 1), round(bb.ZMin, 1)),
        "max": (round(bb.XMax, 1), round(bb.YMax, 1), round(bb.ZMax, 1)),
    })
    object_names.append(o.Label)
    object_sizes.append(size)

# 目印「RESULT 」を付けて1行で出す。ekiben_server.py はこの行だけを拾う。
print("RESULT " + json.dumps({"objects": len(doc.Objects), "shapes": len(shapes), "object_names":object_names, "object_bbs": object_bbs, "object_sizes": object_sizes}))