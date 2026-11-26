# サードパーティーのソフトウェアとフォント

## 配布用 zip の `bin\dgjp-build.exe` に含まれているもの

`dgjp-build.exe` は、このMODのツール（`tools\build.py` ほか）を PyInstaller で1つのプログラムにまとめたもので、
次のソフトウェアを含みます。各ライセンスの全文は、配布用 zip の `licenses\` フォルダにあります。

| ソフトウェア | ライセンス | 用途 |
|---|---|---|
| Python 3.10 | Python Software Foundation License | ツールの実行 |
| NumPy | BSD 3-Clause License（同梱の OpenBLAS などは `licenses\numpy\` を参照） | 画像の中の文字の処理 |
| Pillow | MIT-CMU License（同梱の libjpeg-turbo、zlib、FreeType などは `licenses\pillow\` を参照） | 画像の読み書きと文字の描画 |
| fontTools | MIT License | 日本語フォントから字形を取り出す |
| PyInstaller（ブートローダー） | GPL 2.0 + ブートローダー例外（作成したプログラムを任意の条件で配布することを認める） | 1つのプログラムにまとめる |
| Microsoft Visual C++ ランタイム（`VCRUNTIME140.dll` など） | Python に同梱の再頒布可能ファイル | Python の実行 |

リポジトリから Python で直接実行する場合は、`requirements.txt` のライブラリ（fontTools、NumPy、Pillow）を
pip でインストールして使います。

## フォント（プレイヤーの Windows に入っているものを使用。配布物には含みません）

| フォント | 権利者・ライセンス | 用途 |
|---|---|---|
| BIZ UDPゴシック Bold（`BIZ-UDGothicB.ttc`） | 株式会社モリサワ / SIL Open Font License 1.1 | 会話などの文章、画像の中の文字 |
| 游明朝 Demibold（`yumindb.ttf`） | 字游工房 / Microsoft（Windows 付属フォント） | 図形で描かれた見出しやボタンの文字 |

インストールすると、これらのフォントの字形がプレイヤーのPC上の日本語化済みゲームファイルに
組み込まれます。日本語化済みのゲームファイルは再配布しないでください。

## ゲーム本体

「Detective Grimoire」の著作権は SFB Games に帰属します。このMODはゲームのファイル（プログラム、
画像、音声、動画、英語の文章）を含まず、プレイヤーが所有するゲームのファイルを、プレイヤーのPC上で
書き換えます。翻訳データ（`translation\`）は、英語の原文を含まない形（場所を表すキーと日本語訳のみ）で
収録しています。
