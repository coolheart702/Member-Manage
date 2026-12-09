@echo off
rem 郵便番号データ（日本郵便）の取り込み・更新バッチ
rem
rem 日本郵便のサイトから最新の郵便番号データをダウンロードし、
rem このバッチと同じフォルダの zipcode.db を作り直す。
rem 日本郵便のデータは毎月末に更新されるので、年に数回実行すれば十分。

python "%~dp0zipcode_lookup.py"
pause