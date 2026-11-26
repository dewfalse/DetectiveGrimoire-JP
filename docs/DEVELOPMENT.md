# 翻訳・開発の手引き

翻訳を直したり、ツールを改良したりする人向けの説明です。プレイヤー向けの導入手順は [INSTALL.txt](../INSTALL.txt) にあります。

## 準備

- Windows、Steam 版 Detective Grimoire、Python 3.10 以上
- ライブラリ: `py -m pip install -r requirements.txt`（fontTools、NumPy、Pillow）
- ゲームの場所を `config.json` の `game_dir` に書くか、各ツールに `--game-dir "<ゲームのフォルダ>"` を付けます。
  ツールはゲームのファイルを読むだけで、書き換えるのは `scripts\install.ps1` だけです。
  `install.bat` で日本語化済みのフォルダを指定しても、ツールは `*.swf.orig`（元のファイル）の方を読みます。

### 英語の原文を見る

公開している翻訳表には、ゲームの英語の原文を入れていません（ゲームの文章を再配布しないため）。
翻訳作業で原文を見たいときは、手元のゲームから参照用のファイルを作ります。

```powershell
py tools\english.py --game-dir "C:\Program Files (x86)\Steam\steamapps\common\Detective Grimoire"
# → translation\local\texts_en.csv（key・原文・訳）と translation\local\code_strings_en.csv
```

`translation\local\` は `.gitignore` に入っています。**このフォルダの中身は公開しないでください。**
ツール（`build.py` と `draft.py`）は、原文が必要なときは自動でゲームから読み取ります。

## フォルダ構成

| パス | 内容 |
|---|---|
| `config.json` | ゲームの場所、フォント、既定の文字サイズ倍率、配置のルールなど |
| `translation\texts.csv` | **静的テキストの翻訳表**（ここに訳を書く） |
| `translation\code_strings.csv` | ゲーム本体のコード内の文字列の翻訳表（推理のつなぎ文句、終了確認ダイアログなど） |
| `translation\image_texts.csv` | 図形で描かれた文字の翻訳表 |
| `translation\bitmap_texts.csv` | 画像の中の文字の翻訳表 |
| `translation\draft\*.txt` | 下訳 |
| `translation\glossary.md` | 用語集・口調ガイド |
| `tools\build.py` | 翻訳表から日本語化したSWFを `build\` に作る |
| `tools\preview.py` | 作ったテキストを画像にして確認する（ゲームを起動しなくてよい） |
| `tools\draft.py` | 下訳の取りこみ（自動改行・縮小） |
| `tools\export_csv.py` | ゲームから全テキストを書き出して翻訳表を更新する（ゲームの更新でテキストが増えたときなど） |
| `tools\english.py` | 英語の原文の参照用ファイルを作る |
| `tools\find_text_shapes.py` | 文字の形をした図形を探して画像に書き出す |
| `tools\selftest.py` | 全行にダミーの日本語を入れてビルドし、読み戻して壊れていないか確かめる |
| `tools\make_dist.py` | 配布用の zip を作る |
| `scripts\install.ps1` / `uninstall.ps1` | ゲームへの導入／元に戻す（`install.bat` / `uninstall.bat` から実行） |

## 作業の流れ

```powershell
# 1. translation\texts.csv の translation 列に訳を書く（Excel / Googleスプレッドシート / VS Code など）

# 2. ビルド（build\ に出力。はみ出しなどの警告は build\report.txt）
py tools\build.py --game-dir "<ゲームのフォルダ>"

# 3. 見た目の確認（キーは CSV の key / locations 列の値）
py tools\preview.py talk/burle.swf#94 centralboxes/CentralBoxesAll.swf#9

# 4. ゲームに入れて確認（-BuildDir を付けると、作成済みの build\ をそのまま入れる）
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -GameDir "D:\DetectiveGrimoire-copy" -BuildDir build

# 5. 元に戻す
powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1 -GameDir "D:\DetectiveGrimoire-copy"
```

テストは、ゲームフォルダを丸ごとコピーした場所（約100MB）で行うのがおすすめです。
Steam を起動した状態で、コピーした先の `Detective Grimoire.exe` を直接実行すれば遊べます。
ただし、セーブデータは本物と同じ `%APPDATA%\air.com.sfbgames.DetectiveGrimoire` を使うので、
テストの前にバックアップを取ってください。

`build\` と `build_selftest\` には日本語化済みのゲームファイルができます。**公開しないでください**（`.gitignore` 済み）。

## 翻訳表（texts.csv）の書き方

| 列 | 意味 |
|---|---|
| `key` | テキストの場所（`ファイル#テキストID`） |
| `context` | 場面（会話: 人物名 / 調べる / 手がかり / 人物ファイル / 推理 など） |
| `translation` | **訳文**。空欄なら英語のまま。改行はセル内改行（Excel なら Alt+Enter）か `\n` |
| `status` | 進み具合。`下訳`＝自動で入れた下訳（下訳の再取りこみで上書きされる）。確認・修正したら `確認済` など別の値にすると、以後上書きされない。`原文のまま`＝わざと英語のまま |
| `align` | 行のそろえ方 `left` / `center` / `right`（自動判定。1行のものは推定なので要確認） |
| `scale` | 文字サイズの倍率（空欄なら config の 0.9）。収まらないときに 0.8 などへ下げる |
| `max_chars_per_line` | 元の最大行幅に入る全角文字数の目安 |
| `source_lines` | 原文の行数 |
| `note` | 注意事項（配置の推定、書体混在、1文字テキストなど） |
| `locations` | 同じ文が使われている全箇所（どれも同じ訳になる）。話し手が違うなどで訳し分けたい箇所は、ここから外して その箇所を `key` にした行を別に作る（再エクスポートしても別行のまま残ります） |

（手元で `export_csv.py --with-source` を使うと英語の `source` 列が付きますが、そのファイルは公開しないでください。）

- **色付きの部分**は `[c=RRGGBB]…[/c]` で囲みます（原文にあるものを参考にしてください。省略すれば基本色になります）。
- どの配置でも、1行目は原文の1行目と同じ位置から始まり、増えた行は下へ伸びます（吹き出しは上端で切り取られるため）。
- 会話の吹き出しのセリフは、原文の行幅ではなく吹き出しの幅（`config.json` の `bubble_chars`、既定13文字）まで使えます。
  吹き出しは文字のかたまりを中央に置く作りなので、`align` が `left` / `right` でも、かたまり全体の中心は原文のかたまりの中心に
  そろえます（行どうしの左右そろえはそのまま）。
- エンディングムービーの後の字幕（`talk/grimoire.swf` の #1350〜#1367）は、1行ずつ原文の幅に合わせた窓から現れます。
  原文より横に長いと両端が切れるので、原文の幅に収めてください（とくに #1367 は窓が狭い）。
- 「調べる」の文（CentralBoxesAll）は、枠の幅（`text_boxes`、13文字）まで使え、**3行まで**です。
  4行以上になると枠の下で切れるため、下訳の取りこみは3行に収まるよう改行・縮小し、`build.py` は4行以上の行に警告を出します。
  「調べる」の枠には顔の絵が出ます。グリモア以外の人物（ジェームズ巡査: #36〜#42, #327, #381〜#383、バール: #388, #393, #394）
  の枠は、その人物の口調にしてください。
- 会話の**返答の選択肢**（`talk/*.swf` のボタンの中の文字。選んだ後は同じ文字が吹き出しにも出ます）は、吹き出しの幅まで
  使えますが、**原文より行数を増やしません**（ボタンは原文の行数ぶんの高さしかないため）。どの行が選択肢かは、
  ゲームの `talk/*.swf` のボタンから自動で調べます。
- 吹き出しの上の話し手の名前（名前タグ）は、改行せず1行で中央にそろえ、名札の幅（`name_chars`、5文字）を超えるときは縮小します。
- それ以外（手がかり・人物ファイルの説明、メニュー、ミニゲームなど）は、**原文より行数を増やしません**（段落が上下に
  並んでいて、行が増えると下の区切り線や次の段落に重なるため。`config.json` の `keep_line_count`）。
- 自動で折り返さないので、改行は自分で入れてください。行が元より 8% 以上長いと `build\report.txt` に警告が出ます。
- 原文と同じ英語で始まる行（例: `Copyright © 2014 …`）は、その部分だけ元の大きさと字間を保ちます。
- `note` に「1文字」とあるもの（文字並べ替えパズル、クレジットの演出など）は、通常は訳しません。

### 会話の話し手

会話の話し手は、吹き出しの上の名前タグ（同じ場面に置かれた `Grimoire`、`Officer James` などの文字）で分かります。
ただし、名前タグが前の話し手のまま切り替わらない場面（`talk/james.swf` の #691, #695 など）や、名前タグのない場面
（エンディングの字幕。#1367 は少女のセリフ）があります。口調は [glossary.md](../translation/glossary.md) の表に合わせてください。

## 下訳

`translation\draft\*.txt` に全文の下訳があり、`texts.csv` に取りこみ済みです。

- 書式は `キー<TAB>訳文[<TAB>文字サイズ]`（キーは `py tools\draft.py dump talk/burle.swf` で表示される短い形）。
- `py tools\draft.py merge` で取りこむと、行ごとの目安幅に合わせて自動で改行（禁則処理あり）し、
  収まらない短い行は文字サイズ（scale 列）を自動で小さくします。訳文に `\n` を書くと、その位置で改行し、自動では折り返しません。
- 取りこみは、訳が空の行と status が `下訳` の行だけを更新します。手で直した行（status を変えた行）は上書きしません。

## ゲーム本体のコード内の文字列（code_strings.csv）

推理パートのつなぎ文句（told me that など）やダイアログの文言は、ゲーム本体 `DetectiveGrimoireDesktopSteam.swf` の
プログラム内の文字列です。`build.py` はこれを `code_strings.csv` の訳に置き換えた本体SWFを `build\` 直下に作ります。

- 列は `key, context, translation, status, note`。`key` は英語の文字列の SHA-1 の先頭16桁（`sha1:…`）です。
  新しい行を足すときは `py tools\english.py --code-key "英語の文字列"` でキーを表示できます。
- **推理の文は「[単語A][つなぎ1][単語B][つなぎ2]」の順に並びます**。つなぎ文句の先頭・末尾に助詞や「――」を含めて、
  どの組み合わせでもおおむね日本語として読めるようにしてあります（note 列に正解の組み合わせの例があります）。
- 推理のつなぎ文句を表示する欄は狭いので、文字サイズを 28→24px に下げています（`config.json` の `edittext_overrides`）。
- 訳文に使った文字は、ダイアログと推理画面の動的テキスト用フォントに自動で追加されます（`config.json` の `dynamic_fonts`）。
- プログラム内で識別子としても使われている文字列（例: `forced`）は、表示用の文字列を別に追加して、それを表示する命令だけを
  差し替えます（自動）。
- **訳してはいけないもの**: 音楽のトラック名（Track 01〜09）は mp3 のファイル名として使われています。
  人物名（Van De Peer など）もキャラクターの識別に使われている可能性があるため、英語のままにしています。

## 図形になっている文字（image_texts.csv）

タイトルのボタン、手がかりの札、実績名、話題ボタンなどは、文字が図形（DefineShape）として描かれています。
`translation\image_texts.csv`（キーは `ファイル#図形ID`）の訳から、`build.py` が日本語の図形を作って差し替えます
（色はそのまま、元の文字より大きくならないように元の枠の中央へ配置、`align` で左右揃え、`size` で大きさ、`weight` で太さを調整）。

- 図形用フォントは `config.json` の `shape_font_path`（游明朝 Demibold。無ければ BIZ UD明朝）。
- 文字の図形の一覧は `py tools\find_text_shapes.py build\textshapes <SWF>` で画像に書き出せます。
- 飾りや枠と一体の図形には次の列を使います。
  - `keep`: 同じ色の飾りを残す横方向の範囲（図形の幅に対する割合）。例 `0-0.13,0.87-1`（BACK の左右の点）。
    `wide` = 文字の後ろの板・ボタンだけ残す。`text:3,4` = 図形の3番目と4番目の層だけ差し替えて他（アイコン・帯・縁）は残す
  - `drop`: 文字だけ色が違う場合、その文字色（例 `000000`）。帯や枠は残し、日本語を上に重ねます
  - `anchor`: キーを `ファイル#sprite<ID>` にすると、1文字ずつの部品でできた文を基準の文字の図形1つにまとめて描きます
  - `color`: 文字の色（例 `E4E470`）。省略すると元の文字の色
  - `outline`: 文字の後ろの縁取り（例 `000000:0.18` = 黒、文字の高さの18%の太さ）
  - `size` を `rows` にすると、各行が元の行と同じ高さになります
- 文字が塗りの穴として抜かれている「CHALLENGES 7/7」と、切り抜かれた途中の「CHALLENGES 0/7」（TitleScreen #563）、
  「REC」は英語のままです。

## 画像の中の文字（bitmap_texts.csv）

キーは `ファイル#画像ID`、`kind` で描き直し方を選びます。

| kind | 対象と描き直し方 |
|---|---|
| `onoff` | ON/OFF のスイッチ。訳は「明るい文字\|暗い文字」（例 `オン\|オフ`） |
| `label` | 透明背景の文字を行ごとに描き直す |
| `tab` / `tab:<倍率>` | 暗い板の上の明るい文字を板の色で消して描き直す（倍率は元の文字の高さに対する大きさ） |
| `outlined` | 画面下のエリア名のような縁取り付きの文字（左右の点は残す） |
| `plate` | 「CHALLENGE START／COMPLETE」の看板のような、両端に飾りがある板の真ん中の文字 |
| `arch` | 文字を弧に沿って並べ直す（人物ファイルの「PROFILE」タブ） |
| `glow` | 透明な背景に暗い縁取り付きの明るい文字（エリア選択や人物ファイルの名前） |
| `sign:<ID>` | メモ画面のエリア見出し。文字のない板を画像 `<ID>` から作ってから文字を描く |
| `paint:<揃え>[,i][,s=<倍率>]` | 写真（JPEG）に印刷された文字。キーは `ファイル#画像ID@x0,y0,x1,y1`（文字の範囲、ピクセル） |

`paint` は、英語の文字を周りの紙の色でなじませて消し、日本語を元の文字の色で描きます。揃えは `left` / `right` / `center`、
`i` は斜体、`s=` は文字の大きさ（元の行の高さの倍率、既定 1.15）。今は博物館の「ボギーの爪」の展示パネルが対象です。

同じ文字の図形や画像が別のファイルに入っていることがあります（会話中の通知「CASE FILE UPDATED」は各キャラクターの
`talk/*.swf` にも、など）。訳したのに英語のまま出る場所があれば、その画面を出しているファイル側を探して行を追加してください。

## 動画

動画（`assets\mp4-720`）に焼き込まれたセリフ・文字は対象外です。動画を作り直したものはゲームの素材を含むため配布できず、
動画はそのままにしています。

## フォント

- 文章用は BIZ UDPゴシック Bold（`config.json` の `font_path`。Windows の `BIZ-UDGothicB.ttc` の2番目、
  無ければ Google Fonts 版 `BIZUDPGothic-Bold.ttf`）。
- `font_path` などのフォント設定は、`[パス, 番号]` の候補のリストにでき、最初に見つかったものを使います。
  `%WINDIR%` などの環境変数が使えます。
- Noto Sans JP の可変フォント版は輪郭が重なった作りで、Flash では塗りが抜けるおそれがあるため使っていません。

## まだ対応していないもの

- 削除確認の「セーブスロット1?」の最後の「?」（他の処理と共用の文字列）
- 推理パートの文字並べ替え（D E K C O L N U）など、英語ありきの謎解き

## 配布用 zip を作る

配布用 zip には、`tools\build.py` を PyInstaller で Python ごとまとめた `bin\dgjp-build.exe` を入れます
（プレイヤーが Python を入れなくてよいように）。最初に一度、作成用の Python 環境を作ります。

```powershell
py -m venv .buildenv
.buildenv\Scripts\python.exe -m pip install pyinstaller fonttools numpy pillow
```

```powershell
py tools\make_dist.py --release release --exe
# → release\DetectiveGrimoire-JP-v<VERSION>\ と release\DetectiveGrimoire-JP-v<VERSION>.zip（約20MB）
```

- `--exe` を省くと、exe の代わりに `tools\*.py` と `requirements.txt` を入れた zip になります（プレイヤーに Python が必要）。
- `bin\` には exe と Python 本体・ライブラリ（約45MB）、`licenses\` には同梱したソフトウェアのライセンス文が入ります。
- バージョンは `VERSION` ファイルで指定します。`make_dist.py` は、配布物にゲームのファイル（.swf など）や
  英語の原文の列、作成した人のPCのパス（ユーザー名）が入っていないことを確認してから zip を作ります。
- `install.ps1` は `bin\dgjp-build.exe` があればそれを、無ければ `.venv` の Python で `tools\build.py` を使います。
