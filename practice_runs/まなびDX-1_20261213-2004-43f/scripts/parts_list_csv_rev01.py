import csv
from pathlib import Path

path = Path("out/部品リスト_rev01.csv")
HEADER = ["図番", "部品ID", "外形寸法X(mm)", "外形寸法Y(mm)", "外形寸法Z(mm)", "個数",
          "部品体積(cm³)", "比重", "単重(kg)", "合計重量(kg)", "単価", "価格", "注記"]
DENSITY = 7.85  # 比重(無次元)。材料表 4.04 の kg_per_m2 = 7.85 x 板厚 と同じ

# (部品ID, X, Y, Z, 個数, kg_per_m2, 材料表のitem_no, 板厚, 注記)
rows_src = [
    ("P01", 250, 150, 19, 1, 149.2, 20,
     "【暫定】厚鉄板 STEEL_PLATE 矩形切板 250x150x19、材質SS400仮(Q03)。"
     "MAT-D01：必要板厚17は掲載なしのため購入板厚19を採用（17への追加加工の可否・時期は未確認）。"
     "steel_material_master_rev03.md item_no 20、149.2 kg/m2 x 0.0375 m2、表値計算。"
     "購入後の長穴加工分は控除しない。"),
    ("P02", 238, 220, 12, 1, 94.2, 15,
     "【暫定】厚鉄板 STEEL_PLATE 矩形切板 238x220x12、材質SS400仮(Q03)。"
     "steel_material_master_rev03.md item_no 15、94.2 kg/m2 x 0.05236 m2、表値計算（矩形で計算、C50・穴は購入後加工のため控除しない）。"
     "保留：幅220/230(Q01)、凹みの深さと形(Q04)、板厚12/15/17(Q05・Q06)。板厚を17とする場合は購入19材になり本行を再計算する。"),
    ("P03", 138, 50, 12, 2, 94.2, 15,
     "【暫定】厚鉄板 STEEL_PLATE 矩形切板 138x50x12、材質SS400仮(Q03)。"
     "steel_material_master_rev03.md item_no 15、94.2 kg/m2 x 0.0069 m2、表値計算（C20・M12は購入後加工のため控除しない）。"
     "保留：M12の仕様と加工時期(Q07・Q09)、2個の向き(Q08)。"),
]

with open(path, "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(HEADER)
    for pid, x, y, z, qty, kgm2, item, note in rows_src:
        vol_cm3 = x * y * z / 1000
        unit = kgm2 * (x * y) / 1_000_000   # 表値 x 面積。丸めない
        total = unit * qty
        # 単価・価格は案件で未提示のため空欄（0にしない）
        w.writerow(["まなびDX-1", pid, x, y, z, qty, vol_cm3, DENSITY, unit, total, "", "", note])

# 再読込して検査
with open(path, encoding="utf-8", newline="") as f:
    got = list(csv.reader(f))
assert got[0] == HEADER, "ヘッダーが違う"
assert all(len(r) == 13 for r in got), "列数が13でない行がある"
for r in got[1:]:
    vol_ref = float(r[6]) * float(r[7]) / 1000
    print(r[1], "X,Y,Z=", r[2], r[3], r[4], "qty", r[5], "vol_cm3", r[6],
          "unit", r[8], "total", r[9], "体積方式単重", round(vol_ref, 4))
print("rows:", len(got) - 1, "sum_total:", sum(float(r[9]) for r in got[1:]))
