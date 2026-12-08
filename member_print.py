# -*- coding: utf-8 -*-
"""
会員管理システムの印刷処理
（印刷選択画面 → プレビュー → プリンター印刷 / PDF保存 / 中止）

member_print_preview_zoom.py から印刷部分を分離したもの。
本体からは show_print_dialog(親ウィンドウ, 会員データ) を呼び出す。
このファイルから本体（member_print_preview_zoom.py）を import しないこと。
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from tkinter import font as tkfont

import os
import unicodedata
import shutil
import tempfile
import fitz  # PyMuPDF: PDFページをプレビュー画像として描画するために使用
from PIL import Image, ImageTk
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table
from reportlab.lib import colors, pagesizes
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas
import re
import json


# ===============================================================
# 会員一覧（会員名簿一覧表）
# A4縦：1人を2行で印刷 / A4横：1人を1行で印刷。どちらも文字は10pt
# ===============================================================
LIST_TITLE = "会員名簿一覧表"           # 各ページのヘッダーに表示する標題
LIST_FONT_SIZE = 10                    # 表の文字の大きさ（pt）
LIST_LEADING = 12                      # 表の行の高さ（pt）
LIST_CELL_PAD = 3                      # セル内の左右の余白（片側pt）
LIST_MARGINS = dict(leftMargin=10*mm, rightMargin=8*mm, topMargin=18*mm, bottomMargin=15*mm)
LIST_FONT_CHOICES = ["MS 明朝", "MS ゴシック"]   # 会員一覧で選べるフォント（PDFに埋め込む）

# A4縦の列幅（合計192mm = 210mm - 左10mm - 右8mm）
#   1行目：ID / 氏名 / カナ / 生年月日 / 性別
#   2行目：〒番号 / 住所（2・3列目をつなげる） / 電話番号 / 空き
LIST_PORTRAIT_HEADERS = [["ID", "氏名", "カナ", "生年月日", "性別"],
                         ["〒番号", "住所", "", "電話番号", ""]]
LIST_PORTRAIT_WIDTHS = [22*mm, 51*mm, 76*mm, 28.5*mm, 14.5*mm]

# A4横の列幅（合計279mm = 297mm - 左10mm - 右8mm）
LIST_LANDSCAPE_HEADERS = ["ID", "氏名", "カナ", "〒番号", "住所", "電話番号", "性別", "生年月日"]
LIST_LANDSCAPE_WIDTHS = [12.3*mm, 39*mm, 57*mm, 18.9*mm, 92.3*mm, 26*mm, 13.5*mm, 20*mm]

# 会員一覧の設定の初期値
LIST_DEFAULTS = {
    "list_orientation": "portrait",    # portrait:A4縦 / landscape:A4横
    "list_font": "MS 明朝",
}

# -------------------------------
# このPCで会員一覧に使えるフォントの一覧（MS 明朝・MS ゴシックがないPCでは内蔵の平成明朝）
# -------------------------------
def available_list_fonts():
    installed = available_postcard_fonts()
    return [f for f in LIST_FONT_CHOICES if f in installed] or ["平成明朝（内蔵）"]

# -------------------------------
# 各ページにヘッダー（標題）とフッター（n / N ページ）を描くキャンバスを作る
# 総ページ数は最後まで作らないと分からないため、全ページを一度ためてから書き込む
# -------------------------------
def make_numbered_canvas(font_name, title):
    class NumberedCanvas(pdf_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for page_state in self._saved_pages:
                self.__dict__.update(page_state)
                width, height = self._pagesize
                self.setFont(font_name, 14)
                self.drawCentredString(width / 2, height - 12*mm, title)
                self.setFont(font_name, 9)
                self.drawCentredString(width / 2, 8*mm, f"{self._pageNumber} / {total} ページ")
                super().showPage()
            super().save()
    return NumberedCanvas

# -------------------------------
# 会員一覧のPDFを生成する
# options: 会員一覧の設定（list_orientation / list_font）。省略時は初期値
# 氏名・カナ・住所・性別は、列幅を超えるときはセルの中で折り返す
# -------------------------------
def generate_pdf(filepath, data, options=None):
    opt = dict(LIST_DEFAULTS, **(options or {}))
    font_name = register_pdf_font(opt["list_font"])
    cell_style = ParagraphStyle(name="ListCell", fontName=font_name,
                                fontSize=LIST_FONT_SIZE, leading=LIST_LEADING)

    def text(value):                    # そのまま表示する値（ID・郵便番号・電話番号・生年月日）
        return "" if value is None else str(value)

    def para(value):                    # 折り返しを許可する値（& < > は文字として表示されるよう変換）
        return Paragraph(xml_escape(text(value)), cell_style)

    style = [
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), LIST_FONT_SIZE),
        ("LEADING", (0, 0), (-1, -1), LIST_LEADING),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), LIST_CELL_PAD),
        ("RIGHTPADDING", (0, 0), (-1, -1), LIST_CELL_PAD),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.grey),
    ]

    if opt["list_orientation"] == "landscape":
        page_size = pagesizes.landscape(pagesizes.A4)
        rows = [LIST_LANDSCAPE_HEADERS]
        for r in data:
            rows.append([text(r[0]), para(r[1]), para(r[2]), text(r[3]),
                         para(r[4]), text(r[5]), para(r[6]), text(r[7])])
        widths = LIST_LANDSCAPE_WIDTHS
        header_rows = 1
        style += [
            # 見出し：ID・〒番号・電話番号・生年月日は中央揃え
            ("ALIGN", (0, 0), (0, 0), "CENTER"),     # ID
            ("ALIGN", (3, 0), (3, 0), "CENTER"),     # 郵便番号
            ("ALIGN", (5, 0), (5, 0), "CENTER"),     # 電話番号
            ("ALIGN", (7, 0), (7, 0), "CENTER"),     # 生年月日
            # 明細（2行目から最終行）：ID・郵便番号・電話番号・生年月日は右揃え
            ("ALIGN", (0, 1), (0, -1), "RIGHT"),     # 1列目 : ID
            ("ALIGN", (3, 1), (3, -1), "RIGHT"),     # 4列目 : 郵便番号
            ("ALIGN", (5, 1), (5, -1), "RIGHT"),     # 6列目 : 電話番号
            ("ALIGN", (7, 1), (7, -1), "RIGHT"),     # 8列目 : 生年月日
        ]
    else:
        page_size = pagesizes.A4
        rows = [list(row) for row in LIST_PORTRAIT_HEADERS]
        style.append(("SPAN", (1, 1), (2, 1)))                   # 見出しの「住所」を2列分に
        for r in data:
            i = len(rows)
            rows.append([text(r[0]), para(r[1]), para(r[2]), text(r[7]), para(r[6])])
            rows.append([text(r[3]), para(r[4]), "", text(r[5]), ""])
            style += [
                ("SPAN", (1, i + 1), (2, i + 1)),                # 住所を2列分に
                ("NOSPLIT", (0, i), (-1, i + 1)),                # 1人分の2行をページの境目で分けない
                ("LINEABOVE", (0, i), (-1, i), 0.8, colors.black),   # 1人ごとの区切りを太線に
            ]
        widths = LIST_PORTRAIT_WIDTHS
        header_rows = 2
        style += [
            # 見出し：ID・〒番号・生年月日・電話番号は中央揃え
            ("ALIGN", (0, 0), (0, 0), "CENTER"),     # ID
            ("ALIGN", (0, 1), (0, 1), "CENTER"),      # 〒番号
            ("ALIGN", (3, 0), (3, 1), "CENTER"),      # 生年月日（上段）・電話番号（下段）
            # 明細（3行目から最終行）：ID・郵便番号・生年月日・電話番号は右揃え
            ("ALIGN", (0, 2), (0, -1), "RIGHT"),     # 1列目 : ID (上段) ・郵便番号 (下段)
            ("ALIGN", (3, 2), (3, -1), "RIGHT"),     # 4列目：生年月日（上段）・電話番号（下段）
        ]

    # 見出し行：薄い灰色の背景、下に太線。各ページの先頭に繰り返す
    style += [
        ("BACKGROUND", (0, 0), (-1, header_rows - 1), colors.HexColor("#eeeeee")),
        ("LINEBELOW", (0, header_rows - 1), (-1, header_rows - 1), 0.8, colors.black),
    ]

    table = Table(rows, colWidths=widths, repeatRows=header_rows)
    table.setStyle(style)

    doc = SimpleDocTemplate(filepath, pagesize=page_size, title=LIST_TITLE, **LIST_MARGINS)
    doc.build([table], canvasmaker=make_numbered_canvas(font_name, LIST_TITLE))

# -------------------------------
# Paragraph の書式記号（& < >）を文字として表示されるように変換する
# -------------------------------
def xml_escape(value):
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

# ===============================================================
# 宛名葉書（縦書き）
# ===============================================================

# 葉書の大きさ（縦向き）
POSTCARD_W, POSTCARD_H = 100*mm, 148*mm

# 郵便番号枠（日本郵便の規格を基準にした値。位置は葉書の左端・上端からの距離）
# プリンターにより数mmずれることがあるため、段階3で位置調整（mm）を追加する
ZIP_BOX_LEFTS = [44.0, 51.0, 58.0, 65.6, 72.4, 79.2, 86.0]   # 各桁の枠の左端（mm）
ZIP_BOX_TOP = 12.0                                          # 枠の上端（mm）
ZIP_BOX_W, ZIP_BOX_H = 5.7, 8.0                             # 枠の幅・高さ（mm）
ZIP_FONT_SIZE = 13                                          # 郵便番号の文字の大きさ（pt）

# 住所（右側の縦書き）
ADDR_X = 84.0                 # 1行目の中心の位置（左端からmm）
ADDR_TOP = 27.0               # 書き始めの位置（上端からmm）
ADDR_BOTTOM = 140.0           # 書き終わりの限界（上端からmm）
ADDR_SIZE, ADDR_MIN_SIZE = 14, 9           # 文字の大きさ（pt）。長い住所は最小サイズまで縮める
ADDR_LINE_GAP = 1.5           # 行の間隔（文字の大きさに対する倍率）
ADDR_INDENT = 2               # 2行目（建物名など）の字下げ（文字数）

# 氏名（中央の縦書き）
NAME_X = 50.0                 # 中心の位置（左端からmm）
NAME_TOP = 35.0               # 書き始めの位置（上端からmm）
NAME_BOTTOM = 138.0           # 書き終わりの限界（上端からmm）
NAME_SIZE, NAME_MIN_SIZE = 26, 14          # 文字の大きさ（pt）。長い氏名は最小サイズまで縮める

# 葉書で選べるフォント（表示名: (種類, フォント名またはファイル名, .ttcの中の番号)）
# "cid" は reportlab 内蔵の日本語フォント（どのPCでも使えるが、PDFに埋め込まれない）
# "ttf" は Windows のフォントフォルダにあるフォント（PDFに埋め込まれる）。PCにないものは一覧に出さない
POSTCARD_FONT_CANDIDATES = [
    ("AR 行書体",            "ttf", "jsin00b.ttc",           0),
    ("AR P行書体",            "ttf", "jsin00b.ttc",           1),
    ("AR 行楷書体",          "ttf", "JSKA00H.TTC",           0),
    ("AR 楷書体",            "ttf", "jkai00m.ttc",           0),
    ("HG 行書体",            "ttf", "HGRGY.TTC",             0),
    ("HG 正楷書体-PRO",      "ttf", "HGRSKP.TTF",            0),
    ("MS 明朝",              "ttf", "msmincho.ttc",          0),
    ("MS ゴシック",          "ttf", "msgothic.ttc",          0),
    ("游明朝",               "ttf", "yumin.ttf",             0),
    ("游ゴシック",           "ttf", "YuGothR.ttc",           0),
    ("BIZ UD明朝",           "ttf", "BIZ-UDMinchoM.ttc",     0),
    ("BIZ UDゴシック",       "ttf", "BIZ-UDGothicR.ttc",     0),
    ("UD デジタル 教科書体", "ttf", "UDDigiKyokashoN-R.ttc", 0),
    ("平成明朝（内蔵）",     "cid", "HeiseiMin-W3",          0),
    ("平成角ゴシック（内蔵）", "cid", "HeiseiKakuGo-W5",     0),
]
POSTCARD_HONORIFICS = ["様", "殿", "御中", "先生", "（なし）"]   # 敬称の選択肢
POSTCARD_OFFSET_LIMIT = 10.0      # 位置調整の上限（±mm）

# 葉書の設定の初期値（設定ファイルがないとき・読めないときに使う）
POSTCARD_DEFAULTS = {
    "font": "MS 明朝",            # このPCにないときは一覧の先頭のフォントを使う
    "honorific": "様",
    "kanji_number": True,         # 住所の数字を漢数字にする
    "offset_x": 0.0,              # 左右の位置調整（mm、＋で右へ）
    "offset_y": 0.0,              # 上下の位置調整（mm、＋で下へ）
}

PT_TO_MM = 25.4 / 72              # 1pt を mm に換算する係数

# 縦書きのとき90度回転して描く文字（長音・ハイフン・括弧など）
VERTICAL_ROTATE_CHARS = set("ー－-‐―−～〜…‥（）()「」『』【】［］[]｛｝{}〈〉《》＝=→←")
# 縦書きのとき右上に寄せて描く文字（小さい仮名・句読点）
VERTICAL_SHIFT_CHARS = set("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ、。，．")
KANJI_DIGITS = str.maketrans("0123456789", "〇一二三四五六七八九")

# -------------------------------
# 郵便番号から数字7桁を取り出す（7桁でなければ空文字）
# -------------------------------
def zip_digits(zipcode):
    digits = re.sub(r"\D", "", unicodedata.normalize("NFKC", zipcode or ""))
    return digits if len(digits) == 7 else ""

# -------------------------------
# 縦書き用に文字を整える
# 半角カナ→全角、英数字→全角（数字は指定により漢数字）、ハイフン類→「－」
# -------------------------------
def to_vertical_text(text, kanji_number=False):
    text = unicodedata.normalize("NFKC", text or "").strip()   # 半角カナ・全角英数を統一
    text = re.sub(r"\s+", "　", text)                          # 空白は全角スペース1つにまとめる
    text = re.sub(r"[-‐―−ｰ]", "ー", text)                      # ハイフン類を「ー」に統一（縦書きでは縦棒になる）
    if kanji_number:
        text = text.translate(KANJI_DIGITS)
    # 残った半角英数字・記号を全角にする
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in text)

# -------------------------------
# 縦書きで1行描く（x_mm：行の中心、top_mm：書き始め。どちらも葉書の左端・上端からのmm）
# -------------------------------
def draw_vertical(c, text, x_mm, top_mm, font_name, size):
    pitch = size * PT_TO_MM                       # 1文字分の高さ（mm）
    cx = x_mm * mm
    for i, ch in enumerate(text):
        cell_top = POSTCARD_H - (top_mm + pitch * i) * mm
        if ch == "　":
            continue
        if ch in VERTICAL_ROTATE_CHARS:
            # 文字の中心で時計回りに90度回転させる
            c.saveState()
            c.translate(cx, cell_top - size / 2)
            c.rotate(-90)
            c.setFont(font_name, size)
            c.drawCentredString(0, -size * 0.38, ch)
            c.restoreState()
        else:
            dx = dy = 0
            if ch in VERTICAL_SHIFT_CHARS:
                dx, dy = size * 0.12, size * 0.12      # 右上に少し寄せる
            c.setFont(font_name, size)
            c.drawCentredString(cx + dx, cell_top - size * 0.88 + dy, ch)

# -------------------------------
# 住所を縦書きの行に分ける
# 空白の位置で1行目（住所）と2行目（建物名など）に分け、長い場合は文字を小さくする。
# 最小の大きさでも収まらないときは次の行へ折り返す。
# 戻り値：(文字の大きさ, [(行の文字列, 字下げ文字数), ...])
# -------------------------------
def layout_address(address, kanji_number):
    parts = (address or "").strip().split(maxsplit=1)
    line1 = to_vertical_text(parts[0] if parts else "", kanji_number)
    line2 = to_vertical_text(parts[1], kanji_number) if len(parts) > 1 else ""
    avail = ADDR_BOTTOM - ADDR_TOP

    def chars_per_line(size):
        return int(avail // (size * PT_TO_MM))

    need = max(len(line1), len(line2) + ADDR_INDENT if line2 else 0)
    size = ADDR_SIZE
    while size > ADDR_MIN_SIZE and need > chars_per_line(size):
        size -= 0.5

    n = chars_per_line(size)
    lines = [(line1[i:i + n], 0) for i in range(0, len(line1), n)] or [("", 0)]
    if line2:
        m = n - ADDR_INDENT
        lines += [(line2[i:i + m], ADDR_INDENT) for i in range(0, len(line2), m)]
    return size, lines

# -------------------------------
# このPCで使える葉書用フォントの表示名の一覧（PCにあるWindowsフォント → 内蔵フォントの順）
# -------------------------------
def available_postcard_fonts():
    font_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    names = []
    for label, kind, name, _index in POSTCARD_FONT_CANDIDATES:
        if kind == "cid" or os.path.exists(os.path.join(font_dir, name)):
            names.append(label)
    return names

# -------------------------------
# 表示名のフォントを reportlab に登録し、PDFで使うフォント名を返す
# 見つからない・読み込めないときは内蔵の平成明朝を使う
# -------------------------------
def register_pdf_font(label):
    for cand_label, kind, name, index in POSTCARD_FONT_CANDIDATES:
        if cand_label != label:
            continue
        if kind == "cid":
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(UnicodeCIDFont(name))
            return name
        reg_name = f"Postcard-{os.path.splitext(name)[0]}-{index}"
        if reg_name in pdfmetrics.getRegisteredFontNames():
            return reg_name
        path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name)
        try:
            pdfmetrics.registerFont(TTFont(reg_name, path, subfontIndex=index))
            return reg_name
        except Exception:
            break
    pdfmetrics.registerFont(UnicodeCIDFont("HeiseiMin-W3"))
    return "HeiseiMin-W3"

# -------------------------------
# 宛名葉書のPDFを生成する（1人1ページ）
# guides=True のときは確認用に葉書の外枠と郵便番号枠を描く（プレビュー用）
# options: 葉書の設定（font / honorific / kanji_number / offset_x / offset_y）。省略時は初期値
# 位置調整は印字内容全体（郵便番号・住所・氏名）を動かす。確認用の枠は葉書そのものの位置なので動かさない
# -------------------------------
def generate_postcard_pdf(filepath, data, guides=False, options=None):
    opt = dict(POSTCARD_DEFAULTS, **(options or {}))
    font_name = register_pdf_font(opt["font"])
    honorific = "" if opt["honorific"] in ("", "（なし）") else opt["honorific"]
    kanji_number = opt["kanji_number"]

    c = pdf_canvas.Canvas(filepath, pagesize=(POSTCARD_W, POSTCARD_H))
    c.setTitle("宛名葉書")

    for row in data:
        name, zipcode, address = row[1], row[3], row[4]

        if guides:
            c.setStrokeColor(colors.lightgrey)
            c.setLineWidth(0.5)
            c.rect(0.5, 0.5, POSTCARD_W - 1, POSTCARD_H - 1)
            c.setStrokeColor(colors.red)
            for left in ZIP_BOX_LEFTS:
                c.rect(left * mm, POSTCARD_H - (ZIP_BOX_TOP + ZIP_BOX_H) * mm,
                       ZIP_BOX_W * mm, ZIP_BOX_H * mm)
            c.setStrokeColor(colors.black)

        # 位置調整（＋で右・下へ。PDFの座標は上が＋なので上下は符号を反転する）
        c.saveState()
        c.translate(opt["offset_x"] * mm, -opt["offset_y"] * mm)

        # ---- 郵便番号：枠の中央に1桁ずつ ----
        c.setFont(font_name, ZIP_FONT_SIZE)
        for left, digit in zip(ZIP_BOX_LEFTS, zip_digits(zipcode)):
            x = (left + ZIP_BOX_W / 2) * mm
            y = POSTCARD_H - (ZIP_BOX_TOP + ZIP_BOX_H / 2) * mm - ZIP_FONT_SIZE * 0.35
            c.drawCentredString(x, y, digit)

        # ---- 住所：右側に縦書き（2行目は字下げして左へ） ----
        size, lines = layout_address(address, kanji_number)
        for i, (text, indent) in enumerate(lines):
            x = ADDR_X - i * size * PT_TO_MM * ADDR_LINE_GAP
            draw_vertical(c, text, x, ADDR_TOP + indent * size * PT_TO_MM, font_name, size)

        # ---- 氏名＋敬称：中央に大きく縦書き ----
        name_text = to_vertical_text(name) + ("　" + honorific if honorific else "")
        avail = NAME_BOTTOM - NAME_TOP
        size = NAME_SIZE
        while size > NAME_MIN_SIZE and len(name_text) * size * PT_TO_MM > avail:
            size -= 0.5
        draw_vertical(c, name_text, NAME_X, NAME_TOP, font_name, size)

        c.restoreState()
        c.showPage()
    c.save()

# ===============================================================
# 印刷設定の保存・読み込み
# 設定ファイルはこのプログラムと同じフォルダの print_settings.json
# （.gitignore により Git の管理対象外。各PCの設定として保存される）
# ===============================================================
SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "print_settings.json")

# 選択画面の設定の初期値
DIALOG_DEFAULTS = dict(POSTCARD_DEFAULTS, **LIST_DEFAULTS, kind="list", output="pdf", preview=True)

def load_print_settings():
    settings = dict(DIALOG_DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        # 既知の項目で、初期値と同じ型のものだけ使う（壊れた値で動かなくなるのを防ぐ）
        for key, default in DIALOG_DEFAULTS.items():
            value = saved.get(key)
            if isinstance(default, float) and isinstance(value, (int, float)) and not isinstance(value, bool):
                settings[key] = float(value)
            elif value is not None and type(value) is type(default):
                settings[key] = value
    except (OSError, ValueError, AttributeError):
        pass        # ファイルがない・壊れているときは初期値を使う
    return settings

def save_print_settings(settings):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except OSError:
        pass        # 保存できなくても印刷は続ける

# -------------------------------
# 葉書を印刷できない会員（郵便番号が7桁でない・住所が空）を分ける
# 戻り値：(印刷できる会員, 印刷できない会員)
# -------------------------------
def split_printable_postcards(data):
    ok, ng = [], []
    for row in data:
        if zip_digits(row[3]) and (row[4] or "").strip():
            ok.append(row)
        else:
            ng.append(row)
    return ok, ng

# -------------------------------
# プリンターへ送信
# -------------------------------
def send_to_printer(filepath):
    try:
        # 既定のPDF閲覧アプリの「印刷」動作を呼び出し、既定プリンターへ送信する
        os.startfile(filepath, "print")
        return True
    except OSError as e:
        messagebox.showerror("印刷エラー", f"プリンターへの送信に失敗しました。\n{e}")
        return False

# -------------------------------
# 一時フォルダにPDFを生成（プレビュー・直接出力の共通処理）
# 成功時はPDFのパス、失敗時はNoneを返す
# kind: "list"（会員一覧） / "postcard"（宛名葉書）
# preview=True のときはプレビュー用（葉書は確認用の枠付き）のPDFを生成する
# -------------------------------
def create_temp_pdf(data, kind="list", preview=False, options=None):
    try:
        if kind == "postcard":
            name = "member_postcard_preview.pdf" if preview else "member_postcard.pdf"
            temp_path = os.path.join(tempfile.gettempdir(), name)
            generate_postcard_pdf(temp_path, data, guides=preview, options=options)
        else:
            temp_path = os.path.join(tempfile.gettempdir(), "member_list_preview.pdf")
            generate_pdf(temp_path, data, options=options)
    except Exception as e:
        messagebox.showerror("エラー", f"PDF生成に失敗しました。\n{e}")
        return None
    return temp_path

# -------------------------------
# PDFの保存先を選択（キャンセル時は空文字を返す）
# -------------------------------
def ask_save_path(parent, kind="list"):
    return filedialog.asksaveasfilename(
        parent=parent,
        title="PDFファイルに保存",
        defaultextension=".pdf",
        initialfile="member_postcard.pdf" if kind == "postcard" else "member_list.pdf",
        filetypes=[("PDF ファイル", "*.pdf")])

# -------------------------------
# 生成済みPDFを保存先へコピー
# -------------------------------
def copy_pdf(src_path, dst_path):
    try:
        shutil.copyfile(src_path, dst_path)
    except Exception as e:
        messagebox.showerror("エラー", f"PDF保存に失敗しました。\n{e}")
        return False
    messagebox.showinfo("完了", f"PDFを保存しました\n{dst_path}")
    return True

# -------------------------------
# 生成済みPDFをプリンターへ送信
# -------------------------------
def print_pdf(src_path):
    if send_to_printer(src_path):
        messagebox.showinfo("完了", "プリンターへ送信しました")
        return True
    return False

# -------------------------------
# 葉書をプリンターで印刷する前の確認
# 既定のPDFアプリの設定で印刷されるため、用紙と倍率の設定を案内する
# -------------------------------
def confirm_postcard_print(parent):
    return messagebox.askokcancel(
        "葉書の印刷",
        "既定のプリンターと PDF アプリの設定で印刷します。\n"
        "郵便番号の位置がずれないよう、次の設定になっているか確認してください。\n\n"
        "・用紙：はがき\n"
        "・倍率：100%（実際のサイズ）\n"
        "　※「用紙に合わせる」は使わないでください\n\n"
        "印刷しますか？", parent=parent)

# -------------------------------
# 全角文字を2桁として、表示幅が width になるよう空白で埋める
# （選択リストで氏名の後ろのカナの位置を揃えるため）
# -------------------------------
def pad_display(text, width):
    used = sum(2 if unicodedata.east_asian_width(c) in "FWA" else 1 for c in text)
    return text + " " * max(0, width - used)

# -------------------------------
# 印刷選択画面
# （印刷の種類・対象・出力方法を選んで実行する）
# data: 本体から渡される全会員データ（ID順）
#       (ID, 氏名, カナ, 郵便番号, 住所, 電話番号, 性別名称, 生年月日)
# -------------------------------
def show_print_dialog(root, data):
    if not data:
        messagebox.showinfo("情報", "出力する会員データがありません")
        return

    dlg = tk.Toplevel(root)
    dlg.title("印刷")
    dlg.transient(root)
    dlg.grab_set()
    dlg.resizable(False, False)

    # 前回の設定を読み込む（対象は毎回「全員」から始める）
    settings = load_print_settings()

    kind_var    = tk.StringVar(value=settings["kind"])       # 印刷の種類 list:会員一覧 / postcard:宛名葉書
    target_var  = tk.StringVar(value="all")                  # 対象 all:全員 / range:IDの範囲 / select:対象者を選ぶ
    output_var  = tk.StringVar(value=settings["output"])     # 出力方法 pdf:PDF保存 / printer:プリンター印刷
    preview_var = tk.BooleanVar(value=settings["preview"])   # 出力前にプレビューを表示するか

    body = tk.Frame(dlg, padx=12, pady=10)
    body.pack(fill="both", expand=True)

    # ---- 印刷の種類 ----
    kind_frame = tk.LabelFrame(body, text="印刷の種類", padx=10, pady=5)
    kind_frame.pack(fill="x", pady=(0, 8))
    tk.Radiobutton(kind_frame, text="会員一覧", variable=kind_var, value="list",
                   command=lambda: update_kind_state()).pack(side="left")
    tk.Radiobutton(kind_frame, text="宛名葉書（縦書き）", variable=kind_var, value="postcard",
                   command=lambda: update_kind_state()).pack(side="left", padx=(20, 0))

    # ---- 対象 ----
    target_frame = tk.LabelFrame(body, text="対象", padx=10, pady=5)
    target_frame.pack(fill="x", pady=(0, 8))

    ids = [str(row[0]) for row in data]

    tk.Radiobutton(target_frame, text="全員", variable=target_var, value="all",
                   command=lambda: update_target_state()).grid(row=0, column=0, sticky="w")

    tk.Radiobutton(target_frame, text="ID の範囲", variable=target_var, value="range",
                   command=lambda: update_target_state()).grid(row=1, column=0, sticky="w")
    range_frame = tk.Frame(target_frame)
    range_frame.grid(row=1, column=1, sticky="w", padx=(10, 0))
    combo_from = ttk.Combobox(range_frame, values=ids, width=8, justify="right")
    combo_to   = ttk.Combobox(range_frame, values=ids, width=8, justify="right")
    combo_from.set(ids[0])     # 初期値：最小のID
    combo_to.set(ids[-1])      # 初期値：最大のID
    combo_from.pack(side="left")
    tk.Label(range_frame, text="〜").pack(side="left", padx=5)
    combo_to.pack(side="left")

    tk.Radiobutton(target_frame, text="対象者を選ぶ", variable=target_var, value="select",
                   command=lambda: update_target_state()).grid(row=2, column=0, sticky="w")

    # 対象者リスト（クリックするたびに選択／解除が切り替わる）
    list_frame = tk.Frame(target_frame)
    list_frame.grid(row=3, column=0, columnspan=2, sticky="w", padx=(20, 0), pady=(2, 0))
    member_list = tk.Listbox(list_frame, selectmode="multiple", height=8, width=50,
                             font=("MS Gothic", 10), exportselection=False)
    list_scroll = tk.Scrollbar(list_frame, orient="vertical", command=member_list.yview)
    member_list.config(yscrollcommand=list_scroll.set)
    member_list.pack(side="left")
    list_scroll.pack(side="left", fill="y")

    for row in data:
        name = "" if row[1] is None else str(row[1])
        kana = "" if row[2] is None else str(row[2])
        member_list.insert("end", f"{row[0]:>6}  {pad_display(name, 16)}  {kana}")

    sel_frame = tk.Frame(target_frame)
    sel_frame.grid(row=4, column=0, columnspan=2, sticky="w", padx=(20, 0), pady=(4, 0))
    count_label = tk.Label(sel_frame, text="選択中：0 名")

    def update_count(event=None):
        count_label.config(text=f"選択中：{len(member_list.curselection())} 名")

    def select_all_members():
        member_list.selection_set(0, "end")
        update_count()

    def clear_all_members():
        member_list.selection_clear(0, "end")
        update_count()

    btn_sel_all  = tk.Button(sel_frame, text="全て選択", command=select_all_members)
    btn_sel_none = tk.Button(sel_frame, text="全て解除", command=clear_all_members)
    btn_sel_all.pack(side="left")
    btn_sel_none.pack(side="left", padx=5)
    count_label.pack(side="left", padx=(15, 0))
    member_list.bind("<<ListboxSelect>>", update_count)

    # 選ばれていない対象の入力部分は無効（灰色）にする
    def update_target_state():
        target = target_var.get()
        range_state  = "normal" if target == "range" else "disabled"
        select_state = "normal" if target == "select" else "disabled"
        combo_from.config(state=range_state)
        combo_to.config(state=range_state)
        member_list.config(state=select_state)
        btn_sel_all.config(state=select_state)
        btn_sel_none.config(state=select_state)

    update_target_state()

    # ---- 会員一覧の設定（会員一覧のときだけ有効） ----
    list_frame = tk.LabelFrame(body, text="会員一覧の設定（会員一覧のときだけ有効）", padx=10, pady=5)
    list_frame.pack(fill="x", pady=(0, 8))

    orientation_var = tk.StringVar(
        value=settings["list_orientation"] if settings["list_orientation"] in ("portrait", "landscape")
        else LIST_DEFAULTS["list_orientation"])
    list_fonts = available_list_fonts()
    list_font_var = tk.StringVar(
        value=settings["list_font"] if settings["list_font"] in list_fonts else list_fonts[0])

    tk.Label(list_frame, text="用紙").grid(row=0, column=0, sticky="w")
    list_radios = [
        tk.Radiobutton(list_frame, text="A4 縦（1人2行）", variable=orientation_var, value="portrait"),
        tk.Radiobutton(list_frame, text="A4 横（1人1行）", variable=orientation_var, value="landscape"),
    ]
    list_radios[0].grid(row=0, column=1, sticky="w", padx=(10, 0))
    list_radios[1].grid(row=0, column=2, sticky="w", padx=(10, 0))

    tk.Label(list_frame, text="フォント").grid(row=1, column=0, sticky="w")
    for i, name in enumerate(list_fonts):
        rb = tk.Radiobutton(list_frame, text=name, variable=list_font_var, value=name)
        rb.grid(row=1, column=1 + i, sticky="w", padx=(10, 0))
        list_radios.append(rb)

    # ---- 葉書の設定（宛名葉書のときだけ有効） ----
    pc_frame = tk.LabelFrame(body, text="葉書の設定（宛名葉書のときだけ有効）", padx=10, pady=5)
    pc_frame.pack(fill="x", pady=(0, 8))

    font_names = available_postcard_fonts()
    font_var = tk.StringVar(value=settings["font"] if settings["font"] in font_names else font_names[0])
    honorific_var = tk.StringVar(value=settings["honorific"] if settings["honorific"] in POSTCARD_HONORIFICS
                                 else POSTCARD_HONORIFICS[0])
    kanji_var = tk.BooleanVar(value=settings["kanji_number"])
    offset_x_var = tk.StringVar(value=f"{settings['offset_x']:.1f}")
    offset_y_var = tk.StringVar(value=f"{settings['offset_y']:.1f}")

    tk.Label(pc_frame, text="フォント").grid(row=0, column=0, sticky="w")
    combo_font = ttk.Combobox(pc_frame, textvariable=font_var, values=font_names,
                              state="readonly", width=24)
    combo_font.grid(row=0, column=1, columnspan=4, sticky="w", padx=(10, 0), pady=2)

    tk.Label(pc_frame, text="敬称").grid(row=1, column=0, sticky="w")
    combo_honorific = ttk.Combobox(pc_frame, textvariable=honorific_var, values=POSTCARD_HONORIFICS,
                                   state="readonly", width=8)
    combo_honorific.grid(row=1, column=1, columnspan=4, sticky="w", padx=(10, 0), pady=2)

    chk_kanji = tk.Checkbutton(pc_frame, text="住所の数字を漢数字にする（例：1-2-3 → 一ー二ー三）",
                               variable=kanji_var)
    chk_kanji.grid(row=2, column=0, columnspan=5, sticky="w")

    tk.Label(pc_frame, text="位置調整").grid(row=3, column=0, sticky="w")
    lim = POSTCARD_OFFSET_LIMIT
    tk.Label(pc_frame, text="左右").grid(row=3, column=1, sticky="w", padx=(10, 2))
    spin_x = tk.Spinbox(pc_frame, textvariable=offset_x_var, from_=-lim, to=lim,
                        increment=0.1, format="%.1f", width=6, justify="right")
    spin_x.grid(row=3, column=2, sticky="w")
    tk.Label(pc_frame, text="mm　上下").grid(row=3, column=3, sticky="w", padx=(2, 2))
    spin_y = tk.Spinbox(pc_frame, textvariable=offset_y_var, from_=-lim, to=lim,
                        increment=0.1, format="%.1f", width=6, justify="right")
    spin_y.grid(row=3, column=4, sticky="w")
    tk.Label(pc_frame, text="mm").grid(row=3, column=5, sticky="w", padx=(2, 0))
    tk.Label(pc_frame, text="（＋で右・下へ、－で左・上へ移動。0.1mm単位）",
             fg="#555555").grid(row=4, column=0, columnspan=6, sticky="w")

    # 選んでいない印刷の種類の設定は無効（灰色）にする
    def update_kind_state():
        is_postcard = kind_var.get() == "postcard"
        combo_state = "readonly" if is_postcard else "disabled"
        state = "normal" if is_postcard else "disabled"
        combo_font.config(state=combo_state)
        combo_honorific.config(state=combo_state)
        chk_kanji.config(state=state)
        spin_x.config(state=state)
        spin_y.config(state=state)
        for rb in list_radios:
            rb.config(state="disabled" if is_postcard else "normal")

    update_kind_state()

    # 位置調整の入力値を数値にする（範囲外・数値以外は None）
    def get_offset(var, label):
        try:
            value = float(var.get().strip())
        except ValueError:
            value = None
        if value is None or abs(value) > lim:
            messagebox.showerror("エラー", f"位置調整（{label}）は -{lim:.1f} 〜 {lim:.1f} の数値で入力してください",
                                 parent=dlg)
            return None
        return round(value, 1)

    # ---- 出力方法 ----
    output_frame = tk.LabelFrame(body, text="出力方法", padx=10, pady=5)
    output_frame.pack(fill="x", pady=(0, 8))
    tk.Radiobutton(output_frame, text="PDF ファイルに保存",
                   variable=output_var, value="pdf").grid(row=0, column=0, sticky="w")
    tk.Radiobutton(output_frame, text="プリンターで印刷",
                   variable=output_var, value="printer").grid(row=0, column=1, sticky="w", padx=(20, 0))
    tk.Checkbutton(output_frame, text="出力前にプレビューを表示する",
                   variable=preview_var).grid(row=1, column=0, columnspan=2, sticky="w")

    # ---- 選択内容から対象の会員データを取り出す（入力エラー時はNone） ----
    def get_target_rows():
        target = target_var.get()
        if target == "all":
            return list(data)
        if target == "range":
            id_from = combo_from.get().strip()
            id_to   = combo_to.get().strip()
            if not (id_from.isdigit() and id_to.isdigit()):
                messagebox.showerror("エラー", "IDの範囲は数値で入力してください", parent=dlg)
                return None
            id_from, id_to = int(id_from), int(id_to)
            if id_from > id_to:
                messagebox.showerror("エラー", "開始IDが終了IDより大きくなっています", parent=dlg)
                return None
            return [row for row in data if id_from <= row[0] <= id_to]
        # 対象者を選ぶ
        return [data[i] for i in member_list.curselection()]

    # ---- 実行 ----
    def on_execute(event=None):
        rows = get_target_rows()
        if rows is None:
            return
        if not rows:
            messagebox.showinfo("情報", "対象の会員がいません", parent=dlg)
            return

        kind = kind_var.get()
        output = output_var.get()

        offset_x = get_offset(offset_x_var, "左右")
        if offset_x is None:
            return
        offset_y = get_offset(offset_y_var, "上下")
        if offset_y is None:
            return
        options = {
            "font": font_var.get(),
            "honorific": honorific_var.get(),
            "kanji_number": kanji_var.get(),
            "offset_x": offset_x,
            "offset_y": offset_y,
            "list_orientation": orientation_var.get(),
            "list_font": list_font_var.get(),
        }

        # 今回の設定を保存し、次回の選択画面で同じ設定から始める
        save_print_settings(dict(options, kind=kind, output=output, preview=preview_var.get()))

        # 葉書：郵便番号（7桁）か住所がない会員は印刷できないので、事前に知らせて確認する
        if kind == "postcard":
            rows, skipped = split_printable_postcards(rows)
            if skipped:
                ids = "、".join(str(r[0]) for r in skipped[:20])
                if len(skipped) > 20:
                    ids += " ほか"
                if not rows:
                    messagebox.showerror(
                        "エラー", "郵便番号（7桁）または住所がないため、印刷できる会員がいません。\n"
                                  f"ID：{ids}", parent=dlg)
                    return
                if not messagebox.askokcancel(
                        "確認", f"{len(skipped)}名は郵便番号（7桁）または住所がないため印刷しません。\n"
                                f"ID：{ids}\n\n残りの{len(rows)}名を印刷しますか？", parent=dlg):
                    return

        # プレビューあり：選択画面を閉じてプレビュー画面へ
        if preview_var.get():
            dlg.destroy()
            show_print_preview(root, rows, output, kind, options)
            return

        # プレビューなし：PDFを生成してそのまま保存／印刷する
        temp_path = create_temp_pdf(rows, kind, options=options)
        if temp_path is None:
            return
        if output == "pdf":
            dst_path = ask_save_path(dlg, kind)
            if not dst_path:
                return          # 保存先の選択をキャンセルしたときは選択画面に戻る
            if copy_pdf(temp_path, dst_path):
                dlg.destroy()
        else:
            if kind == "postcard" and not confirm_postcard_print(dlg):
                return
            if print_pdf(temp_path):
                dlg.destroy()

    # ---- 実行 / キャンセル ボタン ----
    btn_frame = tk.Frame(body)
    btn_frame.pack(pady=(4, 0))
    tk.Button(btn_frame, text="実行", width=12, default="active",
              command=on_execute).pack(side="left", padx=5)
    tk.Button(btn_frame, text="キャンセル", width=12,
              command=dlg.destroy).pack(side="left", padx=5)

    dlg.bind("<Return>", on_execute)                 # Enterキーで実行
    dlg.bind("<Escape>", lambda e: dlg.destroy())    # Escキーでキャンセル

# -------------------------------
# プレビュー画面表示
# （拡大・縮小機能、ウインドウリサイズ対応を含む）
# output: 選択画面で選んだ出力方法（"pdf" / "printer"）。そのボタンを強調表示する
# -------------------------------
def show_print_preview(root, data, output="pdf", kind="list", options=None):
    if not data:
        messagebox.showinfo("情報", "出力する会員データがありません")
        return

    # 実際にPDFを生成し、そのページをそのまま画像化して表示する。
    # こうすることでプレビューとPDF出力の見た目を完全に一致させる。
    # 葉書は、表示用に確認用の枠を描いたPDFと、印刷・保存用の枠なしのPDFを別に作る。
    temp_path = create_temp_pdf(data, kind, options=options)
    if temp_path is None:
        return
    view_path = temp_path
    if kind == "postcard":
        view_path = create_temp_pdf(data, kind, preview=True, options=options)
        if view_path is None:
            return

    try:
        pdf_doc = fitz.open(view_path)
    except Exception as e:
        messagebox.showerror("エラー", f"PDFの読み込みに失敗しました。\n{e}")
        return

    total_pages = pdf_doc.page_count

    # ---- 拡大・縮小機能の状態 ----
    BASE_ZOOM = 1.0                       # 100%相当の基準倍率（PDFポイントサイズと等倍）
    ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 0.5, 3.0, 0.25
    state = {
        "page": 0,
        "photo": None,
        # 現在の表示倍率（葉書は小さいため150%で表示を始める）
        "zoom": 1.5 if kind == "postcard" else BASE_ZOOM,
        "fit_mode": False,   # 「幅に合わせる」モードのON/OFF
    }
    resize_state = {"after_id": None}     # ウインドウリサイズのデバウンス用

    # ---- ウインドウ構築（拡大・縮小対応のためサイズ変更可能にする） ----
    win = tk.Toplevel(root)
    win.title("印刷プレビュー")
    win.transient(root)
    win.grab_set()
    win.geometry("650x800")       # 初期サイズ
    win.minsize(420, 420)         # 操作ボタン等が隠れない最小サイズ
    win.resizable(True, True)

    # ---- ① ズームコントロール ----
    zoom_frame = tk.Frame(win)
    zoom_frame.pack(pady=(10, 0))

    btn_zoom_out = tk.Button(zoom_frame, text="－", width=4)
    zoom_label = tk.Label(zoom_frame, text="100%", width=6, anchor="center")
    btn_zoom_in = tk.Button(zoom_frame, text="＋", width=4)
    btn_zoom_reset = tk.Button(zoom_frame, text="等倍")
    btn_zoom_fit = tk.Button(zoom_frame, text="幅に合わせる")

    btn_zoom_out.pack(side="left", padx=3)
    zoom_label.pack(side="left", padx=5)
    btn_zoom_in.pack(side="left", padx=3)
    btn_zoom_reset.pack(side="left", padx=10)
    btn_zoom_fit.pack(side="left", padx=3)

    # 葉書：確認用の枠は印刷・保存されないことを表示する
    if kind == "postcard":
        tk.Label(win, text="※ 赤い郵便番号枠と灰色の外枠は確認用です（印刷・保存はされません）",
                 fg="#a00000").pack(pady=(5, 0))

    # ---- ページ送り ----
    nav_frame = tk.Frame(win)
    nav_frame.pack(pady=(5, 0))

    page_label = tk.Label(nav_frame, text="")
    btn_prev = tk.Button(nav_frame, text="◀ 前へ")
    btn_next = tk.Button(nav_frame, text="次へ ▶")

    # ---- ② プレビュー表示領域（縦横スクロール対応・ウインドウに追従） ----
    canvas_frame = tk.Frame(win, padx=10, pady=10)
    canvas_frame.pack(fill="both", expand=True)

    v_scroll = tk.Scrollbar(canvas_frame, orient="vertical")
    h_scroll = tk.Scrollbar(canvas_frame, orient="horizontal")
    canvas = tk.Canvas(canvas_frame, bg="#d9d9d9", highlightthickness=0,
                        yscrollcommand=v_scroll.set,
                        xscrollcommand=h_scroll.set)
    v_scroll.config(command=canvas.yview)
    h_scroll.config(command=canvas.xview)

    canvas.grid(row=0, column=0, sticky="nsew")
    v_scroll.grid(row=0, column=1, sticky="ns")
    h_scroll.grid(row=1, column=0, sticky="ew")

    canvas_frame.rowconfigure(0, weight=1)
    canvas_frame.columnconfigure(0, weight=1)

    def render_page():
        page_no = state["page"]
        page = pdf_doc[page_no]
        page_rect = page.rect  # PDFページの元サイズ（ポイント単位）

        # ---- フィットモード時は表示領域の幅から倍率を逆算する ----
        if state["fit_mode"]:
            viewport_w = canvas.winfo_width()
            if viewport_w > 1:
                state["zoom"] = max(ZOOM_MIN, min(ZOOM_MAX, viewport_w / page_rect.width))

        zoom = state["zoom"]
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))

        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        photo = ImageTk.PhotoImage(img)
        state["photo"] = photo  # ガベージコレクトされないよう参照を保持

        canvas.delete("all")
        canvas.create_image(0, 0, anchor="nw", image=photo)
        canvas.config(scrollregion=(0, 0, pix.width, pix.height))

        zoom_label.config(text=f"{round(zoom * 100)}%")
        page_label.config(text=f"{page_no + 1} / {total_pages} ページ")
        btn_prev.config(state="normal" if page_no > 0 else "disabled")
        btn_next.config(state="normal" if page_no < total_pages - 1 else "disabled")
        btn_zoom_out.config(state="normal" if zoom > ZOOM_MIN else "disabled")
        btn_zoom_in.config(state="normal" if zoom < ZOOM_MAX else "disabled")

    def apply_zoom(new_zoom):
        # 倍率変更の前後でスクロール位置（表示比率）を可能な範囲で維持する
        x_ratio = canvas.xview()[0]
        y_ratio = canvas.yview()[0]

        state["zoom"] = max(ZOOM_MIN, min(ZOOM_MAX, new_zoom))
        state["fit_mode"] = False
        render_page()

        canvas.xview_moveto(x_ratio)
        canvas.yview_moveto(y_ratio)

    def zoom_in():
        apply_zoom(state["zoom"] + ZOOM_STEP)

    def zoom_out():
        apply_zoom(state["zoom"] - ZOOM_STEP)

    def zoom_reset():
        apply_zoom(BASE_ZOOM)

    def zoom_fit():
        state["fit_mode"] = True
        render_page()

    btn_zoom_in.config(command=zoom_in)
    btn_zoom_out.config(command=zoom_out)
    btn_zoom_reset.config(command=zoom_reset)
    btn_zoom_fit.config(command=zoom_fit)

    def go_prev():
        # ページを送っても現在の倍率設定は保持する
        if state["page"] > 0:
            state["page"] -= 1
            render_page()

    def go_next():
        if state["page"] < total_pages - 1:
            state["page"] += 1
            render_page()

    btn_prev.config(command=go_prev)
    btn_next.config(command=go_next)

    if total_pages > 1:
        btn_prev.pack(side="left", padx=5)
        page_label.pack(side="left", padx=10)
        btn_next.pack(side="left", padx=5)

    # ---- ③ ウインドウリサイズへの追従（デバウンス処理付き） ----
    def cancel_pending_resize():
        if resize_state["after_id"] is not None:
            win.after_cancel(resize_state["after_id"])
            resize_state["after_id"] = None

    def on_window_resize(event):
        # ウインドウ本体のサイズ変更時のみ処理する（子ウィジェットのConfigureは無視）
        if event.widget is not win:
            return
        cancel_pending_resize()
        resize_state["after_id"] = win.after(150, render_page)

    win.bind("<Configure>", on_window_resize)

    # ---- マウスホイールの操作 ----
    #   ホイール　　　　：縦スクロール（ページの末尾・先頭でさらに回すと次・前のページへ）
    #   Shift＋ホイール：横スクロール
    #   Ctrl＋ホイール ：拡大・縮小
    def on_mouse_wheel(event):
        # Windows では1目盛りで delta が 120（上へ回すと正、下へ回すと負）
        steps = -int(event.delta / 120)
        if steps == 0:
            return

        if event.state & 0x0004:            # Ctrl キーが押されている
            if steps < 0:
                zoom_in()                   # 上へ回すと拡大
            else:
                zoom_out()                  # 下へ回すと縮小
            return

        if event.state & 0x0001:            # Shift キーが押されている
            canvas.xview_scroll(steps * 3, "units")
            return

        top, bottom = canvas.yview()        # 今見えている範囲（0.0＝先頭、1.0＝末尾）
        if steps > 0 and bottom >= 1.0 and state["page"] < total_pages - 1:
            go_next()                       # 末尾でさらに下へ回したら次のページの先頭へ
            canvas.yview_moveto(0.0)
        elif steps < 0 and top <= 0.0 and state["page"] > 0:
            go_prev()                       # 先頭でさらに上へ回したら前のページの末尾へ
            canvas.yview_moveto(1.0)
        else:
            canvas.yview_scroll(steps * 3, "units")

    win.bind("<MouseWheel>", on_mouse_wheel)

    # ---- 印刷 / 保存 / 中止 ボタン ----
    action_frame = tk.Frame(win, pady=10)
    action_frame.pack()

    def on_print_to_printer():
        if kind == "postcard" and not confirm_postcard_print(win):
            return          # キャンセル時はプレビューに戻る
        cancel_pending_resize()
        pdf_doc.close()  # ファイルロック解除
        if print_pdf(temp_path):
            win.destroy()

    def on_save_pdf():
        filepath = ask_save_path(win, kind)
        if not filepath:
            return
        cancel_pending_resize()
        pdf_doc.close()  # ファイルロック解除
        if copy_pdf(temp_path, filepath):
            win.destroy()

    def on_cancel():
        cancel_pending_resize()
        pdf_doc.close()
        win.destroy()

    btn_act_print = tk.Button(action_frame, text="プリンターで印刷", width=16,
                              command=on_print_to_printer)
    btn_act_save  = tk.Button(action_frame, text="PDFファイルに保存", width=16,
                              command=on_save_pdf)
    btn_act_print.grid(row=0, column=0, padx=5)
    btn_act_save.grid(row=0, column=1, padx=5)
    tk.Button(action_frame, text="中止", width=16,
              command=on_cancel).grid(row=0, column=2, padx=5)

    # 選択画面で選んだ出力方法のボタンを太字・既定ボタンにして目立たせ、Enterキーで実行できるようにする
    preferred = btn_act_save if output == "pdf" else btn_act_print
    base_font = tkfont.nametofont("TkDefaultFont").actual()
    preferred.config(default="active", font=(base_font["family"], base_font["size"], "bold"))
    win.bind("<Return>", lambda e: preferred.invoke())
    win.bind("<Escape>", lambda e: on_cancel())

    win.protocol("WM_DELETE_WINDOW", on_cancel)

    render_page()
    preferred.focus_set()
