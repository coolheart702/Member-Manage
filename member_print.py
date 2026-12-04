# -*- coding: utf-8 -*-
"""
会員管理システムの印刷処理（プレビュー → プリンター印刷 / PDF保存 / 中止）

member_print_preview_zoom.py から印刷部分を分離したもの。
本体からは show_print_preview(親ウィンドウ, 会員データ) を呼び出す。
このファイルから本体（member_print_preview_zoom.py）を import しないこと。
"""

import tkinter as tk
from tkinter import messagebox, filedialog

import os
import shutil
import tempfile
import fitz  # PyMuPDF: PDFページをプレビュー画像として描画するために使用
from PIL import Image, ImageTk
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table
from reportlab.lib import colors, pagesizes
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase import pdfmetrics


# 会員一覧の見出しと列幅（用紙の左右にはみ出さないよう明示的に指定する）
# 氏名・カナ・住所の幅を広げてあり、氏名・カナは折り返しをしない（住所のみ折り返す）
PRINT_HEADERS = ["ID","氏名","カナ","〒番号","住所","電話番号","性別","生年月日"]
PRINT_COL_WIDTHS = [14*mm, 36*mm, 52*mm, 20*mm, 86*mm, 28*mm, 12*mm, 22*mm]
PRINT_ADDRESS_COL = 4  # PRINT_HEADERSにおける「住所」列のインデックス

# -------------------------------
# PDFファイル生成（プレビュー後の「印刷」「保存」共通処理）
# -------------------------------
def generate_pdf(filepath, data):
    # 列数が多く住所など長い項目もあるため、横向き(landscape)のA4を使用し、
    # 各列の幅を明示的に指定することで用紙の左右からはみ出さないようにする。
    # 住所のみ列幅に収まるよう自動的に折り返して表示し、氏名・カナは折り返しをしない。
    page_size = pagesizes.landscape(pagesizes.A4)
    doc = SimpleDocTemplate(filepath, pagesize=page_size,
                             leftMargin=15*mm, rightMargin=10*mm,
                             topMargin=15*mm, bottomMargin=10*mm)

    pdfmetrics.registerFont(UnicodeCIDFont("HeiseiMin-W3"))
    title_style   = ParagraphStyle(name="Title",   fontName="HeiseiMin-W3", fontSize=12)
    address_style = ParagraphStyle(name="Address", fontName="HeiseiMin-W3", fontSize=9, leading=11)

    def to_cell(col_index, value):
        text = "" if value is None else str(value)
        if col_index == PRINT_ADDRESS_COL:
            return Paragraph(text, address_style)  # 住所のみ折り返しを許可する
        return text  # 氏名・カナ等は折り返しをしないプレーン文字列のまま表示する

    body_rows = [[to_cell(i, v) for i, v in enumerate(row)] for row in data]

    elements = [Paragraph("会員一覧", title_style), Spacer(1, 10)]
    table = Table([PRINT_HEADERS] + body_rows, colWidths=PRINT_COL_WIDTHS, repeatRows=1)
    table.setStyle([
        ("GRID",(0,0),(-1,-1),0.5,colors.black),
        ("FONTNAME",(0,0),(-1,-1),"HeiseiMin-W3"),
        ("FONTSIZE",(0,0),(-1,-1),9),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ])
    elements.append(table)
    doc.build(elements)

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
# 印刷ボタン押下時：プレビュー画面表示
# （拡大・縮小機能、ウインドウリサイズ対応を含む）
# -------------------------------
def show_print_preview(root, data):
    if not data:
        messagebox.showinfo("情報", "出力する会員データがありません")
        return

    # 実際にPDFを生成し、そのページをそのまま画像化して表示する。
    # こうすることでプレビューとPDF出力の見た目を完全に一致させる。
    temp_path = os.path.join(tempfile.gettempdir(), "member_list_preview.pdf")
    try:
        generate_pdf(temp_path, data)
    except Exception as e:
        messagebox.showerror("エラー", f"PDF生成に失敗しました。\n{e}")
        return

    try:
        pdf_doc = fitz.open(temp_path)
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
        "zoom": BASE_ZOOM,   # 現在の表示倍率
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

    # ---- 印刷 / 保存 / 中止 ボタン ----
    action_frame = tk.Frame(win, pady=10)
    action_frame.pack()

    def on_print_to_printer():
        cancel_pending_resize()
        pdf_doc.close()  # ファイルロック解除
        if send_to_printer(temp_path):
            messagebox.showinfo("完了", "プリンターへ送信しました")
            win.destroy()

    def on_save_pdf():
        filepath = filedialog.asksaveasfilename(
            parent=win,
            title="PDFファイルに保存",
            defaultextension=".pdf",
            initialfile="member_list.pdf",
            filetypes=[("PDF ファイル", "*.pdf")])
        if not filepath:
            return
        cancel_pending_resize()
        pdf_doc.close()  # ファイルロック解除
        try:
            shutil.copyfile(temp_path, filepath)
        except Exception as e:
            messagebox.showerror("エラー", f"PDF保存に失敗しました。\n{e}")
            return
        messagebox.showinfo("完了", f"PDFを保存しました\n{filepath}")
        win.destroy()

    def on_cancel():
        cancel_pending_resize()
        pdf_doc.close()
        win.destroy()

    tk.Button(action_frame, text="プリンターで印刷", width=16,
              command=on_print_to_printer).grid(row=0, column=0, padx=5)
    tk.Button(action_frame, text="PDFファイルに保存", width=16,
              command=on_save_pdf).grid(row=0, column=1, padx=5)
    tk.Button(action_frame, text="中止", width=16,
              command=on_cancel).grid(row=0, column=2, padx=5)

    win.protocol("WM_DELETE_WINDOW", on_cancel)

    render_page()
