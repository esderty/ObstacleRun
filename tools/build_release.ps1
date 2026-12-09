param([string]$WheelDirectory)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Push-Location -LiteralPath $root
try {
    $settings = Get-Content -Raw -LiteralPath 'src/settings.py'
    $version = [regex]::Match($settings, '(?m)^VERSION = "(\d+(?:\.\d+){2,3})"').Groups[1].Value
    $setup = Get-Content -Raw -LiteralPath 'setup.py'
    $installer = Get-Content -Raw -LiteralPath 'installer.iss'
    if (!$version -or
        $version -ne [regex]::Match($setup, 'version="([^"]+)"').Groups[1].Value -or
        $version -ne [regex]::Match($installer, '(?m)^#define MyAppVersion "([^"]+)"').Groups[1].Value) {
        throw 'Version mismatch in settings.py, setup.py or installer.iss.'
    }

    $python = (Resolve-Path -LiteralPath '.venv/Scripts/python.exe').Path
    & $python -c 'import panda3d, pip, setuptools'
    if ($LASTEXITCODE -ne 0) { throw 'Install Panda3D, pip and setuptools in .venv.' }
    $compiler = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty Source
    if (!$compiler) {
        $compiler = @(
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
            "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    }
    if (!$compiler) { throw 'Install Inno Setup 6 or add ISCC.exe to PATH.' }

    $changes = git status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Build from a clean Git checkout.' }
    $commit = git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot determine the source commit.' }

    $build = Join-Path $root 'build/release'
    $app = Join-Path $build 'win_amd64'
    $dist = Join-Path $root 'dist'
    $manifestPath = Join-Path $dist "release-$version.json"
    foreach ($directory in @('build', 'build/release', 'build/release/win_amd64', 'dist')) {
        if (Test-Path -LiteralPath $directory) {
            $item = Get-Item -LiteralPath $directory -Force
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "Build or output path is a link: $directory"
            }
        }
    }
    if (Test-Path -LiteralPath $app) {
        if ((Resolve-Path -LiteralPath $app).Path -ne [IO.Path]::GetFullPath($app)) {
            throw 'Unexpected application build path.'
        }
        Remove-Item -LiteralPath $app -Recurse -Force
    }
    if (Test-Path -LiteralPath $manifestPath) { Remove-Item -LiteralPath $manifestPath }

    $previousIndex = $env:PIP_NO_INDEX
    $previousWheels = $env:PIP_FIND_LINKS
    try {
        if ($WheelDirectory) {
            $env:PIP_FIND_LINKS = ([uri](Resolve-Path -LiteralPath $WheelDirectory).Path).AbsoluteUri
            $env:PIP_NO_INDEX = '1'
        }
        & $python setup.py build_apps "--build-base=$build"
        if ($LASTEXITCODE -ne 0) { throw "Panda3D build_apps failed ($LASTEXITCODE)." }
    } finally {
        $env:PIP_NO_INDEX = $previousIndex
        $env:PIP_FIND_LINKS = $previousWheels
    }

    $assets = Join-Path $root 'assets'
    $files = Get-ChildItem -LiteralPath $assets -File -Recurse
    foreach ($file in $files) {
        $relative = $file.FullName.Substring($assets.Length + 1)
        $copy = Join-Path (Join-Path $app 'assets') $relative
        if (!(Test-Path -LiteralPath $copy -PathType Leaf) -or
            (Get-FileHash -LiteralPath $file.FullName).Hash -ne
            (Get-FileHash -LiteralPath $copy).Hash) {
            throw "Missing or altered asset: $relative"
        }
    }
    foreach ($name in @('ObstacleRun.exe', 'panda3d.core.pyd', 'libpanda.dll',
                        'libpandagl.dll', 'libp3openal_audio.dll')) {
        if (!(Test-Path -LiteralPath (Join-Path $app $name) -PathType Leaf)) {
            throw "Missing runtime file: $name"
        }
    }
    & $python 'tools/verify_gpu_exports.py' (Join-Path $app 'ObstacleRun.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Missing discrete GPU preference in the packaged EXE.' }
    foreach ($name in @('records.json', 'records-route-08.json', 'campaign-save.json', 'settings.json')) {
        if (Test-Path -LiteralPath (Join-Path $app $name)) { throw "Private file in build: $name" }
    }

    & $compiler "/DBuildRoot=$build" 'installer.iss'
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed ($LASTEXITCODE)." }
    $filename = "ObstacleRun_Setup_$version.exe"
    $package = Get-Item -LiteralPath (Join-Path $dist $filename)
    if (!$package.Length) { throw 'The installer is empty.' }

    $catalog = Get-Content -Raw -LiteralPath 'assets/campaign/biomes.json' | ConvertFrom-Json
    $expectedLevels = @($catalog | ForEach-Object { $_.levels })
    $smokeRoot = Join-Path $build ("smoke-" + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $smokeRoot
    $originalAppData = $env:LOCALAPPDATA
    $originalProfile = $env:APPDATA
    try {
        $env:LOCALAPPDATA = $env:APPDATA = $smokeRoot
        foreach ($attempt in 1..2) {
            $profile = Join-Path $smokeRoot "run-$attempt"
            $safe = if ($attempt -eq 2) { ' --safe-render' } else { '' }
            $process = Start-Process -FilePath (Join-Path $app 'ObstacleRun.exe') `
                -ArgumentList "--smoke-test `"$profile`"$safe" -WorkingDirectory $smokeRoot `
                -WindowStyle Hidden -PassThru
            if (!$process.WaitForExit(120000)) {
                $process.Kill()
                throw "Packaged EXE timed out. Diagnostics: $smokeRoot"
            }
            if ($process.ExitCode -ne 0) {
                throw "Packaged EXE returned $($process.ExitCode). Diagnostics: $smokeRoot"
            }
            $report = Get-Content -Raw -LiteralPath (Join-Path $profile 'report.json') | ConvertFrom-Json
            if ($report.version -ne $version -or !$report.saves -or !$report.respawn -or
                !$report.calibrated -or !$report.renderer -or $report.safe_render -ne ($attempt -eq 2) -or
                ($report.levels -join ',') -ne ($expectedLevels -join ',')) {
                throw "Invalid packaged EXE report: $profile"
            }
            Write-Output "EXE smoke $attempt OK: $($report.levels.Count) levels; $($report.renderer); $($report.pipeline); $($report.preset)"
        }
    } finally {
        $env:LOCALAPPDATA = $originalAppData
        $env:APPDATA = $originalProfile
    }

    $currentCommit = git rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $currentCommit -ne $commit) { throw 'Source commit changed.' }
    $changes = git status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Source checkout changed during the build.' }
    $hash = (Get-FileHash -LiteralPath $package.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $filename" | Set-Content -LiteralPath (Join-Path $dist 'SHA256SUMS.txt') -Encoding Ascii
    [ordered]@{
        version = $version
        commit = $commit
        installer = $filename
        size = $package.Length
        sha256 = $hash
        levels = $report.levels
        renderer = $report.renderer
    } | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding UTF8
    Write-Output "$($package.FullName) ($($package.Length) bytes) SHA-256 $hash"
} finally {
    Pop-Location
}
