<#
.SYNOPSIS
  Detective Grimoire 日本語化MODのインストール。
  プレイヤーのPCにあるゲームのファイルを読み、日本語化したファイルをその場で作って入れ替えます。
  入れ替える前のファイルは、同じ場所に「<名前>.swf.orig」として残します（uninstall.bat で元に戻せます）。
.PARAMETER GameDir
  ゲームのフォルダ（「Detective Grimoire.exe」がある場所）。省略すると Steam のライブラリから自動で探します。
.PARAMETER BuildDir
  （開発用）作成済みのファイル（tools\build.py の出力フォルダ）を使い、作成の手順を省略します。
#>
param([string]$GameDir, [string]$BuildDir)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$version = ''
$vf = Join-Path $ModRoot 'VERSION'
if (Test-Path -LiteralPath $vf) { $version = (Get-Content -LiteralPath $vf -TotalCount 1).Trim() }
$log = Join-Path $ModRoot 'install_log.txt'
$tmp = $null
Write-Host "Detective Grimoire 日本語化MOD $version インストール"
Write-Host ''
try {
    Set-Content -LiteralPath $log -Value ("install " + $version + " " + (Get-Date -Format s)) -Encoding UTF8
    $work = Get-WorkTemp  # 先に決めておく（Python などの子プロセスも同じ一時フォルダを使う）
    if ($script:OwnTemp) {
        Write-Host 'Windows の一時フォルダ（TEMP）が見つからないため、このMODのフォルダの中の temp フォルダを使います。'
        Add-Content -LiteralPath $log -Value ('一時フォルダが使えないため ' + $work + ' を使用（' + $script:OrigTempEnv + '）') -Encoding UTF8
    }
    $game = Find-GameDir $GameDir
    Write-Host "ゲームフォルダ: $game"
    Assert-GameNotRunning
    $manifest = Read-Manifest $game

    # 1. 元のファイルの確認。前回入れたファイルが Steam の「整合性を確認」やアップデートで
    #    入れ替わっていたら、そのファイルを新しい元のファイルとして .orig に保存し直す
    $previous = @()
    if ($manifest -and $manifest.files) {
        foreach ($p in $manifest.files.PSObject.Properties) {
            $previous += $p.Name
            $target = Join-Path $game $p.Name
            if (-not (Test-Path -LiteralPath $target)) { continue }
            $orig = "$target.orig"
            if ((Get-Sha256 $target) -ne $p.Value) {
                Copy-Item -LiteralPath $target -Destination $orig -Force
            } elseif (-not (Test-Path -LiteralPath $orig)) {
                throw ("元のファイル（$($p.Name).orig）が見つかりません。Steam でゲームのプロパティ →「インストール済みファイル」→" +
                       "「ゲームファイルの整合性を確認」を行ってから、もう一度実行してください。")
            }
        }
    }

    # 2. 日本語化したファイルを作る（ゲームの元のファイル + 翻訳データ + Windows の日本語フォント）
    if (-not $BuildDir) {
        $tmp = Join-PathSafe $work ('DetectiveGrimoire-JP-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
        $exe = Join-Path $ModRoot 'bin\dgjp-build.exe'
        if (Test-Path -LiteralPath $exe) {
            # 配布版: Python を同梱した作成プログラム
            $runner = $exe
            $runArgs = @('--game-dir', $game, '--out', $tmp)
        } else {
            # リポジトリから使う場合: Python の作業用環境で tools\build.py を実行
            $runner = Get-ModPython $log
            $runArgs = @((Join-Path $ModRoot 'tools\build.py'), '--game-dir', $game, '--out', $tmp)
        }
        Write-Host '日本語化したファイルを作成しています（1分ほどかかります）...'
        $env:PYTHONIOENCODING = 'utf-8'
        $code = Invoke-Logged $runner $runArgs $log
        if ($code -ne 0) { throw '日本語化したファイルを作れませんでした。install_log.txt を確認してください。' }
        $BuildDir = $tmp
    }

    # 3. ゲームフォルダへ入れる（初回は元のファイルを .orig として残す）
    $built = (Resolve-Path -LiteralPath (Join-Path $BuildDir 'assets\swf-dsk')).Path.TrimEnd('\')
    $items = @()
    foreach ($f in Get-ChildItem -LiteralPath $built -Recurse -File -Filter '*.swf') {
        $items += , @($f.FullName, ('assets\swf-dsk\' + $f.FullName.Substring($built.Length + 1)))
    }
    $mainBuilt = Join-Path $BuildDir $MainSwf
    if (Test-Path -LiteralPath $mainBuilt) { $items += , @($mainBuilt, $MainSwf) }
    $files = [ordered]@{}
    foreach ($it in $items) {
        $target = Join-Path $game $it[1]
        if (-not (Test-Path -LiteralPath $target)) { Write-Warning "ゲーム側に無いファイル: $($it[1])"; continue }
        $orig = "$target.orig"
        if (-not (Test-Path -LiteralPath $orig)) { Copy-Item -LiteralPath $target -Destination $orig }
        Copy-Item -LiteralPath $it[0] -Destination $target -Force
        $files[$it[1]] = Get-Sha256 $target
    }
    # 前のバージョンでだけ入れていたファイルは元に戻す
    foreach ($rel in $previous) {
        if ($files.Contains($rel)) { continue }
        $target = Join-Path $game $rel
        if (Test-Path -LiteralPath "$target.orig") { Move-Item -LiteralPath "$target.orig" -Destination $target -Force }
    }
    $info = [ordered]@{ mod = 'DetectiveGrimoire-JP'; version = $version; installed = (Get-Date -Format s); files = $files }
    $info | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $game $ManifestName) -Encoding UTF8

    Write-Host ''
    Write-Host "インストールが完了しました（$($files.Count) 個のファイルを日本語化）。" -ForegroundColor Green
    Write-Host 'Steam からいつもどおりゲームを起動してください。'
    Write-Host '元に戻すときは uninstall.bat を実行してください。'
    exit 0
} catch {
    Write-Host ''
    Write-Host ('エラー: ' + $_.Exception.Message) -ForegroundColor Red
    Add-Content -LiteralPath $log -Value ('ERROR: ' + $_.Exception.Message) -Encoding UTF8 -ErrorAction SilentlyContinue
    Write-Diagnostics $log $_
    Write-Host '原因を調べるための情報を install_log.txt に書きました。不具合の報告にはこのファイルを添えてください。'
    exit 1
} finally {
    if ($tmp -and (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
    Remove-WorkTemp
}
