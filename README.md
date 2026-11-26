# Detective Grimoire 日本語化MOD

SFB Games の推理アドベンチャー「[Detective Grimoire](https://store.steampowered.com/app/272600/)」（Steam 版）を
日本語で遊べるようにする、非公式のファンメイド日本語化MODです。

- 会話、調べたときの文章、手がかり、人物ファイル、エリアメモ、推理、メニュー、ミニゲームの文章を日本語化
- タイトルのボタンや見出しなど、図形や画像で描かれた主な文字も日本語化
- **配布物にゲームのファイルは含みません。** インストール時に、プレイヤーのPCにあるゲームのファイルと
  翻訳データ、Windows の日本語フォントから、日本語化したファイルをその場で作ります

> [!IMPORTANT]
> **オープニングムービーのセリフは英語のままです。**
> ムービーのセリフ（字幕）は動画の映像そのものに描き込まれているため、このMODでは動画に手を加えていません。
> ほかのムービーの中の文字、スタッフクレジット、著作権表示、背景の看板やロゴの文字なども英語のままです。

## 遊び方（プレイヤー向け）

1. [Releases](../../releases) から最新の `DetectiveGrimoire-JP-v*.zip`（約20MB）をダウンロードして展開します。
2. ゲームを終了した状態で `install.bat` をダブルクリックします（1分ほどで終わります）。
3. Steam からゲームを起動します。

詳しい手順、アンインストール、うまくいかないときの対処は [INSTALL.txt](INSTALL.txt)（zip の中では `README.txt`）を見てください。

### 動作環境

- Windows 10 / 11（64ビット）、Steam 版 Detective Grimoire（Steam のビルド 890170 で確認）
- Windows の日本語フォント「BIZ UDPゴシック」「游明朝」
- Python のインストールは不要です（配布用 zip の `bin\dgjp-build.exe` に Python ごとまとめてあります）

`dgjp-build.exe` は PyInstaller で作ったプログラムのため、セキュリティソフトに誤って検出されることがあります。
気になる場合は、このリポジトリを取得して Python から直接インストールできます（下の「Python から直接インストールする」）。

### Python から直接インストールする

Python 3.10 以上が入っていれば、このリポジトリのファイル（緑の「Code」→「Download ZIP」）でも同じように
インストールできます。`install.bat` は `bin\dgjp-build.exe` が無いとき、フォルダ内に Python の作業用環境（`.venv`）を作り、
`requirements.txt` のライブラリ（約40MB）をダウンロードしてから `tools\build.py` を実行します。

## しくみ

ゲームは Adobe AIR（ActionScript 3）製で、文章のほとんどは `assets\swf-dsk\**\*.swf` の中に
静的テキストとして入っています。`tools\build.py` は翻訳データをもとに、

- 静的テキストを日本語で作り直し、必要な字形を日本語フォントから取り出してSWFのフォントに追加する
- ゲーム本体のプログラム（`DetectiveGrimoireDesktopSteam.swf`）内の文字列を差し替える
- 図形や画像で描かれた文字を、日本語の図形や画像に描き直す

ことで、日本語化したSWFを作ります。`install.bat` はこれをプレイヤーのPCで実行し、元のファイルを
`*.swf.orig` として残してから入れ替えます。

翻訳データ（`translation\*.csv`）には、英語の原文を入れていません。文章の場所を表すキー
（例: `talk/burle.swf#94` = ファイルと、その中のテキストの番号）と日本語訳、配置の指定だけです。
原文が必要な処理では、ツールがプレイヤー（または開発者）の手元のゲームから読み取ります。

## フォルダ構成

| パス | 内容 |
|---|---|
| `install.bat` / `uninstall.bat` | プレイヤー向けのインストール／アンインストール（`scripts\*.ps1` を実行） |
| `bin\dgjp-build.exe` | （配布用 zip のみ）`tools\build.py` を Python ごとまとめたプログラム。`tools\make_dist.py --exe` で作成 |
| `INSTALL.txt` | 導入手順（配布用 zip では `README.txt`） |
| `config.json` | フォント、文字サイズ、配置のルールなどの設定 |
| `translation\texts.csv` | 静的テキストの翻訳表（約2,500行） |
| `translation\code_strings.csv` | ゲーム本体のプログラム内の文字列の翻訳表（キーは英文のハッシュ） |
| `translation\image_texts.csv` | 図形で描かれた文字の翻訳表 |
| `translation\bitmap_texts.csv` | 画像の中の文字の翻訳表 |
| `translation\draft\*.txt` | 下訳（`tools\draft.py merge` で `texts.csv` に取りこむ） |
| `translation\glossary.md` | 用語集・口調ガイド |
| `tools\` | ビルドと翻訳作業用のツール（Python） |
| `docs\DEVELOPMENT.md` | 翻訳・開発の手引き |

## 翻訳に参加する・自分でビルドする

[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) を見てください。誤訳や表示の崩れは、画面写真と一緒に
Issues で知らせてもらえると助かります。

## ライセンス

- このリポジトリのツールと翻訳データは [MIT License](LICENSE) です。
- 「Detective Grimoire」の著作権は SFB Games に帰属します。このMODは非公式のファンメイドで、
  SFB Games とは関係ありません。開発元へのお問い合わせはご遠慮ください。
- このMODで作られた日本語化済みのゲームファイル（`.swf`）にはゲームの素材が含まれるため、再配布しないでください。
- インストール時に使うライブラリとフォントは [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を見てください。
