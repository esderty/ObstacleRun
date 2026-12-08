param(
    [Parameter(Mandatory = $true)][string]$NotesFile
)

$ErrorActionPreference = 'Stop'
$notes = (Resolve-Path -LiteralPath $NotesFile).Path
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$repo = 'esderty/ObstacleRun'
Push-Location -LiteralPath $root
try {
    $gh = (Get-Command gh -CommandType Application).Source
    & $gh auth status --hostname github.com
    if ($LASTEXITCODE -ne 0) { throw 'Run gh auth login --hostname github.com --web.' }
    $origin = git remote get-url origin
    if ($LASTEXITCODE -ne 0 -or $origin -notmatch '^(https://github\.com/|git@github\.com:)esderty/ObstacleRun(\.git)?$') {
        throw 'Unexpected Git remote.'
    }
    $branch = git branch --show-current
    if ($LASTEXITCODE -ne 0 -or $branch -ne 'main') { throw 'Switch to main first.' }
    $changes = git status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Publish from a clean Git checkout.' }
    $commit = git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot determine the source commit.' }
    $source = Get-Content -Raw -LiteralPath 'src/settings.py'
    $version = [regex]::Match($source, '(?m)^VERSION = "(\d+(?:\.\d+){2,3})"').Groups[1].Value
    if (!$version) { throw 'Cannot determine the project version.' }
    $tag = "v$version"
    $manifest = Get-Content -Raw -LiteralPath "dist/release-$version.json" | ConvertFrom-Json
    $filename = "ObstacleRun_Setup_$version.exe"
    if ($manifest.commit -ne $commit -or $manifest.version -ne $version -or
        $manifest.installer -ne $filename) { throw 'Build the current commit first.' }
    $package = Get-Item -LiteralPath "dist/$filename"
    $hash = (Get-FileHash -LiteralPath $package.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $checksums = Get-Item -LiteralPath 'dist/SHA256SUMS.txt'
    if ($hash -ne $manifest.sha256 -or $package.Length -ne $manifest.size -or
        (Get-Content -LiteralPath $checksums.FullName) -cne "$hash  $filename") {
        throw 'Installer or checksum differs from the verified build.'
    }

    $oldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $gh release view $tag --repo $repo --json url 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { throw "Release $tag already exists." }
    } finally {
        $ErrorActionPreference = $oldPreference
    }
    $localTag = git tag --list $tag
    if ($LASTEXITCODE -ne 0) { throw 'Cannot check local tags.' }
    if ($localTag) {
        $target = git rev-parse "$tag^{commit}"
        if ($LASTEXITCODE -ne 0 -or $target -ne $commit) { throw "Local tag $tag points elsewhere." }
    }
    $remoteTag = git ls-remote origin "refs/tags/$tag" "refs/tags/$tag^{}"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot check remote tags.' }
    if ($remoteTag -and $remoteTag -notcontains "$commit`trefs/tags/$tag^{}" -and
        $remoteTag -notcontains "$commit`trefs/tags/$tag") { throw "Remote tag $tag points elsewhere." }

    git push origin refs/heads/main:refs/heads/main
    if ($LASTEXITCODE -ne 0) { throw 'Push of main failed.' }
    if (!$localTag -and $remoteTag) {
        git fetch origin "refs/tags/${tag}:refs/tags/$tag"
        if ($LASTEXITCODE -ne 0) { throw 'Cannot fetch the existing release tag.' }
    } elseif (!$localTag) {
        git tag -a $tag -m "Obstacle Run $tag"
        if ($LASTEXITCODE -ne 0) { throw 'Tag creation failed.' }
    }
    if (!$remoteTag) {
        git push origin "refs/tags/$tag"
        if ($LASTEXITCODE -ne 0) { throw 'Tag push failed.' }
    }
    $refs = git ls-remote origin refs/heads/main "refs/tags/$tag" "refs/tags/$tag^{}"
    if ($LASTEXITCODE -ne 0 -or $refs -notcontains "$commit`trefs/heads/main" -or
        ($refs -notcontains "$commit`trefs/tags/$tag^{}" -and
         $refs -notcontains "$commit`trefs/tags/$tag")) { throw 'Remote refs do not match the build.' }

    $releaseArgs = @('release', 'create', $tag, $package.FullName, $checksums.FullName,
                     '--repo', $repo, '--verify-tag', '--title', "Obstacle Run $version",
                     '--notes-file', $notes)
    if ([version]$version -lt [version]'1.0.0') { $releaseArgs += '--prerelease' }
    & $gh @releaseArgs
    if ($LASTEXITCODE -ne 0) { throw 'GitHub Release creation failed.' }
    $response = & $gh release view $tag --repo $repo --json url,assets,tagName,isPrerelease
    if ($LASTEXITCODE -ne 0) { throw 'Cannot verify uploaded assets.' }
    $release = $response | ConvertFrom-Json
    $asset = $release.assets | Where-Object name -EQ $filename
    if ($release.tagName -ne $tag -or $asset.size -ne $package.Length -or
        $release.assets.name -notcontains 'SHA256SUMS.txt' -or
        $release.isPrerelease -ne ([version]$version -lt [version]'1.0.0')) {
        throw 'Unexpected GitHub Release metadata or missing assets.'
    }
    Write-Output $release.url
} finally {
    Pop-Location
}
