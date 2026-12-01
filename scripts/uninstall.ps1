<#
.SYNOPSIS
  Detective Grimoire 日本語化MODのアンインストール。
  install.bat が残した「<名前>.swf.orig」を元の名前に戻し、英語版の状態に戻します。
.PARAMETER GameDir
  ゲームのフォルダ。省略すると Steam のライブラリから自動で探します。
#>
param([string]$GameDir)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
Write-Host 'Detective Grimoire 日本語化MOD アンインストール'
Write-Host ''
try {
    $game = Find-GameDir $GameDir
    Write-Host "ゲームフォルダ: $game"
    Assert-GameNotRunning
    $origs = @(Get-OrigFiles $game)
    foreach ($o in $origs) {
        $target = $o.FullName.Substring(0, $o.FullName.Length - '.orig'.Length)
        Move-Item -LiteralPath $o.FullName -Destination $target -Force
    }
    $m = Join-Path $game $ManifestName
    if (Test-Path -LiteralPath $m) { Remove-Item -LiteralPath $m -Force }
    Write-Host ''
    if ($origs.Count -eq 0) {
        Write-Host '元に戻すファイルはありませんでした（日本語化されていないようです）。'
    } else {
        Write-Host "$($origs.Count) 個のファイルを元に戻しました。英語版の状態に戻っています。" -ForegroundColor Green
    }
    Write-Host '（Steam の「ゲームファイルの整合性を確認」でも元に戻せます）'
    exit 0
} catch {
    Write-Host ''
    Write-Host ('エラー: ' + $_.Exception.Message) -ForegroundColor Red
    $log = Join-Path $ModRoot 'uninstall_log.txt'
    Set-Content -LiteralPath $log -Value ('uninstall ' + (Get-Date -Format s) + ' ERROR: ' + $_.Exception.Message) -Encoding UTF8 -ErrorAction SilentlyContinue
    Write-Diagnostics $log $_
    Write-Host '原因を調べるための情報を uninstall_log.txt に書きました。不具合の報告にはこのファイルを添えてください。'
    exit 1
}
