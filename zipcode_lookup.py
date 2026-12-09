# -*- coding: utf-8 -*-
"""
郵便番号から住所を検索する処理

日本郵便が公開している郵便番号データ（utf_ken_all.zip）をダウンロードして
zipcode.db（SQLite）に取り込み、そこから住所を検索する。

  データの取り込み・更新：python zipcode_lookup.py           （zipcode_update.bat から実行）
  検索の確認　　　　　　：python zipcode_lookup.py 1000001

本体（member_print_preview_zoom.py）からは lookup_address(郵便番号) を呼び出す。
このファイルから本体を import しないこと。
"""

import os
import io
import csv
import sys
import sqlite3
import zipfile
import datetime
import unicodedata
import urllib.request

# -------------------------------
# 定数
# -------------------------------
# 日本郵便「住所の郵便番号（1レコード1行、UTF-8形式）」の全国一括データ
DOWNLOAD_URL = ("https://www.post.japanpost.jp/service/search/zipcode/download/"
                "utf/zip/utf_ken_all.zip")

# 郵便番号データの保存先（このファイルと同じフォルダの zipcode.db）
ZIPCODE_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zipcode.db")

# CSV の列の位置（0から数える）
COL_ZIP, COL_PREF, COL_CITY, COL_TOWN = 2, 6, 7, 8

# 町域名を空にする（住所に入れない）表記
TOWN_BLANK_WORDS = ("以下に掲載がない場合",)

# -------------------------------
# 郵便番号を7桁の数字だけにする（7桁にならないときは空文字）
# -------------------------------
def zip_to_digits(text):
    digits = "".join(ch for ch in unicodedata.normalize("NFKC", text or "") if ch.isdigit())
    return digits if len(digits) == 7 else ""

# -------------------------------
# 町域名を住所の入力に使える形に整える
# -------------------------------
def clean_town(city, town):
    # 「以下に掲載がない場合」→ 空
    if town in TOWN_BLANK_WORDS:
        return ""
    # 「○○市の次に番地がくる場合」→ 空
    if town.endswith("の次に番地がくる場合"):
        return ""
    # 「利島村一円」のように市区町村全体を表すもの → 空
    if town.endswith("一円") and city.endswith(town[:-2]):
        return ""
    # 「大通西（１〜１９丁目）」「（その他）」などの括弧書きを削る
    while "（" in town:
        start = town.index("（")
        end = town.find("）", start)
        if end < 0:
            town = town[:start]
            break
        town = town[:start] + town[end + 1:]
    return town.strip()

# -------------------------------
# 郵便番号データをダウンロードして zipcode.db を作り直す
#   一時ファイルに作ってから置き換えるので、途中で失敗しても古いデータが残る
#   戻り値：取り込んだ件数
# -------------------------------
def update_zipcode_db(log=print):
    log(f"郵便番号データをダウンロードしています…\n  {DOWNLOAD_URL}")
    with urllib.request.urlopen(DOWNLOAD_URL, timeout=60) as res:
        zip_bytes = res.read()
    log(f"ダウンロード完了（{len(zip_bytes) // 1024:,} KB）")

    # zip を展開せずに CSV を読み、同じ郵便番号・同じ住所の重複をまとめる
    records = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(csv_name) as f:
            for row in csv.reader(io.TextIOWrapper(f, encoding="utf-8")):
                zip_code = row[COL_ZIP].strip()
                pref, city = row[COL_PREF], row[COL_CITY]
                town = clean_town(city, row[COL_TOWN])
                records[(zip_code, pref, city, town)] = None
    log(f"読み込み完了（{len(records):,} 件）")

    # 一時ファイルに新しいデータベースを作る
    tmp_path = ZIPCODE_DB_PATH + ".tmp"
    if os.path.exists(tmp_path):
        os.remove(tmp_path)
    conn = sqlite3.connect(tmp_path)
    try:
        conn.execute("CREATE TABLE ZIPCODE(ZIP TEXT, PREF TEXT, CITY TEXT, TOWN TEXT)")
        conn.executemany("INSERT INTO ZIPCODE VALUES (?,?,?,?)", records.keys())
        conn.execute("CREATE INDEX IDX_ZIPCODE_ZIP ON ZIPCODE(ZIP)")
        conn.execute("CREATE TABLE META(KEY TEXT PRIMARY KEY, VALUE TEXT)")
        conn.executemany("INSERT INTO META VALUES (?,?)", [
            ("updated_at", datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("count", str(len(records))),
            ("source", DOWNLOAD_URL),
        ])
        conn.commit()
    finally:
        conn.close()

    # 成功したら置き換える
    os.replace(tmp_path, ZIPCODE_DB_PATH)
    log(f"保存しました：{ZIPCODE_DB_PATH}")
    return len(records)

# -------------------------------
# 郵便番号データがあるかどうか
# -------------------------------
def is_available():
    return os.path.exists(ZIPCODE_DB_PATH)

# -------------------------------
# 郵便番号から住所を検索する
#   戻り値：住所（都道府県＋市区町村＋町域）のリスト。見つからないときは空のリスト
#           郵便番号データがないときは None
# -------------------------------
def lookup_address(zip_text):
    if not is_available():
        return None
    digits = zip_to_digits(zip_text)
    if not digits:
        return []
    conn = sqlite3.connect(ZIPCODE_DB_PATH)
    try:
        rows = conn.execute(
            "SELECT PREF, CITY, TOWN FROM ZIPCODE WHERE ZIP = ? ORDER BY rowid",
            (digits,)).fetchall()
    finally:
        conn.close()
    return [pref + city + town for pref, city, town in rows]

# -------------------------------
# 郵便番号データの更新日時と件数（データがないときは None）
# -------------------------------
def get_data_info():
    if not is_available():
        return None
    conn = sqlite3.connect(ZIPCODE_DB_PATH)
    try:
        return dict(conn.execute("SELECT KEY, VALUE FROM META").fetchall())
    finally:
        conn.close()

# -------------------------------
# 単体で実行したとき
#   引数なし　　：郵便番号データの取り込み・更新
#   引数あり　　：その郵便番号で検索して表示（確認用）
# -------------------------------
if __name__ == "__main__":
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            result = lookup_address(arg)
            if result is None:
                print("郵便番号データがありません。先に zipcode_update.bat を実行してください。")
                break
            print(f"{arg}: {result if result else '見つかりません'}")
    else:
        try:
            update_zipcode_db()
            info = get_data_info()
            print(f"更新日時：{info['updated_at']}　件数：{int(info['count']):,} 件")
        except Exception as e:
            print(f"郵便番号データの更新に失敗しました：{e}")
            sys.exit(1)