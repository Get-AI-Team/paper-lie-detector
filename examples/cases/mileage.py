"""里程案例的后续检查：里程差的分布，以及两种字体各有多少整千数。
Follow-up for the mileage case: distribution of miles driven, and round numbers by font.

  curl -L https://osf.io/download/wph5v/ -o driving.xls
  uv run --with xlrd mileage.py driving.xls
"""
import sys
from collections import Counter

import xlrd

book = xlrd.open_workbook(sys.argv[1], formatting_info=True)
sheet = book.sheet_by_index(0)
BEFORE, AFTER = 2, 3  # Odom Reading 1 (Previous) / (Update)

miles, cells, thousands = [], Counter(), Counter()
for r in range(1, sheet.nrows):
    before = sheet.cell_value(r, BEFORE)
    miles.append(sheet.cell_value(r, AFTER) - before)
    font = book.font_list[book.xf_list[sheet.cell_xf_index(r, BEFORE)].font_index].name
    cells[font] += 1
    thousands[font] += before > 0 and before % 1000 == 0

print(f"n = {len(miles)}, min = {min(miles):.0f}, max = {max(miles):.0f}")
bins = Counter(int(m // 5000) for m in miles)
for b in range(12):
    print(f"{b * 5000:>6}–{b * 5000 + 4999:<6} {bins[b]:>5} {'█' * (bins[b] // 50)}")
for font in cells:
    print(f"{font}: {thousands[font]} of {cells[font]} starting readings are multiples of 1,000")
