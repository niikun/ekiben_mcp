from pathlib import Path
import ezdxf
from ezdxf.disassemble import recursive_decompose
from PIL import Image, ImageDraw, ImageFont

DXF = Path("out/P03_溶接前_rev01.dxf")
PNG = Path("out/P03_修正指示用_rev01.png")
if PNG.exists():
    raise FileExistsError(f"{PNG} already exists")

FONT = "/mnt/c/Windows/Fonts/msgothic.ttc"
def font(n): return ImageFont.truetype(FONT, n)

doc = ezdxf.readfile(DXF)
msp = doc.modelspace()

# ---------- 図形はすべて現行DXFから読む ----------
lines = {"OUTLINE": [], "CENTER": [], "DIM": []}   # layer -> list of [(x,y),...]
def poly_of(e):
    if e.dxftype() == "LINE":
        return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
    if e.dxftype() == "LWPOLYLINE":
        pts = [(p[0], p[1]) for p in e.get_points()]
        return pts + [pts[0]] if e.closed else pts
    return None

for e in msp:
    lay = e.dxf.layer
    if e.dxftype() in ("LINE", "LWPOLYLINE") and lay in lines:
        lines[lay].append(poly_of(e))
    elif e.dxftype() == "DIMENSION":
        for v in recursive_decompose([x for x in e.virtual_entities()]):
            t = v.dxftype()
            if t in ("LINE", "LWPOLYLINE"):
                lines["DIM"].append(poly_of(v))
            elif t == "SOLID":
                pts = [(v.dxf.vtx0.x, v.dxf.vtx0.y), (v.dxf.vtx1.x, v.dxf.vtx1.y),
                       (v.dxf.vtx3.x, v.dxf.vtx3.y), (v.dxf.vtx2.x, v.dxf.vtx2.y)]
                lines["DIM"].append(pts + [pts[0]])

# 寸法の文字は、寸法の測定値から作る（表示桁は寸法ごとの dimdec を使う）
dim_texts = []
for e in msp.query("DIMENSION"):
    m = e.get_measurement()
    dec = e.override().get("dimdec", 0) if hasattr(e, "override") else 0
    s = f"{m:.{dec}f}"
    mp = e.dxf.text_midpoint
    ang = e.dxf.get("angle", 0)
    dim_texts.append((s, mp.x, mp.y, ang))

# ---------- 部位の位置もDXFから求める ----------
side = min(lines["OUTLINE"], key=lambda p: min(q[0] for q in p) * -1)  # 一番右の図(板厚)
front = [p for p in lines["OUTLINE"] if p is not side][0]
fx = [q[0] for q in front]; fy = [q[1] for q in front]
x0, x1, y0, y1 = min(fx), max(fx), min(fy), max(fy)
# 面取り: 水平でも垂直でもない斜めの辺
cham = None
for a, b in zip(front, front[1:]):
    if a[0] != b[0] and a[1] != b[1]:
        cham = (a, b)
cc = ((cham[0][0] + cham[1][0]) / 2, (cham[0][1] + cham[1][1]) / 2)
cham_size = round(abs(cham[0][0] - cham[1][0]))
# M12: CENTER 線の交点
cx = [q[0] for p in lines["CENTER"] for q in p]; cy = [q[1] for p in lines["CENTER"] for q in p]
hole = ((min(cx) + max(cx)) / 2, (min(cy) + max(cy)) / 2)
sx = [q[0] for q in side]; sy = [q[1] for q in side]
thick = max(sx) - min(sx)

# ---------- 画像 ----------
W, H = 2000, 1400
S = 6.2                                  # px/mm（画像の表示尺度。製作寸法は測らない）
ox, oy = 330, 1030                       # DXF原点 (0,0) の画素位置（y は上向きを反転）
def P(x, y): return (ox + x * S, oy - y * S)

img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)

# 枠と表題
d.rectangle([20, 20, W - 20, H - 20], outline="black", width=3)
d.rectangle([20, 20, W - 20, 120], fill=(235, 235, 235), outline="black", width=2)
d.text((40, 32), "部品別 修正指示用画像　まなびDX-1　P03 側板（P03-1 / P03-2）　rev01", font=font(34), fill="black")
d.text((40, 76), "確認用（未承認・加工／発注不可）　単位 mm　溶接前の単品形状　DRAFT - REVIEW ONLY", font=font(26), fill=(180, 0, 0))

# 図形
for p in lines["OUTLINE"]:
    d.line([P(*q) for q in p], fill="black", width=4)
for p in lines["CENTER"]:
    d.line([P(*q) for q in p], fill=(120, 120, 120), width=2)
for p in lines["DIM"]:
    d.line([P(*q) for q in p], fill=(90, 90, 90), width=2)
for s, x, y, ang in dim_texts:
    f = font(26)
    tw = d.textlength(s, font=f)
    if ang == 90:
        tmp = Image.new("RGBA", (int(tw) + 4, 34), (255, 255, 255, 0))
        ImageDraw.Draw(tmp).text((2, 2), s, font=f, fill=(60, 60, 60))
        tmp = tmp.rotate(90, expand=True)
        px, py = P(x, y)
        img.paste(tmp, (int(px - tmp.width / 2), int(py - tmp.height / 2)), tmp)
    else:
        px, py = P(x, y)
        d.text((px - tw / 2, py - 14), s, font=f, fill=(60, 60, 60))

# ビュー名
d.text(P(x0 - 25, -48), "正面図（原図V2に対応）　P02の面が左", font=font(26), fill="black")
d.text(P(min(sx) - 25, -48), "板厚の図", font=font(26), fill="black")

# 部位番号（番号の箱＋引出線。引出線の先端は対象の穴・辺・面取りの上）
def tag(label, anchor, target, color):
    ax, ay = anchor
    f = font(26)
    tw = d.textlength(label, font=f)
    tx, ty = P(*target)
    d.line([(ax, ay + 18), (tx, ty)], fill=color, width=3)
    d.ellipse([tx - 7, ty - 7, tx + 7, ty + 7], fill=color)
    d.rectangle([ax - 8, ay - 4, ax + tw + 8, ay + 40], fill="white", outline=color, width=3)
    d.text((ax, ay), label, font=f, fill=color)

RED, BLUE, GREEN = (200, 40, 40), (30, 70, 200), (20, 130, 60)
tag("P03-H01", (P(x1, y0)[0] + 90, P(x1, y0)[1] - 330), hole, RED)
tag("P03-J01", (P(x0, y0)[0] + 20, P(x0, y0)[1] + 100), ((x0 + x1) / 2 + 8, y0), BLUE)
tag("P03-J02", (P(x0, y0)[0] - 250, P(x0, y1)[1] + 200), (x0, (y0 + y1) / 2 + 10), BLUE)
tag("P03-G01", (P(x1, y1)[0] + 70, P(x1, y1)[1] + 10), cc, GREEN)
tag("P03", (P(x0, y1)[0] + 40, P(x0, y1)[1] + 60), (x0 + 6, y1 - 6), (0, 0, 0))

# 右の説明欄
rx = 1180
d.text((rx, 150), "部位番号と現行の採用案", font=font(32), fill="black")
rows = [
    ("P03-H01", "M12ねじ穴（穴）", RED,
     ["位置：P02の面から16.5、下端から14（3表の溶接前採用値）", "径・貫通／止まり：保留（Q07）　向き：保留（Q08）", "加工時期：保留（Q09）　※穴の輪郭は描いていない", "状態：保留（位置のみ）"]),
    ("P03-J01", "下端の接合辺（P01の上面と接合）", BLUE,
     ["開先：未指定（⑤で確認。推定の開先は加えていない）", "状態：未指定"]),
    ("P03-J02", "左端の接合辺（P02の面と接合）", BLUE,
     ["開先：未指定（⑤で確認。推定の開先は加えていない）", "状態：未指定"]),
    ("P03-G01", f"上端の自由側 C{cham_size} 面取り（外形）", GREEN,
     [f"原図値 C{cham_size}、溶接前もC{cham_size}を採用", "状態：原図に基づく案（P03-1/-2の向きは Q08）"]),
]
y = 200
for pid, title, col, body in rows:
    d.rectangle([rx, y, rx + 12, y + 30 + 30 * len(body)], fill=col)
    d.text((rx + 26, y), f"{pid}　{title}", font=font(28), fill=col)
    for i, b in enumerate(body):
        d.text((rx + 26, y + 38 + i * 30), b, font=font(24), fill="black")
    y += 70 + 30 * len(body)

d.text((rx, y + 10), "部品の概要（P03）", font=font(30), fill="black")
info = ["数量 2（P03-1、P03-2）　材質 SS400（仮・Q03）", f"外形 {round(y1-y0)}（高さ）×{round(x1-x0)}（出幅）、板厚 {round(thick)}",
        "購入素材 138×50×12（材料表rev03 item_no 15）"]
for i, s in enumerate(info):
    d.text((rx, y + 52 + i * 30), s, font=font(24), fill="black")
y += 52 + 3 * 30 + 24

d.text((rx, y), "凡例", font=font(30), fill="black")
for i, (c, s) in enumerate([(RED, "赤：保留（未確定）"), (BLUE, "青：未指定（開先）"), (GREEN, "緑：原図に基づく案"), ((0, 0, 0), "黒：部品番号")]):
    d.rectangle([rx, y + 46 + i * 32, rx + 22, y + 46 + i * 32 + 22], fill=c)
    d.text((rx + 34, y + 44 + i * 32), s, font=font(24), fill="black")
y += 46 + 4 * 32 + 14

d.text((rx, y), "修正の指定方法：部品番号・部位番号で指定してください。", font=font(24), fill="black")
d.text((rx, y + 32), "　書き方の例（手順書の例）：P03-J01：P03側、片面C3の開先を追加", font=font(24), fill="black")
d.text((rx, y + 70), "※部位番号は画像上の仮番号です（部位対応表に未登録）。", font=font(24), fill=(180, 0, 0))
d.text((rx, y + 102), "※この画像の表示尺度から製作寸法を測らないでください。", font=font(24), fill="black")

img.save(PNG)

# 読み直し
chk = Image.open(PNG)
print("png size:", chk.size, "long side >= 1600:", max(chk.size) >= 1600)
print("dxf outline front bbox:", (float(x0), float(y0), float(x1), float(y1)), "thickness:", float(thick))
print("hole:", tuple(float(v) for v in hole), "chamfer mid:", tuple(float(v) for v in cc), "chamfer C:", cham_size)
print("dim texts:", [t[0] for t in dim_texts])
