# -*- coding: utf-8 -*-
"""
tkinter + SQLite3 会員管理システム 印刷プレビュー（拡大縮小対応）版
member_print_preview.py をベースに、仕様書_プレビュー拡大縮小機能.md に基づき、
印刷プレビュー画面へ以下2機能を追加したもの。
  ① イメージ（PDFページ）の拡大・縮小機能
  ② プレビューウインドウ自体の拡大・縮小（リサイズ）機能
"""

import tkinter as tk
from tkinter import ttk, messagebox
from tkinter import font

import sqlite3
import datetime
import unicodedata

import member_print    # 印刷処理（プレビュー・プリンター印刷・PDF保存）
import zipcode_lookup  # 郵便番号から住所を検索

#-------------------------------------------------------------------
# 広域変数の設定
#-------------------------------------------------------------------
db_path = "./member.db"
DB_NAME = db_path

# 画面の標題（タイトルバーと画面上段の標題に共通で使う）
APP_TITLE = "会員登録保守"

#DB利用可否の状態
is_closing = False

# -------------------------------
# DB初期化
# -------------------------------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    conn.execute("PRAGMA foreign_keys=ON")

# GENDERテーブル
    cur.execute("""
    CREATE TABLE IF NOT EXISTS GENDER(
        GENDER_ID INTEGER PRIMARY KEY,
        GENDER_LBL TEXT
    )""")

# MEMBERテーブル
    cur.execute("""
    CREATE TABLE IF NOT EXISTS MEMBER(
        ID INTEGER PRIMARY KEY,
        NAME TEXT NOT NULL,
        KANA TEXT NOT NULL,
        ZIPCODE TEXT,
        ADDRESS TEXT,
        PHONE TEXT,
        GENDER_ID INTEGER,
        BIRTHDAY TEXT,
        FOREIGN KEY(GENDER_ID) REFERENCES GENDER(GENDER_ID)
    )""")

# 性別マスタ初期データ
    cur.execute("SELECT COUNT(*) FROM GENDER")
    if cur.fetchone()[0] == 0:
        cur.executemany("INSERT INTO GENDER VALUES (?,?)", [(1,"男性"),(2,"女性"),(9,"その他")])

    conn.commit()
#    conn.close()

# -------------------------------
# DB接続
# -------------------------------
def get_conn():
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

# --------------------------------
# 次フィールドへフォーカス移動
# --------------------------------
def focus_next(event):
    event.widget.tk_focusNext().focus()
    return "break"

# --------------------------------
# 前フィールドへフォーカス移動
# --------------------------------
def focus_prev(event):
    event.widget.tk_focusPrev().focus()
    return "break"

# --------------------------------
# コンボボックスの値を選択状態にする
# --------------------------------
def select_all_combobox(event):
    event.widget.selection_range(0, tk.END)

# --------------------------------
# IDフィールドへフォーカス移動
# --------------------------------
def focus_to_id(event):
    combo_id.focus_set()
    combo_id.selection_range(0, tk.END)
    return "break"

# --------------------------------
# IDフィールドからフォーカス移動
# --------------------------------
def id_enter_and_next(event):
    on_id_enter()
    focus_next(event)

# --------------------------------
# IDフィールド選択時にフォーカス移動
# --------------------------------
def id_selected_and_next(event):
    on_id_selected(event)
    focus_next(event)

# -------------------------------
# 既存ID取得
# -------------------------------
# MEMBERテーブル全レコードの登録済IDを取得
def load_ids():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT ID, NAME FROM MEMBER ORDER BY ID")
    rows = []
    for r in cur.fetchall():
        # 8桁右寄せ固定幅15桁
        rows.append(f"{int(r[0]):>15}  {r[1]}")
    return rows

# -------------------------------
# ID数値取得
# -------------------------------
def extract_id(text):
    parts = text.split() if text else []
    if not parts:
        return ""
    part = parts[0]
    if part.isdigit():
        return str(int(part))   # "05" → "5"、"007" → "7"（先頭の0を除く）
    return part

# -------------------------------
# ID状態監視
# -------------------------------
def check_id_state(event=None):
    # Enter・Tabキーを離しただけの場合は、IDが変わっていないので何もしない
    if event is not None and event.keysym in ("Return", "KP_Enter", "Tab", "Shift_L", "Shift_R"):
        return

    # 選択したIDの行を取得
    selected_text = combo_id.get()

    # IDのみを取り出す
    id_part = extract_id(selected_text)

    id_list = [extract_id(x) for x in existing_ids]

    if id_part in id_list:
        # 既存ID
        btn_insert.config(state="disabled")
        btn_update.config(state="normal")
        btn_delete.config(state="normal")
    else:
        # 新規ID
        btn_insert.config(state="normal")
        btn_update.config(state="disabled")
        btn_delete.config(state="disabled")
        clear_form_fields()

# -------------------------------
# ID 入力時
# -------------------------------
def on_id_enter(event=None):
    global is_closing

    if is_closing:
        return

    value = extract_id(combo_id.get())

    # 数値でなければ何もしない
    if not value.isdigit():
        return

    id_val = int(value)

    conn = get_conn()
    cur = conn.cursor()

    # DBに存在するか確認
    cur.execute("SELECT COUNT(*) FROM MEMBER WHERE ID=?", (id_val,))
    count = cur.fetchone()[0]

    conn.close()

    if count == 0:
        # 存在しなければ何もしない
        return
    
    combo_id.set(f"{id_val:>15}")   # 表示を「先頭0なし・15桁右寄せ」に揃える
    
    # 存在すればレコード読込
    load_record(id_val)

# -------------------------------
# ID 選択時
# -------------------------------
def on_id_selected(event=None):
    global conn, cur
    selected_text = combo_id.get()
    id_part = extract_id(selected_text)

    if not id_part.isdigit():
        return

    # 表示を右寄せ固定
    combo_id.set(f"{int(id_part):>15}")
    check_id_state()    # ボタンの状態を更新(既存IDなら更新、削除ボタンを有効化)

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM MEMBER WHERE ID=?", (id_part,))
    row = cur.fetchone()
    conn.close()

    if row:
        entry_name.delete(0, tk.END)
        entry_name.insert(0, row[1])

        entry_kana.delete(0, tk.END)
        entry_kana.insert(0, row[2])

        entry_zip.delete(0, tk.END)
        entry_zip.insert(0, row[3])

        entry_address.delete(0, tk.END)
        entry_address.insert(0, row[4])

        entry_phone.delete(0, tk.END)
        entry_phone.insert(0, row[5])

        entry_birthday.delete(0, tk.END)
        entry_birthday.insert(0, row[7])

        # ---- 性別反映 ----
        gender_id = str(row[6]) if row[6] else ""
        combo_gender.set(f"{int(gender_id):>2}" if gender_id else "")

        for g in gender_data:
            if str(g[0]) == gender_id:
                label_gender_name.config(text=g[1])
                break

# -------------------------------
# 郵便番号の整形
# -------------------------------
def normalize_zip(text):
    """郵便番号を NNN-NNNN の形に整える。7桁の数字にならないときはそのまま返す"""
    digits = "".join(ch for ch in unicodedata.normalize("NFKC", text) if ch.isdigit())
    if len(digits) == 7:
        return f"{digits[:3]}-{digits[3:]}"
    return text.strip()

# -------------------------------
# 郵便番号から住所を検索
# -------------------------------
zip_notice_shown = False    # 「郵便番号データがない」の案内を表示したか（1回だけ表示する）

def choose_address(candidates):
    """住所の候補が複数あるときに選択画面を出す。選んだ住所を返す（キャンセル時は None）"""
    dlg = tk.Toplevel(root)
    dlg.title("住所の選択")
    dlg.transient(root)
    dlg.resizable(False, False)

    tk.Label(dlg, text="この郵便番号には複数の住所があります。選んでください。",
             anchor="w").pack(fill="x", padx=10, pady=(10, 4))

    list_frame = tk.Frame(dlg)
    list_frame.pack(fill="both", expand=True, padx=10)
    width = max(40, max(len(a) for a in candidates) * 2 + 2)   # 全角1文字を2として幅を決める
    listbox = tk.Listbox(list_frame, width=min(width, 80),
                         height=min(len(candidates), 12), exportselection=False)
    listbox.pack(side="left", fill="both", expand=True)
    if len(candidates) > 12:
        scroll = tk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
        scroll.pack(side="right", fill="y")
        listbox.config(yscrollcommand=scroll.set)
    for address in candidates:
        listbox.insert(tk.END, address)
    listbox.selection_set(0)
    listbox.activate(0)

    result = {"address": None}

    def on_ok(event=None):
        selected = listbox.curselection()
        if selected:
            result["address"] = listbox.get(selected[0])
        dlg.destroy()

    btn_area = tk.Frame(dlg, pady=10)
    btn_area.pack()
    btn_ok = tk.Button(btn_area, text="OK", width=10, command=on_ok)
    btn_cancel = tk.Button(btn_area, text="キャンセル", width=10, command=dlg.destroy)
    btn_ok.pack(side="left", padx=5)
    btn_cancel.pack(side="left", padx=5)

    listbox.bind("<Return>", on_ok)                  # Enterキーで決定
    listbox.bind("<Double-Button-1>", on_ok)         # ダブルクリックで決定
    for b in (btn_ok, btn_cancel):
        b.bind("<Return>", lambda e: e.widget.invoke())
    dlg.bind("<Escape>", lambda e: dlg.destroy())    # Escキーでキャンセル

    # 本体画面の中央に表示する
    dlg.update_idletasks()
    x = root.winfo_rootx() + (root.winfo_width() - dlg.winfo_width()) // 2
    y = root.winfo_rooty() + (root.winfo_height() - dlg.winfo_height()) // 2
    dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    dlg.grab_set()
    listbox.focus_set()
    dlg.wait_window()
    return result["address"]

def lookup_zip_address():
    """郵便番号の欄を整え、郵便番号データから住所を探して住所の欄に入れる"""
    global zip_notice_shown

    zip_text = entry_zip.get().strip()
    if not zip_text:
        return

    # 郵便番号の欄を NNN-NNNN の形に整える
    zip_text = normalize_zip(zip_text)
    entry_zip.delete(0, tk.END)
    entry_zip.insert(0, zip_text)

    try:
        candidates = zipcode_lookup.lookup_address(zip_text)
    except sqlite3.Error as e:
        messagebox.showerror("エラー", f"郵便番号データを読み込めませんでした。\n{e}")
        return

    # 郵便番号データがない：最初の1回だけ案内する
    if candidates is None:
        if not zip_notice_shown:
            zip_notice_shown = True
            messagebox.showinfo(
                "郵便番号データがありません",
                "郵便番号データ（zipcode.db）がないため、住所の検索はできません。\n"
                "zipcode_update.bat を実行すると使えるようになります。")
        return

    # 見つからない：何もしない
    if not candidates:
        return

    # 住所の欄がすでに検索結果の住所で始まっているとき（番地まで入力済みなど）は何もしない
    current = entry_address.get().strip()
    if any(current.startswith(a) for a in candidates):
        return

    # 1件ならそのまま、複数なら選択画面で選ぶ
    address = candidates[0] if len(candidates) == 1 else choose_address(candidates)
    if not address:
        return

    # 住所の欄に別の内容が入っているときは、置き換えてよいか確認する
    if current and not messagebox.askyesno(
            "住所の確認",
            f"住所を検索結果に置き換えますか。\n\n現在の住所：{current}\n検索結果　：{address}"):
        return

    entry_address.delete(0, tk.END)
    entry_address.insert(0, address)

def zip_lookup_and_next(event):
    """郵便番号の欄で Enter・Tab：住所を検索してから次の欄（住所）へ移り、カーソルを末尾に置く"""
    lookup_zip_address()
    entry_address.focus_set()
    entry_address.icursor(tk.END)
    return "break"

# -------------------------------
# 性別選択時
# -------------------------------
def on_gender_selected(event=None):
    selected_text = combo_gender.get()

    # GENDER_ID抽出
    gender_id = extract_id(selected_text)

    # 性別コードが数値以下ならば何もしない
    if not gender_id.isdigit():
        return

    # combobox表示をIDのみに変更
    combo_gender.set(f"{int(gender_id):>2}")

    # GENDER名を取得して右側に表示
    for g in gender_data:
        if str(g[0]) == gender_id:
            label_gender_name.config(text=g[1])
            break

# --------------------------------
# 性別フィールド選択時にフォーカス移動
# --------------------------------
def gender_selected_and_next(event):
    on_gender_selected(event)
    focus_next(event)

#--------------------------------
# 性別入力時
#--------------------------------
def on_gender_typed(event=None):
    text = combo_gender.get().strip()

    # 数字以外は無視
    if not text.isdigit():
        label_gender_name.config(text="")
        return

    # 右寄せ表示（2桁固定）
    combo_gender.set(f"{int(text):>2}")

    # GENDER_IDと一致する名称を探す
    for g in gender_data:
        if str(g[0]) == text:
            label_gender_name.config(text=g[1])
            return

    # 一致しない場合は空表示
    label_gender_name.config(text="")

# -------------------------------
# レコード読込
# -------------------------------
def load_record(id_value):
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("SELECT * FROM MEMBER WHERE ID=?", (id_value,))
    row = cur.fetchone()
    conn.close()
    if row:
        entry_name.delete(0, tk.END)
        entry_name.insert(0, row[1])
        entry_kana.delete(0, tk.END)
        entry_kana.insert(0, row[2])
        entry_zip.delete(0, tk.END)
        entry_zip.insert(0, row[3])
        entry_address.delete(0, tk.END)
        entry_address.insert(0, row[4])
        entry_phone.delete(0, tk.END)
        entry_phone.insert(0, row[5])
        entry_birthday.delete(0, tk.END)
        entry_birthday.insert(0, row[7])

        # ---- 性別処理 ----
        gender_id = str(row[6]) if row[6] else ""
        combo_gender.set(f"{int(gender_id):>2}" if gender_id else "")
        for g in gender_data:
            if str(g[0]) == gender_id:
                label_gender_name.config(text=g[1])
                break

#--------------------------------
# 性別テーブル読み込み
#--------------------------------
def load_genders():
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("SELECT GENDER_ID, GENDER_LBL FROM GENDER ORDER BY GENDER_ID")
    rows = cur.fetchall()

    conn.close()
    return rows

# -------------------------------
# バリデーション
# -------------------------------
def validate():
    id_part = extract_id(combo_id.get())

    if not id_part.isdigit():
        messagebox.showerror("エラー","IDは数値で入力してください")
        return False
    if not entry_name.get():
        messagebox.showerror("エラー","氏名必須")
        return False
    gender_parts = combo_gender.get().split()
    gender_id = gender_parts[0] if gender_parts else ""
    if gender_id not in [str(g[0]) for g in gender_data]:
        messagebox.showerror("エラー","性別必須（1:男性 2:女性 9:その他）")
        return False
    if entry_birthday.get():
        try:
            datetime.datetime.strptime(entry_birthday.get(), "%Y-%m-%d")
        except:
            messagebox.showerror("エラー","日付形式YYYY-MM-DD")
            return False
    # 郵便番号を NNN-NNNN の形に整えて欄に戻す（保存はこの欄の値を使う）
    zip_text = normalize_zip(entry_zip.get())
    entry_zip.delete(0, tk.END)
    entry_zip.insert(0, zip_text)
    return True

# -------------------------------
# 登録
# -------------------------------
def insert_data():
    if not validate(): return
    current_id = extract_id(combo_id.get())        # ← 追加：登録するIDを控えておく
    conn = get_conn()

    conn.execute("""
    INSERT INTO MEMBER VALUES (?,?,?,?,?,?,?,?)
    """,(extract_id(combo_id.get()),
         entry_name.get(),
         entry_kana.get(),
         entry_zip.get(),
         entry_address.get(),
         entry_phone.get(),
         extract_id(combo_gender.get()),
         entry_birthday.get()))

    conn.commit()
    conn.close()

    refresh_all(keep_id=current_id, clear_fields=True) # ID以外をクリア
#    refresh_all(keep_id=current_id)                # ← 変更：refresh_all() から変更
     
# -------------------------------
# 更新
# -------------------------------
def update_data():
    if not validate(): return
    current_id = extract_id(combo_id.get())
    conn = get_conn()

    conn.execute("""
    UPDATE MEMBER SET NAME=?,KANA=?,ZIPCODE=?,ADDRESS=?,
    PHONE=?,GENDER_ID=?,BIRTHDAY=? WHERE ID=?
    """,(entry_name.get(),
         entry_kana.get(),
         entry_zip.get(),
         entry_address.get(),
         entry_phone.get(),
         extract_id(combo_gender.get()),
         entry_birthday.get(),
         extract_id(combo_id.get())))

    conn.commit()
    conn.close()

    refresh_all(keep_id = current_id, clear_fields=True)

    # 再度選択して有効化
    combo_id.set(f"{int(current_id):>15}")

# -------------------------------
# 削除
# -------------------------------
def delete_data():
#    global conn
    id_part = extract_id(combo_id.get())

    if not extract_id(combo_id.get()).isdigit(): return

    if messagebox.askyesno("確認","削除しますか？"):
        conn = get_conn()
        conn.execute("DELETE FROM MEMBER WHERE ID=?",(extract_id(combo_id.get()),))

        conn.commit()
        conn.close()

        refresh_all()

    # まだMEMBERレコードが残っていれば先頭のIDを選択
    if existing_ids:
        combo_id.set(existing_ids[0])
        check_id_state()

# ===============================================================
# 印刷関連（印刷処理本体は member_print.py）
# ===============================================================

# -------------------------------
# 印刷対象データ取得
# -------------------------------
def fetch_member_data():
    conn = get_conn()
    cur = conn.cursor()

    sql = ("SELECT ID,NAME,KANA,ZIPCODE,ADDRESS,PHONE, GENDER_LBL, BIRTHDAY "
           "FROM MEMBER LEFT JOIN GENDER ON MEMBER.GENDER_ID = GENDER.GENDER_ID "
           "ORDER BY ID")
    cur.execute(sql)
    data = cur.fetchall()

    conn.close()
    return data

# -------------------------------
# 印刷ボタン押下時：会員データを取得して印刷選択画面を表示
# -------------------------------
def on_print():
    member_print.show_print_dialog(root, fetch_member_data())

# -------------------------------
# フォームクリア
# -------------------------------
def clear_form_fields():
    for e in [entry_name, entry_kana, entry_zip, entry_address, entry_phone, entry_birthday]:
        e.delete(0,tk.END)
    combo_gender.set("")
    label_gender_name.config(text="")

# -------------------------------
# 入力中止（全項目クリア）
# -------------------------------
def clear_all():
    combo_id.set("")                      # ID欄を空にする
    check_id_state()                      # ボタンを新規入力の状態にし、ID以外の入力欄も消去する
    combo_id.focus_set()                  # カーソルをIDに移動

# -------------------------------
# 全体更新
# -------------------------------
def refresh_all(keep_id=None, clear_fields=False):
    global existing_ids
    existing_ids = load_ids()
    combo_id["values"] = existing_ids

    if keep_id:
        combo_id.set(f"{int(keep_id):>15}")
        check_id_state()
    else:
        combo_id.set("")
        check_id_state()

    if clear_fields:
        clear_form_fields()

    combo_id.focus_set() # カーソルをIDに移動
    combo_id.selection_range(0, tk.END) #テキストを全選択

#--------------------------------
# ウインドウを閉じる時
#--------------------------------
def on_closing():
#    global conn,
    global  is_closing

    is_closing = True

    if messagebox.askokcancel("終了確認", "アプリケーションを終了しますか？"):
#        try:
#            conn.close()     # ← ここでDBクローズ
#        except:
#            pass
        root.destroy()   # ← ウインドウ破棄
    else:
        is_closing = False                    # 終了を取りやめたので元に戻す
        combo_id.focus_set()                  # カーソルをIDに移動
        combo_id.selection_range(0, tk.END)   # テキストを全選択

# ===============================
# GUI構築
# ===============================
init_db()
existing_ids = load_ids()

root = tk.Tk()
root.title(APP_TITLE)
root.geometry("700x420")
root.protocol("WM_DELETE_WINDOW", on_closing)

# ---- 標題（画面上段の中央） ----
title_label = tk.Label(root, text=APP_TITLE, font=("Yu Gothic UI", 16, "bold"))
title_label.pack(pady=(12, 0))
ttk.Separator(root, orient="horizontal").pack(fill="x", padx=20, pady=(8, 0))

frame = tk.Frame(root,padx=20,pady=15)
frame.pack(fill="x")

# ---- 左揃え統一配置 ----
labels = ["ID","氏名","カナ","郵便番号","住所","電話","性別","生年月日(西暦)"]
for i,l in enumerate(labels):
    tk.Label(frame,text=l,         anchor="w").grid(row=i,column=0,sticky="w",pady=4)
#    tk.Label(frame,text=l,width=10,anchor="w").grid(row=i,column=0,sticky="w",pady=4)

# 等幅フォント作成
mono_font = font.Font(family="MS Gothic", size=10)
style = ttk.Style()

def adjust_id_dropdown_width():
    values = combo_id["values"]
    if not values:
        return
    list_font = font.nametofont("TkDefaultFont")   # リスト部分の既定フォント
    need = max(list_font.measure(v) for v in values) + 30  # 余白・スクロールバー分
    extra = max(0, need - combo_id.winfo_width())
    style.configure("WideList.TCombobox", postoffset=(0, 0, extra, 0))

combo_id = ttk.Combobox(
    frame,
    width=15,       # comboboxのサイズ(15桁)
    font=mono_font,
    justify="right", # 右寄せの指定
    style="WideList.TCombobox",            # 2026-11-04 この行と次の行でIDの既存レコード表示幅を調整のため、追加
    postcommand=adjust_id_dropdown_width 
)
combo_id.grid(row=0,column=1,sticky="w")
combo_id["values"] = existing_ids
combo_id.bind("<KeyRelease>",check_id_state)
combo_id.bind("<FocusIn>", select_all_combobox)
combo_id.bind("<FocusOut>", on_id_enter)
combo_id.bind("<Return>", id_enter_and_next)
combo_id.bind("<Tab>", focus_next)
combo_id.bind("<<ComboboxSelected>>", lambda e: id_selected_and_next(e))

# 入力フィールド左揃え
entry_name = tk.Entry(frame,width=30); entry_name.grid(row=1,column=1,sticky="w")
entry_kana = tk.Entry(frame,width=30); entry_kana.grid(row=2,column=1,sticky="w")
entry_zip = tk.Entry(frame,width=15); entry_zip.grid(row=3,column=1,sticky="w")
entry_address = tk.Entry(frame,width=40); entry_address.grid(row=4,column=1,sticky="w")
entry_phone = tk.Entry(frame,width=25); entry_phone.grid(row=5,column=1,sticky="w")

# ---- 性別 Combobox ----
gender_data = load_genders()

# 表示用リスト作成（例: " 1  男性"）
gender_display = [f"{int(g[0]):>3}  {g[1]}" for g in gender_data]

def adjust_gender_dropdown_width():
    values = combo_gender["values"]
    if not values:
        return
    list_font = font.nametofont("TkDefaultFont")
    need = max(list_font.measure(v) for v in values) + 30  # 余白・スクロールバー分
    extra = max(0, need - combo_gender.winfo_width())
    style.configure("WideGender.TCombobox", postoffset=(0, 0, extra, 0))

gender_frame = tk.Frame(frame)
gender_frame.grid(row=6,column=1,sticky="w")

combo_gender = ttk.Combobox(gender_frame, width=3, justify="right",
                            style="WideGender.TCombobox",            # この行と下の行で性別のドロップダウンリストの表示幅自動調整
                            postcommand=adjust_gender_dropdown_width)

combo_gender.pack(side="left")
combo_gender["values"] = gender_display

# 右側に表示するラベル
label_gender_name = tk.Label(gender_frame, text="", anchor="w")
label_gender_name.pack(side="left", padx=5)

combo_gender.bind("<KeyRelease>", on_gender_typed)
combo_gender.bind("<Return>", focus_next)
combo_gender.bind("<Tab>", focus_next)
combo_gender.bind("<<ComboboxSelected>>", gender_selected_and_next)
combo_gender.bind("<FocusIn>", select_all_combobox)

# 生年月日用フレームを生成
birthday_frame = tk.Frame(frame)
birthday_frame.grid(row=7, column=1, sticky="w")

# 生年月日 + 右側フォーマット表示
entry_birthday = tk.Entry(birthday_frame, width=15)
entry_birthday.pack(side="left")
entry_birthday.bind("<Return>", focus_to_id)
entry_birthday.bind("<Tab>", focus_next)

# 生年月日入力フィールドの右側に(YYYY-MM-DD)と表示
label_birthday_fmt = tk.Label(birthday_frame, text="(YYYY-MM-DD)", anchor="w")
label_birthday_fmt.pack(side="left", padx=5)


# ---- ボタン 等幅横並び ----
btn_frame = tk.Frame(root,pady=15)
btn_frame.pack(fill="x")

btn_insert = tk.Button(btn_frame,text="登録",width=12,command=insert_data)
btn_update = tk.Button(btn_frame,text="更新",width=12,command=update_data)
btn_delete = tk.Button(btn_frame,text="削除",width=12,command=delete_data)
btn_clear  = tk.Button(btn_frame,text="中止",width=12,command=clear_all)
btn_print  = tk.Button(btn_frame,text="印刷",width=12,command=on_print)
btn_exit   = tk.Button(btn_frame,text="終了",width=12,command=on_closing)

btn_insert.grid(row=0,column=0,padx=5)
btn_update.grid(row=0,column=1,padx=5)
btn_delete.grid(row=0,column=2,padx=5)
btn_clear.grid(row=0,column=3,padx=5)
btn_print.grid(row=0,column=4,padx=5)
btn_exit.grid(row=0, column=5, padx=5)

# 各入力フィールドにフォーカス移動キーの動作を定義
for w in [entry_name, entry_kana, entry_address, entry_phone]:
    w.bind("<Return>", focus_next)
    w.bind("<Tab>", focus_next)

# 郵便番号の欄：Enter・Tabで住所を検索してから住所の欄へ移る
entry_zip.bind("<Return>", zip_lookup_and_next)
entry_zip.bind("<Tab>", zip_lookup_and_next)

# Shift+Tabで前のフィールドへ戻る
for w in [combo_id, entry_name, entry_kana, entry_zip, entry_address, entry_phone, combo_gender, entry_birthday]:
    w.bind("<Shift-Tab>", focus_prev)

# Escキーで入力を中止して全項目をクリアする
root.bind("<Escape>", lambda e: clear_all())

# ボタンにフォーカスがあるときはEnterキーでも実行する
for b in [btn_insert, btn_update, btn_delete, btn_clear, btn_print, btn_exit]:
    b.bind("<Return>", lambda e: e.widget.invoke())

# MEMBERテーブル先頭レコードのIDを選択状態にする
#if existing_ids:
#    combo_id.set(existing_ids[0])
#    on_id_selected()

combo_id.focus_set()   # 起動時にカーソルをID欄に置く

root.mainloop()
