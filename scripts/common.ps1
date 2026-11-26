# install.ps1 / uninstall.ps1 の共通処理（ドットソースで読み込む）
$ModRoot = Split-Path -Parent $PSScriptRoot
$MainSwf = 'DetectiveGrimoireDesktopSteam.swf'
$ExeName = 'Detective Grimoire.exe'
$ManifestName = 'DetectiveGrimoire-JP.installed.json'

function Test-GameDir([string]$Dir) {
    if (-not $Dir) { return $false }
    return (Test-Path -LiteralPath (Join-Path $Dir $ExeName)) -and (Test-Path -LiteralPath (Join-Path $Dir $MainSwf))
}

function Get-SteamLibraries {
    $roots = @()
    $keys = @(@('HKCU:\Software\Valve\Steam', 'SteamPath'),
              @('HKLM:\SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath'),
              @('HKLM:\SOFTWARE\Valve\Steam', 'InstallPath'))
    foreach ($k in $keys) {
        try {
            $v = (Get-ItemProperty -Path $k[0] -Name $k[1] -ErrorAction Stop).($k[1])
            if ($v) { $roots += ($v -replace '/', '\') }
        } catch {}
    }
    $libs = @()
    foreach ($r in ($roots | Select-Object -Unique)) {
        $libs += $r
        $vdf = Join-Path $r 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdf) {
            foreach ($m in [regex]::Matches((Get-Content -LiteralPath $vdf -Raw), '"path"\s+"([^"]+)"')) {
                $libs += ($m.Groups[1].Value -replace '\\\\', '\')
            }
        }
    }
    return $libs | Select-Object -Unique
}

function Find-GameDir([string]$GameDir) {
    if ($GameDir) {
        $GameDir = $GameDir.Trim().Trim('"')
        if (Test-GameDir $GameDir) { return (Resolve-Path -LiteralPath $GameDir).Path.TrimEnd('\') }
        throw "Detective Grimoire のフォルダではありません: $GameDir"
    }
    foreach ($lib in Get-SteamLibraries) {
        $d = Join-Path $lib 'steamapps\common\Detective Grimoire'
        if (Test-GameDir $d) { return (Resolve-Path -LiteralPath $d).Path.TrimEnd('\') }
    }
    Write-Host 'ゲームのフォルダが自動で見つかりませんでした。'
    Write-Host '「Detective Grimoire.exe」があるフォルダのパスを入力して Enter を押してください。'
    Write-Host '（Steam のライブラリでゲームを右クリック →「管理」→「ローカルファイルを閲覧」で開くフォルダです。'
    Write-Host '  そのフォルダをこの画面にドラッグ＆ドロップしても入力できます）'
    for ($i = 0; $i -lt 3; $i++) {
        $d = (Read-Host 'ゲームフォルダ').Trim().Trim('"')
        if (Test-GameDir $d) { return (Resolve-Path -LiteralPath $d).Path.TrimEnd('\') }
        Write-Host "ゲームのフォルダではありません: $d"
    }
    throw 'ゲームフォルダが指定されませんでした。'
}

function Assert-GameNotRunning {
    if (Get-Process -Name 'Detective Grimoire' -ErrorAction SilentlyContinue) {
        throw 'ゲームが起動しています。ゲームを終了してから、もう一度実行してください。'
    }
}

function Get-Sha256([string]$Path) {
    # Get-FileHash は環境によって読み込めないことがあるため .NET で計算する（結果は同じ大文字の16進）
    $sha = [Security.Cryptography.SHA256]::Create()
    $fs = [IO.File]::OpenRead($Path)
    try { return [BitConverter]::ToString($sha.ComputeHash($fs)).Replace('-', '') } finally { $fs.Dispose(); $sha.Dispose() }
}

function Read-Manifest([string]$Game) {
    $p = Join-Path $Game $ManifestName
    if (Test-Path -LiteralPath $p) {
        return Get-Content -LiteralPath $p -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    return $null
}

function Get-OrigFiles([string]$Game) {
    # 日本語化で置き換えたファイルの退避（<名前>.swf.orig）
    $list = @()
    $swf = Join-Path $Game 'assets\swf-dsk'
    if (Test-Path -LiteralPath $swf) { $list += @(Get-ChildItem -LiteralPath $swf -Recurse -File -Filter '*.swf.orig') }
    $list += @(Get-ChildItem -LiteralPath $Game -File -Filter '*.swf.orig')
    return $list
}

function Format-Arg([string]$A) {
    # Start-Process に渡す引数を、空白や記号を含んでも1つの引数になるように囲む
    # （囲む必要のない引数はそのまま。py ランチャーは "-3" のように囲んだオプションを解釈できない）
    if ($A -match '^[A-Za-z0-9_\-.:\\/=]+$') { return $A }
    return '"' + ($A.TrimEnd('\') -replace '"', '\"') + '"'
}

function Invoke-Logged([string]$Exe, [string[]]$Arguments, [string]$Log) {
    # 外部コマンドを実行し、出力をログファイルに追記する。終了コードを返す
    $out = [IO.Path]::GetTempFileName()
    $err = [IO.Path]::GetTempFileName()
    try {
        $p = Start-Process -FilePath $Exe -ArgumentList (($Arguments | ForEach-Object { Format-Arg $_ }) -join ' ') `
            -NoNewWindow -Wait -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
        Add-Content -LiteralPath $Log -Value ("> " + $Exe + ' ' + ($Arguments -join ' ')) -Encoding UTF8
        Add-Content -LiteralPath $Log -Value (Get-Content -LiteralPath $out -Encoding UTF8) -Encoding UTF8
        Add-Content -LiteralPath $Log -Value (Get-Content -LiteralPath $err -Encoding UTF8) -Encoding UTF8
        return $p.ExitCode
    } finally {
        Remove-Item -LiteralPath $out, $err -ErrorAction SilentlyContinue
    }
}

function Find-Python {
    # Python 3.10 以上を探す（py ランチャー → python → python3）。見つからなければ $null
    foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $rest = @($c | Select-Object -Skip 1)
        $old = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $v = & $c[0] @rest -c "import sys; print('%d %d' % sys.version_info[:2])" 2>$null
        } catch { $v = $null } finally { $ErrorActionPreference = $old }
        if (($v | Select-Object -First 1) -match '^3 (\d+)$' -and [int]$Matches[1] -ge 10) { return ,$c }
    }
    return $null
}

function Get-ModPython([string]$Log) {
    # このフォルダ内の .venv に Python の作業用環境を作り、必要なライブラリを入れて、その python.exe を返す
    $venv = Join-Path $ModRoot '.venv'
    $vpy = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vpy)) {
        $base = Find-Python
        if (-not $base) {
            throw ("Python 3.10 以上が見つかりません。`n" +
                   "  https://www.python.org/downloads/ から Python をインストールしてください" +
                   "（インストール画面で「Add python.exe to PATH」にチェック）。`n" +
                   "  または PowerShell で: winget install -e --id Python.Python.3.12`n" +
                   "  インストール後、install.bat をもう一度実行してください。")
        }
        Write-Host 'Python の作業用環境（.venv）を作成しています...'
        $rest = @($base | Select-Object -Skip 1)
        $code = Invoke-Logged $base[0] ($rest + @('-m', 'venv', $venv)) $Log
        if ($code -ne 0 -or -not (Test-Path -LiteralPath $vpy)) { throw 'Python の作業用環境（.venv）を作れませんでした。install_log.txt を確認してください。' }
    }
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $vpy -c 'import fontTools, numpy, PIL' 2>$null | Out-Null; $ok = ($LASTEXITCODE -eq 0) } finally { $ErrorActionPreference = $old }
    if (-not $ok) {
        Write-Host '必要なライブラリをダウンロードしています（初回のみ。インターネット接続が必要です）...'
        $code = Invoke-Logged $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', (Join-Path $ModRoot 'requirements.txt')) $Log
        if ($code -ne 0) { throw 'ライブラリのインストールに失敗しました。インターネット接続を確認して、もう一度実行してください（詳しくは install_log.txt）。' }
    }
    return $vpy
}
