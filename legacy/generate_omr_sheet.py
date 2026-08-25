# -*- coding: utf-8 -*-
"""
TTM-style OMR answer sheet generator (A4).
Produces:
  - cavab_kagizi_OMR.pdf   : printable blank sheet
  - omr_template.json      : machine-readable bubble coordinate map (pt + px@300dpi)
Everything is parameterised at the top so the layout can be retuned.
"""
import json
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ---------------------------------------------------------------- fonts
pdfmetrics.registerFont(TTFont("DJ",  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DJB", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))

# ---------------------------------------------------------------- config
PW, PH = A4                       # 595.276 x 841.890 pt
DPI = 300
PT2PX = DPI / 72.0

MARGIN      = 22
REG_SIZE    = 13                  # corner fiducial square size (pt)
REG_INSET   = 10

BUBBLE_R    = 3.95                # bubble radius (pt)  -> ~2.9 mm diameter
BUBBLE_LW   = 0.7

CYAN        = (0.318, 0.780, 0.882)
CYAN_D      = (0.180, 0.640, 0.760)
WHITE       = (1, 1, 1)
BLACK       = (0, 0, 0)
ORANGE      = (0.976, 0.573, 0.278)
RED         = (0.85, 0.15, 0.15)

ALPHABET = list("ABCÇDEƏFGĞHXIİJKQLMNOÖPRSŞTUÜVYZ")   # 32 Azerbaijani letters
DIGITS   = list("0123456789")

# field sizes
N_AD, N_SOYAD, N_ATA = 12, 14, 12
N_PHONE   = 9
N_SCHOOL  = 3
N_WORKNO  = 5
N_QUESTIONS = 90
Q_PER_BLOCK = 30
Q_OPTIONS = list("ABCDE")
CLASSES   = list("12345678")
VARIANTS  = list("ABCD")
SECTIONS  = [("A", "Az"), ("R", "Rus")]
GENDERS   = [("K", "Kişi"), ("Q", "Qadın")]
LANGS     = [("İ", "İngilis"), ("R", "Rus"), ("A", "Alman"), ("F", "Fransız")]

TEMPLATE = {
    "page": {"width_pt": PW, "height_pt": PH, "dpi": DPI,
             "width_px": round(PW * PT2PX), "height_px": round(PH * PT2PX)},
    "bubble_radius_pt": BUBBLE_R, "bubble_radius_px": round(BUBBLE_R * PT2PX, 2),
    "origin": "PDF points = bottom-left origin; px = top-left origin at 300 dpi",
    "registration_marks": [], "fields": {}
}

c = canvas.Canvas("cavab_kagizi_OMR.pdf", pagesize=A4)
c.setTitle("Cavab Kağızı - OMR")


# ---------------------------------------------------------------- helpers
def px(x, y):
    """PDF pt (bottom-left) -> pixel (top-left) at DPI."""
    return round(x * PT2PX, 2), round((PH - y) * PT2PX, 2)


def bubble(cx, cy, label="", fs=5.2, fill=CYAN):
    c.setFillColorRGB(*fill)
    c.setStrokeColorRGB(*WHITE)
    c.setLineWidth(BUBBLE_LW)
    c.circle(cx, cy, BUBBLE_R, stroke=1, fill=1)
    if label:
        c.setFillColorRGB(*WHITE)
        c.setFont("DJ", fs)
        c.drawCentredString(cx, cy - fs * 0.36, label)


def panel(x, y, w, h, r=3):
    c.setFillColorRGB(*CYAN)
    c.setStrokeColorRGB(*CYAN)
    c.roundRect(x, y, w, h, r, stroke=0, fill=1)


def header(x, y, w, text, fs=7.5, h=10):
    """Cyan title strip with white bold text."""
    c.setFillColorRGB(*CYAN_D)
    c.roundRect(x, y, w, h, 2, stroke=0, fill=1)
    c.setFillColorRGB(*WHITE)
    c.setFont("DJB", fs)
    c.drawCentredString(x + w / 2, y + h / 2 - fs * 0.36, text)


def writebox(x, y, w, h):
    c.setFillColorRGB(*WHITE)
    c.setStrokeColorRGB(*CYAN_D)
    c.setLineWidth(0.5)
    c.rect(x, y, w, h, stroke=1, fill=1)


def record(field, entries, meta=None):
    d = {"bubbles": entries}
    if meta:
        d.update(meta)
    TEMPLATE["fields"][field] = d


# ---------------------------------------------------------------- fiducials
def reg_marks():
    pts = [(REG_INSET, PH - REG_INSET - REG_SIZE),
           (PW - REG_INSET - REG_SIZE, PH - REG_INSET - REG_SIZE),
           (REG_INSET, REG_INSET),
           (PW - REG_INSET - REG_SIZE, REG_INSET)]
    names = ["top_left", "top_right", "bottom_left", "bottom_right"]
    c.setFillColorRGB(*BLACK)
    for (x, y), n in zip(pts, names):
        c.rect(x, y, REG_SIZE, REG_SIZE, stroke=0, fill=1)
        cx, cy = x + REG_SIZE / 2, y + REG_SIZE / 2
        ux, uy = px(cx, cy)
        TEMPLATE["registration_marks"].append(
            {"name": n, "center_pt": [round(cx, 2), round(cy, 2)],
             "center_px": [ux, uy], "size_pt": REG_SIZE})


# ---------------------------------------------------------------- name grids
def name_grid(x, y_top, ncols, title, field):
    """Returns width. Draws header + write-in row + 32-row alphabet matrix."""
    pad = 5
    w = ncols * COLP + 2 * pad
    header(x, y_top - 10, w, title, 8, 10)
    wb_y = y_top - 10 - 13
    writebox(x + pad - 1, wb_y, ncols * COLP + 2, 12)   # handwriting strip
    c.setStrokeColorRGB(*CYAN)
    c.setLineWidth(0.4)
    for i in range(1, ncols):
        c.line(x + pad + i * COLP, wb_y, x + pad + i * COLP, wb_y + 12)

    grid_top = wb_y - 3
    gh = len(ALPHABET) * ROWP + 3
    panel(x, grid_top - gh, w, gh)

    entries = []
    for col in range(ncols):
        cx = x + pad + COLP * (col + 0.5)
        for ri, ch in enumerate(ALPHABET):
            cy = grid_top - 4 - ri * ROWP - ROWP / 2 + 1
            bubble(cx, cy, ch)
            ux, uy = px(cx, cy)
            entries.append({"col": col, "value": ch,
                            "pt": [round(cx, 2), round(cy, 2)], "px": [ux, uy]})
    record(field, entries, {"type": "letter_grid", "columns": ncols,
                            "options": ALPHABET,
                            "writein_box_pt": [round(x + pad - 1, 2), round(wb_y, 2),
                                               round(ncols * COLP + 2, 2), 12]})
    return w, grid_top - gh


def digit_grid(x, y_top, groups, field_names, title, rowp=None, gap=8):
    """groups: list of column counts, drawn side by side under one header."""
    rowp = rowp or DROWP
    pad = 5
    total_cols = sum(groups)
    w = total_cols * COLP + 2 * pad + gap * (len(groups) - 1)
    if len(groups) == 1:
        header(x, y_top - 10, w, title[0], 7.5, 10)
    else:
        gx = x + pad
        for g, t in zip(groups, title):
            header(gx - 2, y_top - 10, g * COLP + 4, t, 6.5, 10)
            gx += g * COLP + gap
    wb_y = y_top - 10 - 13
    gx = x + pad
    for g in groups:
        writebox(gx - 1, wb_y, g * COLP + 2, 12)
        c.setStrokeColorRGB(*CYAN)
        c.setLineWidth(0.4)
        for i in range(1, g):
            c.line(gx + i * COLP, wb_y, gx + i * COLP, wb_y + 12)
        gx += g * COLP + gap

    grid_top = wb_y - 3
    gh = 10 * rowp + 3
    panel(x, grid_top - gh, w, gh)

    gx = x + pad
    for g, fname in zip(groups, field_names):
        entries = []
        for col in range(g):
            cx = gx + COLP * (col + 0.5)
            for ri, ch in enumerate(DIGITS):
                cy = grid_top - 4 - ri * rowp - rowp / 2 + 1
                bubble(cx, cy, ch)
                ux, uy = px(cx, cy)
                entries.append({"col": col, "value": ch,
                                "pt": [round(cx, 2), round(cy, 2)], "px": [ux, uy]})
        record(fname, entries, {"type": "digit_grid", "columns": g, "options": DIGITS})
        gx += g * COLP + gap
    return w, grid_top - gh


# ================================================================ DRAW
reg_marks()

# --- title
c.setFillColorRGB(*CYAN_D)
c.roundRect(PW / 2 - 70, PH - MARGIN - 14, 140, 13, 2, stroke=0, fill=1)
c.setFillColorRGB(*WHITE)
c.setFont("DJB", 9)
c.drawCentredString(PW / 2, PH - MARGIN - 10.6, "CAVAB KAĞIZI")

# --- name panels
CONTENT_X, CONTENT_W = MARGIN, PW - 2 * MARGIN
COLP = 13.1
ROWP = 9.9
gap = (CONTENT_W - ((N_AD + N_SOYAD + N_ATA) * COLP + 3 * 10)) / 2

y_names = PH - MARGIN - 18
x = CONTENT_X
w1, ybot = name_grid(x, y_names, N_AD, "AD", "ad")
x += w1 + gap
w2, _ = name_grid(x, y_names, N_SOYAD, "SOYAD", "soyad")
x += w2 + gap
w3, _ = name_grid(x, y_names, N_ATA, "ATA ADI", "ata_adi")

# ================================================================ MID SECTION
SEC_B_TOP = ybot - 8
DROWP = 9.9

# ---- right: contact number
right_x = CONTENT_X + CONTENT_W - (N_PHONE * COLP + 10)
digit_grid(right_x, SEC_B_TOP, [N_PHONE], ["elaqe_nomresi"], ["ƏLAQƏ NÖMRƏSİ"])

# ---- left: small option fields
def opt_row(x, y, items, field, ftype, boxw=None, title=None, vertical=False, labels=True):
    entries = []
    if vertical:
        for i, (val, lab) in enumerate(items):
            cy = y - i * 11
            writebox(x, cy - 4.6, 42, 9.2)
            c.setFillColorRGB(*CYAN_D)
            c.setFont("DJ", 6)
            c.drawString(x + 2, cy - 2.2, lab)
            cx = x + 50
            bubble(cx, cy, val)
            ux, uy = px(cx, cy)
            entries.append({"col": 0, "value": val, "label": lab,
                            "pt": [round(cx, 2), round(cy, 2)], "px": [ux, uy]})
    else:
        for i, it in enumerate(items):
            val = it if isinstance(it, str) else it[0]
            cx = x + COLP * (i + 0.5)
            bubble(cx, y, val)
            ux, uy = px(cx, y)
            entries.append({"col": 0, "value": val,
                            "pt": [round(cx, 2), round(y, 2)], "px": [ux, uy]})
    record(field, entries, {"type": ftype, "columns": 1,
                            "options": [i if isinstance(i, str) else i[0] for i in items]})


# XARICI DIL (vertical list)
xd_x = CONTENT_X
header(xd_x, SEC_B_TOP - 10, 68, "XARİCİ DİL", 6.5, 10)
panel(xd_x, SEC_B_TOP - 10 - 47, 68, 47)
opt_row(xd_x + 2, SEC_B_TOP - 17, LANGS, "xarici_dil", "single_choice", vertical=True)

# VARIANT
v_x = xd_x + 78
header(v_x, SEC_B_TOP - 10, 4 * COLP + 6, "VARİANT", 6.5, 10)
panel(v_x, SEC_B_TOP - 10 - 13, 4 * COLP + 6, 13)
opt_row(v_x + 3, SEC_B_TOP - 16.5, VARIANTS, "variant", "single_choice")

# BOLME
b_x = v_x + 4 * COLP + 16
header(b_x, SEC_B_TOP - 10, 2 * COLP + 20, "BÖLMƏ", 6.5, 10)
panel(b_x, SEC_B_TOP - 10 - 13, 2 * COLP + 20, 13)
writebox(b_x + 2, SEC_B_TOP - 22, 15, 11)
opt_row(b_x + 18, SEC_B_TOP - 16.5, SECTIONS, "bolme", "single_choice")

# CINS
g_x = b_x + 2 * COLP + 30
header(g_x, SEC_B_TOP - 10, 2 * COLP + 6, "CİNS", 6.5, 10)
panel(g_x, SEC_B_TOP - 10 - 13, 2 * COLP + 6, 13)
opt_row(g_x + 3, SEC_B_TOP - 16.5, GENDERS, "cins", "single_choice")

# SINIF
s_x = v_x
header(s_x, SEC_B_TOP - 40, 8 * COLP + 6, "SİNİF", 6.5, 10)
panel(s_x, SEC_B_TOP - 40 - 13, 8 * COLP + 6, 13)
opt_row(s_x + 3, SEC_B_TOP - 46.5, CLASSES, "sinif", "single_choice")

# logo placeholder
c.setStrokeColorRGB(*CYAN_D)
c.setLineWidth(1.2)
c.circle(PW / 2 + 20, SEC_B_TOP - 42, 22, stroke=1, fill=0)
c.setFillColorRGB(*CYAN_D)
c.setFont("DJB", 11)
c.drawCentredString(PW / 2 + 20, SEC_B_TOP - 45, "TTM")

# ================================================================ QUESTIONS
SEC_C_TOP = SEC_B_TOP - 130

# right column: school + work number
sw_w = (N_SCHOOL + N_WORKNO) * COLP + 10 + 8
sw_x = CONTENT_X + CONTENT_W - sw_w
digit_grid(sw_x, SEC_C_TOP, [N_SCHOOL, N_WORKNO],
           ["mekteb", "is_nomresi"],
           ["MƏKTƏB", "İŞ NÖMRƏSİ"])

# questions panel
q_x = CONTENT_X
q_w = sw_x - CONTENT_X - 12
header(q_x, SEC_C_TOP - 10, q_w, "İMTAHAN SUALLARI", 8, 10)

QCOLP = (q_w - 10) / Q_PER_BLOCK
QROWP = 11.0
block_h = 11 + len(Q_OPTIONS) * QROWP + 4
q_entries = []
by = SEC_C_TOP - 13

for blk in range(N_QUESTIONS // Q_PER_BLOCK):
    top = by - blk * (block_h + 5)
    # question numbers
    c.setFillColorRGB(0.15, 0.35, 0.45)
    c.setFont("DJ", 5.2)
    for i in range(Q_PER_BLOCK):
        qn = blk * Q_PER_BLOCK + i + 1
        c.drawCentredString(q_x + 5 + QCOLP * (i + 0.5), top - 7.5, str(qn))
    panel(q_x, top - 11 - len(Q_OPTIONS) * QROWP - 4, q_w, len(Q_OPTIONS) * QROWP + 4)
    for i in range(Q_PER_BLOCK):
        qn = blk * Q_PER_BLOCK + i + 1
        cx = q_x + 5 + QCOLP * (i + 0.5)
        for ri, opt in enumerate(Q_OPTIONS):
            cy = top - 11 - 2 - ri * QROWP - QROWP / 2 + 1
            bubble(cx, cy, opt)
            ux, uy = px(cx, cy)
            q_entries.append({"question": qn, "value": opt,
                              "pt": [round(cx, 2), round(cy, 2)], "px": [ux, uy]})

record("suallar", q_entries, {"type": "answers", "count": N_QUESTIONS,
                             "options": Q_OPTIONS, "per_block": Q_PER_BLOCK})

# ================================================================ FOOTER
f_y = by - 3 * (block_h + 5) - 6
c.setStrokeColorRGB(*CYAN_D)
c.setLineWidth(0.8)
c.roundRect(CONTENT_X, f_y - 42, CONTENT_W, 42, 3, stroke=1, fill=0)

c.setFillColorRGB(*RED)
c.setFont("DJB", 6.5)
c.drawString(CONTENT_X + 8, f_y - 13, "Qeyd:")
c.setFillColorRGB(0.1, 0.1, 0.1)
c.setFont("DJ", 6.5)
c.drawString(CONTENT_X + 32, f_y - 13,
             "Cavab kağızı üzrə ad, soyad, ata adı, iş nömrəsi, məktəb nömrəsi,")
c.drawString(CONTENT_X + 8, f_y - 23,
             "bölmə, xarici dil, variant və sinif mütləq işarələnməlidir!")
c.setFont("DJ", 6)
c.drawString(CONTENT_X + 8, f_y - 34,
             "Yalnız qara və ya göy rəngli qeyd edin. Dairəni tam dolduruş edin.")

lx = CONTENT_X + 330
c.setFillColorRGB(0.1, 0.1, 0.1)
c.setFont("DJ", 6.5)
c.drawString(lx, f_y - 13, "Düzgün qaralama")
c.setFillColorRGB(0.08, 0.10, 0.35)
c.circle(lx + 88, f_y - 11, BUBBLE_R, stroke=0, fill=1)

c.setFillColorRGB(0.1, 0.1, 0.1)
c.drawString(lx, f_y - 27, "Səhv qaralama")
c.setStrokeColorRGB(0.08, 0.10, 0.35)
c.setLineWidth(0.8)
for i in range(5):
    bx = lx + 88 + i * 14
    c.circle(bx, f_y - 25, BUBBLE_R, stroke=1, fill=0)
    if i == 0:
        c.line(bx - 3, f_y - 28, bx + 3, f_y - 22)
        c.line(bx - 3, f_y - 22, bx + 3, f_y - 28)
    elif i == 1:
        c.setFillColorRGB(0.08, 0.10, 0.35)
        c.circle(bx, f_y - 25, 1.5, stroke=0, fill=1)
    elif i == 2:
        c.circle(bx, f_y - 25, 2.2, stroke=1, fill=0)
    elif i == 3:
        c.line(bx - 3.5, f_y - 25, bx + 3.5, f_y - 25)
    else:
        c.line(bx - 3, f_y - 22, bx + 3.5, f_y - 21)

c.setFillColorRGB(0.55, 0.55, 0.55)
c.setFont("DJ", 5)
c.drawString(CONTENT_X + 30, MARGIN - 12, "FORM: TTM-90-A4-v1  |  A4 210x297mm  |  print at 100% scale, no fit-to-page")

c.showPage()
c.save()

with open("omr_template.json", "w", encoding="utf-8") as f:
    json.dump(TEMPLATE, f, ensure_ascii=False, indent=1)

tot = sum(len(v["bubbles"]) for v in TEMPLATE["fields"].values())
print("fields:", list(TEMPLATE["fields"]))
print("total bubbles:", tot)
print("questions bottom y:", f_y)
