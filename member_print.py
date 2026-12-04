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
# 一時フォルダにPDFを生成（プレビュー・直接出力の共通処理）
# 成功時はPDFのパス、失敗時はNoneを返す
# -------------------------------
def create_temp_pdf(data):
    temp_path = os.path.join(tempfile.gettempdir(), "member_list_preview.pdf")
    try:
        generate_pdf(temp_path, data)
    except Exception as e:
        messagebox.showerror("エラー", f"PDF生成に失敗しました。\n{e}")
        return None
    return temp_path

# -------------------------------
# PDFの保存先を選択（キャンセル時は空文字を返す）
# -------------------------------
def ask_save_path(parent):
    return filedialog.asksaveasfilename(
        parent=parent,
        title="PDFファイルに保存",
        defaultextension=".pdf",
        initialfile="member_list.pdf",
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

    kind_var    = tk.StringVar(value="list")    # 印刷の種類 list:会員一覧 / postcard:宛名葉書
    target_var  = tk.StringVar(value="all")     # 対象 all:全員 / range:IDの範囲 / select:対象者を選ぶ
    output_var  = tk.StringVar(value="pdf")     # 出力方法 pdf:PDF保存 / printer:プリンター印刷
    preview_var = tk.BooleanVar(value=True)     # 出力前にプレビューを表示するか

    body = tk.Frame(dlg, padx=12, pady=10)
    body.pack(fill="both", expand=True)

    # ---- 印刷の種類 ----
    kind_frame = tk.LabelFrame(body, text="印刷の種類", padx=10, pady=5)
    kind_frame.pack(fill="x", pady=(0, 8))
    tk.Radiobutton(kind_frame, text="会員一覧（A4横）",
                   variable=kind_var, value="list").pack(side="left")
    # 宛名葉書は次の段階で作成するため、現時点では選択できないようにしておく
    tk.Radiobutton(kind_frame, text="宛名葉書（縦書き）※準備中",
                   variable=kind_var, value="postcard",
                   state="disabled").pack(side="left", padx=(20, 0))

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

        output = output_var.get()

        # プレビューあり：選択画面を閉じてプレビュー画面へ
        if preview_var.get():
            dlg.destroy()
            show_print_preview(root, rows, output)
            return

        # プレビューなし：PDFを生成してそのまま保存／印刷する
        temp_path = create_temp_pdf(rows)
        if temp_path is None:
            return
        if output == "pdf":
            dst_path = ask_save_path(dlg)
            if not dst_path:
                return          # 保存先の選択をキャンセルしたときは選択画面に戻る
            if copy_pdf(temp_path, dst_path):
                dlg.destroy()
        else:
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
def show_print_preview(root, data, output="pdf"):
    if not data:
        messagebox.showinfo("情報", "出力する会員データがありません")
        return

    # 実際にPDFを生成し、そのページをそのまま画像化して表示する。
    # こうすることでプレビューとPDF出力の見た目を完全に一致させる。
    temp_path = create_temp_pdf(data)
    if temp_path is None:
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
        if print_pdf(temp_path):
            win.destroy()

    def on_save_pdf():
        filepath = ask_save_path(win)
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
