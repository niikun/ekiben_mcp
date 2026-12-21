"""部位対応表（features）の部位を、部品図DXFの上に番号つきで重ねてPNGにする。

MCPの道具ではなく、道具から呼ばれる描画の部分。
道具側（ekiben_server.py）が、実行フォルダの確認・表の読み込み・エラー文を受け持つ。
ここは「DXFのパス・表の行・保存先」を受け取って絵にするだけ。
座標は、DXFの左下の図が原点(0,0)・単位mm（表の x_min..y_max と同じ）。
"""
from pathlib import Path
import math
import ezdxf
from ezdxf import path as ezpath
from ezdxf.disassemble import recursive_decompose
from PIL import Image, ImageDraw, ImageFont

FONT = "/mnt/c/Windows/Fonts/msgothic.ttc"
W, H = 2000, 1400
PANEL_X = 1330                      # 右の説明欄の左端（画素）
TOP = 150                           # 図を描き始める高さ（上の表題の下）
MARGIN = 40

# 種別 -> (表示名, 色)。表の「種別」は H/M/J/G の1文字
KINDS = {
    "H": ("穴", (200, 40, 40)),
    "J": ("接合辺", (30, 70, 200)),
    "G": ("外形", (20, 130, 60)),
    "M": ("加工面", (210, 120, 0)),
}
UNKNOWN = ("種別不明", (110, 110, 110))
LAYER_STYLE = {                      # レイヤー -> (色, 太さ)
    "OUTLINE": ((0, 0, 0), 4),
    "RECESS": ((70, 70, 70), 3),
    "CENTER": ((120, 120, 120), 2),
    "DIM": ((90, 90, 90), 2),
}
OTHER_STYLE = ((150, 150, 150), 2)


def _font(n):
    return ImageFont.truetype(FONT, n)


def _collect(msp):
    """DXFから、描く線（点の列）・寸法の文字・斜めの辺を集める。NOTEレイヤー（注記）は描かない。"""
    shapes = []      # (layer, [(x, y), ...])
    dim_texts = []   # (文字, x, y, 角度)
    for e in msp:
        lay = e.dxf.layer
        t = e.dxftype()
        if lay == "NOTE":
            continue
        if t in ("LINE", "LWPOLYLINE", "CIRCLE", "ARC", "POLYLINE"):
            pts = [(v.x, v.y) for v in ezpath.make_path(e).flattening(0.2)]
            if pts:
                shapes.append((lay, pts))
        elif t == "DIMENSION":
            for v in recursive_decompose(list(e.virtual_entities())):
                vt = v.dxftype()
                if vt in ("LINE", "LWPOLYLINE"):
                    pts = [(p.x, p.y) for p in ezpath.make_path(v).flattening(0.2)]
                    shapes.append(("DIM", pts))
                elif vt == "SOLID":
                    pts = [(v.dxf.vtx0.x, v.dxf.vtx0.y), (v.dxf.vtx1.x, v.dxf.vtx1.y),
                           (v.dxf.vtx3.x, v.dxf.vtx3.y), (v.dxf.vtx2.x, v.dxf.vtx2.y)]
                    shapes.append(("DIM", pts + [pts[0]]))
            # 文字は測定値から作り直さず、DXFが実際に表示している文字を読む
            mp = e.dxf.text_midpoint
            for v in e.virtual_entities():
                if v.dxftype() in ("TEXT", "MTEXT"):
                    dim_texts.append((v.plain_text(), mp.x, mp.y, e.dxf.get("angle", 0)))
    return shapes, dim_texts


def _dashed(d, pts, color, width, dash=16, gap=10):
    """点の列に沿って点線を引く。"""
    on, left = True, dash
    for a, b in zip(pts, pts[1:]):
        seg = math.dist(a, b)
        if seg == 0:
            continue
        ux, uy = (b[0] - a[0]) / seg, (b[1] - a[1]) / seg
        pos = 0.0
        while pos < seg:
            step = min(left, seg - pos)
            p0 = (a[0] + ux * pos, a[1] + uy * pos)
            p1 = (a[0] + ux * (pos + step), a[1] + uy * (pos + step))
            if on:
                d.line([p0, p1], fill=color, width=width)
            pos += step
            left -= step
            if left <= 1e-9:
                on = not on
                left = dash if on else gap


def _stroke(d, pts, color, width, hold):
    """保留の部位は点線、それ以外は実線で引く。"""
    if hold:
        _dashed(d, pts, color, width)
    else:
        d.line(pts, fill=color, width=width)


def _wrap(d, text, font, width, max_lines):
    """文字を、画素の幅で折り返す。行数を超えたら最後に「…」を付ける。"""
    lines, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=font) > width:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        if max_lines > 0:
            lines[-1] = lines[-1][:-1] + "…"
    return lines


def _hit(a, b, pad=6):
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def draw_features_png(dxf_path, features, dst, title):
    """DXFの上に features の部位を重ねてPNGにして dst に保存する。

    features: 辞書のリスト。必要な項目は 部位ID・種別・状態・採用値 と
              x_min・x_max・y_min・y_max（数値。DXFの座標、mm）。
    戻り値: 描いた部位の事実（描いた部位ID・図の外形の外にある部位ID・表示尺度）。
    """
    dxf_path, dst = Path(dxf_path), Path(dst)
    if dst.exists():
        raise FileExistsError(f"{dst} はすでにあります。上書きしません。")
    msp = ezdxf.readfile(dxf_path).modelspace()
    shapes, dim_texts = _collect(msp)

    # ---------- 画面への当てはめ ----------
    allpts = [p for _, pts in shapes for p in pts] + [(x, y) for _, x, y, _ in dim_texts]
    minx, maxx = min(p[0] for p in allpts), max(p[0] for p in allpts)
    miny, maxy = min(p[1] for p in allpts), max(p[1] for p in allpts)
    avail_w, avail_h = PANEL_X - 2 * MARGIN - 40, H - TOP - 2 * MARGIN - 40
    S = min(avail_w / (maxx - minx), avail_h / (maxy - miny))      # 画素/mm（見せるだけの尺度）
    ox = MARGIN + 20 + (avail_w - (maxx - minx) * S) / 2 - minx * S
    oy = TOP + MARGIN + (avail_h + (maxy - miny) * S) / 2 + miny * S

    def P(x, y):
        return (ox + x * S, oy - y * S)

    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    # 枠と表題
    d.rectangle([20, 20, W - 20, H - 20], outline="black", width=3)
    d.rectangle([20, 20, W - 20, 120], fill=(235, 235, 235), outline="black", width=2)
    d.text((40, 30), title, font=_font(34), fill="black")
    d.text((40, 76), "確認用（未承認・加工／発注不可）　単位 mm　DRAFT - REVIEW ONLY", font=_font(26), fill=(180, 0, 0))

    # 図形（レイヤーごとの色・太さ）
    for lay, pts in shapes:
        color, width = LAYER_STYLE.get(lay, OTHER_STYLE)
        d.line([P(*p) for p in pts], fill=color, width=width)
    obstacles = []          # ラベルを置いてはいけない場所
    for s, x, y, ang in dim_texts:
        f = _font(26)
        tw = d.textlength(s, font=f)
        px, py = P(x, y)
        if ang == 90:
            tmp = Image.new("RGBA", (int(tw) + 4, 34), (255, 255, 255, 0))
            ImageDraw.Draw(tmp).text((2, 2), s, font=f, fill=(60, 60, 60))
            tmp = tmp.rotate(90, expand=True)
            img.paste(tmp, (int(px - tmp.width / 2), int(py - tmp.height / 2)), tmp)
            obstacles.append((px - 18, py - tw / 2, px + 18, py + tw / 2))
        else:
            d.text((px - tw / 2, py - 14), s, font=f, fill=(60, 60, 60))
            obstacles.append((px - tw / 2, py - 18, px + tw / 2, py + 18))

    # 斜めの辺（面取りなど）。種別Gの辺をこの線に合わせるために使う
    diag = []
    for lay, pts in shapes:
        if lay != "OUTLINE":
            continue
        for a, b in zip(pts, pts[1:]):
            if abs(a[0] - b[0]) > 0.01 and abs(a[1] - b[1]) > 0.01:
                diag.append((a, b))

    # ---------- 部位を重ねる ----------
    ol = Image.new("RGBA", (W, H), (0, 0, 0, 0))       # 半透明の面はここに描く
    od = ImageDraw.Draw(ol)
    targets = []                                          # (部位ID, 色, 引出線の先端の画素)
    drawn, outside = [], []
    # 表の座標は「原点(0,0)を含む図」を基準にしているので、範囲外かどうかはその図の外形で調べる
    boxes = []
    for lay, pts in shapes:
        if lay == "OUTLINE":
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    main = [b for b in boxes if b[0] <= 0.01 and b[1] <= 0.01 and b[2] > 0.01 and b[3] > 0.01]
    ex0, ey0, ex1, ey1 = max(main or boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    for ft in features:
        x0, x1 = float(ft["x_min"]), float(ft["x_max"])
        y0, y1 = float(ft["y_min"]), float(ft["y_max"])
        color = KINDS.get(ft["種別"], UNKNOWN)[1]
        hold = ft["状態"] == "保留"
        w_zero, h_zero = abs(x1 - x0) < 0.01, abs(y1 - y0) < 0.01
        if w_zero and h_zero:                              # 点（穴の中心）
            cx, cy = P(x0, y0)
            r = 16
            ring = [(cx + r * math.cos(t / 20 * 2 * math.pi), cy + r * math.sin(t / 20 * 2 * math.pi)) for t in range(21)]
            _stroke(d, ring, color, 4, hold)
            d.line([(cx - r - 8, cy), (cx + r + 8, cy)], fill=color, width=2)
            d.line([(cx, cy - r - 8), (cx, cy + r + 8)], fill=color, width=2)
            tgt = (cx, cy)
        elif w_zero or h_zero:                             # 直線の辺
            pts = [P(x0, y0), P(x1, y1)]
            _stroke(d, pts, color, 8, hold)
            tgt = ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
        else:
            seg = None
            if ft["種別"] == "G":                          # 斜めの辺が箱の中にあれば、その線に合わせる
                tol = 0.01
                for a, b in diag:
                    if all(x0 - tol <= q[0] <= x1 + tol and y0 - tol <= q[1] <= y1 + tol for q in (a, b)):
                        seg = (a, b)
                        break
            if seg:
                pts = [P(*seg[0]), P(*seg[1])]
                _stroke(d, pts, color, 8, hold)
                tgt = ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
            else:                                          # 面（四角）
                a, b = P(x0, y1), P(x1, y0)
                od.rectangle([a, b], fill=color + (45,))
                box = [a, (b[0], a[1]), b, (a[0], b[1]), a]
                _stroke(d, box, color, 4, hold)
                tgt = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        targets.append((ft["部位ID"], color, tgt))
        obstacles.append((tgt[0] - 14, tgt[1] - 14, tgt[0] + 14, tgt[1] + 14))
        drawn.append(ft["部位ID"])
        if x0 < ex0 - 1 or x1 > ex1 + 1 or y0 < ey0 - 1 or y1 > ey1 + 1:
            outside.append(ft["部位ID"])
    img.paste(Image.alpha_composite(img.convert("RGBA"), ol).convert("RGB"))
    d = ImageDraw.Draw(img)

    # ---------- 番号の箱と引出線（重ならない場所を探して置く） ----------
    cxm, cym = (PANEL_X) / 2, (TOP + H) / 2
    f = _font(26)
    placed = []
    for fid, color, (tx, ty) in targets:
        tw = d.textlength(fid, font=f)
        bw, bh = tw + 16, 44
        base = math.atan2(ty - cym, tx - cxm)               # 図の中心から外へ向かう向きを優先
        best = None
        for r in (80, 130, 190, 260, 340):
            for k in range(16):
                # 0, +22.5°, -22.5°, +45°, -45° ... の順にずらして探す
                ang = base + ((k + 1) // 2) * (math.pi / 8) * (1 if k % 2 else -1)
                bx, by = tx + r * math.cos(ang) - bw / 2, ty + r * math.sin(ang) - bh / 2
                rect = (bx, by, bx + bw, by + bh)
                if rect[0] < 30 or rect[2] > PANEL_X - 20 or rect[1] < 130 or rect[3] > H - 30:
                    continue
                if any(_hit(rect, o) for o in obstacles + placed):
                    continue
                best = rect
                break
            if best:
                break
        if best is None:                                    # 見つからなければ最後の候補をそのまま使う
            best = (tx + 80, ty - 80, tx + 80 + bw, ty - 80 + bh)
        placed.append(best)
        bx, by = best[0], best[1]
        d.line([((best[0] + best[2]) / 2, (best[1] + best[3]) / 2), (tx, ty)], fill=color, width=3)
        d.ellipse([tx - 6, ty - 6, tx + 6, ty + 6], fill=color)
        d.rectangle(best, fill="white", outline=color, width=3)
        d.text((bx + 8, by + 6), fid, font=f, fill=color)

    # ---------- 右の説明欄 ----------
    rx, rw = PANEL_X, W - PANEL_X - 40
    d.text((rx, 150), "部位番号と現行の採用案", font=_font(32), fill="black")
    avail = H - 150 - 60 - 180                               # 凡例と注記のぶんを残す
    for lines_per in (3, 2, 1, 0):
        need = sum(40 + 26 * lines_per + 14 for _ in features)
        if need <= avail:
            break
    y = 200
    for ft in features:
        name, color = KINDS.get(ft["種別"], UNKNOWN)
        body = _wrap(d, ft["採用値"], _font(22), rw - 30, lines_per)
        h = 34 + 26 * len(body)
        d.rectangle([rx, y, rx + 12, y + h], fill=color)
        d.text((rx + 26, y), f"{ft['部位ID']}　{name}　状態：{ft['状態']}", font=_font(26), fill=color)
        for i, line in enumerate(body):
            d.text((rx + 26, y + 34 + i * 26), line, font=_font(22), fill="black")
        y += h + 14
    ly = H - 230
    d.text((rx, ly), "凡例（色は種別）", font=_font(28), fill="black")
    for i, (k, (nm, col)) in enumerate(KINDS.items()):
        x = rx + (i % 2) * 300
        yy = ly + 44 + (i // 2) * 34
        d.rectangle([x, yy, x + 22, yy + 22], fill=col)
        d.text((x + 34, yy - 2), f"{k}：{nm}", font=_font(24), fill="black")
    d.text((rx, ly + 116), "点線＝状態が保留（未確定）", font=_font(24), fill="black")
    d.text((rx, ly + 146), "※表示尺度から製作寸法を測らない。値は表とDXFを正とする。", font=_font(22), fill=(180, 0, 0))
    d.text((rx, ly + 174), "※採用値の全文は analysis/features.json。", font=_font(22), fill="black")

    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst)
    return {"drawn": drawn, "outside_outline": outside, "scale_px_per_mm": round(S, 2), "size": [W, H]}
