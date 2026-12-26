"""下図DXFに、記録した置き方（place_part）で部品図の輪郭を重ね、重ね合わせDXFを作る。

MCPの道具ではなく、道具から呼ばれる描画の部分。
道具側（ekiben_server.py）が、実行フォルダ・記録・ファイルの確認、エラー文を受け持つ。
ここは「下図のパス・置き方のリスト・保存先」を受け取ってDXFにするだけ。

重ねるもの：部品図の「正面の図」の OUTLINE・RECESS レイヤーの図形だけ（寸法・注記・横の図は重ねない）。
正面の図＝頂点に原点(0,0)を持つ OUTLINE の折れ線と、その囲みの中にある図形。
置き方：部品図の原点を中心に反時計回りに rotation 度回してから、(x, y) へ移す（place_part の約束）。
"""
from pathlib import Path
import math
import ezdxf
from ezdxf import bbox
from ezdxf.math import Matrix44

LAYERS = ("OUTLINE", "RECESS")       # 部品図から重ねるレイヤー
PART_COLORS = [                      # 部品ごとの識別色（RGB）。下図の灰色と区別できる色
    (220, 40, 40), (30, 90, 220), (20, 150, 60), (220, 130, 0), (150, 50, 190), (0, 150, 160),
]
MARGIN = 0.5                         # 正面の図の囲みに足す余裕（mm）


def _front_view_box(msp):
    """原点(0,0)を頂点に持つ OUTLINE の折れ線の囲み（正面の図の範囲）。なければ None。"""
    for e in msp.query("LWPOLYLINE[layer=='OUTLINE']"):
        if any(abs(px) < 1e-6 and abs(py) < 1e-6 for px, py in e.get_points("xy")):
            return bbox.extents([e])
    return None


def _inside(box, e):
    b = bbox.extents([e])
    if not b.has_data:
        return False
    return (b.extmin.x >= box.extmin.x - MARGIN and b.extmin.y >= box.extmin.y - MARGIN and
            b.extmax.x <= box.extmax.x + MARGIN and b.extmax.y <= box.extmax.y + MARGIN)


def build_overlay(underlay_path, placements, dst):
    """下図に部品図を重ねて dst に保存し、部品ごとの事実を返す。

    placements: [{"part_id", "dxf_path", "x", "y", "rotation"}, ...]
    dst がすでにあれば FileExistsError（上書きしない）。
    部品図に正面の図が見つからなければ ValueError。
    """
    dst = Path(dst)
    if dst.exists():
        raise FileExistsError(f"{dst.name} はすでにあります")

    doc = ezdxf.readfile(underlay_path)          # 下図をそのまま土台にする（入力の下図は書き換えない）
    msp = doc.modelspace()
    parts = []
    for i, p in enumerate(placements):
        src = ezdxf.readfile(p["dxf_path"]).modelspace()
        box = _front_view_box(src)
        if box is None:
            raise ValueError(f"{Path(p['dxf_path']).name} に原点(0,0)を頂点に持つ OUTLINE の折れ線がありません")

        layer_name = f"PART_{p['part_id']}"
        if layer_name not in doc.layers:
            layer = doc.layers.add(layer_name)
            layer.rgb = PART_COLORS[i % len(PART_COLORS)]

        m = Matrix44.chain(Matrix44.z_rotate(math.radians(p["rotation"])),
                           Matrix44.translate(p["x"], p["y"], 0))
        placed = []
        for e in src:
            if e.dxf.layer not in LAYERS or not _inside(box, e):
                continue
            c = e.copy()
            c.dxf.layer = layer_name
            c.dxf.color = 256                    # BYLAYER：部品のレイヤーの色を受け継ぐ
            if c.dxf.hasattr("true_color"):
                c.dxf.discard("true_color")
            c.transform(m)
            msp.add_entity(c)
            placed.append(c)

        b = bbox.extents(placed)
        parts.append({
            "part_id": p["part_id"],
            "layer": layer_name,
            "entities": len(placed),
            "box_mm": [round(b.extmin.x, 1), round(b.extmin.y, 1),
                       round(b.extmax.x, 1), round(b.extmax.y, 1)] if b.has_data else [],
        })

    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(dst)
    return {"dxf": dst.name, "parts": parts}
