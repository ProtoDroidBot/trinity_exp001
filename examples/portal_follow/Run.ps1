<#
.SYNOPSIS
Render, measure and package the ship-following fixed portal in native Trinity.
.EXAMPLE
.\Run.ps1 -Play
#>
[CmdletBinding()]
param(
    [string] $Workspace = (Join-Path $PSScriptRoot '../../..'),
    [string] $OutputDirectory,
    [string] $MediaPython,
    [string] $LegacyCapture,
    [switch] $Live,
    [switch] $Play
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $Workspace).Path
$scripts = (Resolve-Path -LiteralPath "$PSScriptRoot/../../tests/portal").Path
$check = Join-Path $root 'build/trinity-render-check'
$prefix = Join-Path $check 'installed/x64-windows-145-internal'
$module = Join-Path $check 'native/trinity/Windows/x64/v145'
$destiny = Join-Path $root 'build/mergehere-validation/native/Internal'
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root 'build/portal-follow' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
if ($LegacyCapture -and (Resolve-Path -LiteralPath $LegacyCapture).Path.TrimEnd('\','/') -eq $out.TrimEnd('\','/')) {
    throw 'Choose a different output directory so the saved pre-fix frames remain available for comparison.'
}
$null = New-Item -ItemType Directory -Force -Path $out
foreach ($required in @("$check/run-python.py", "$module/_trinity_dx11_internal.pyd",
    "$destiny/_destiny_internal.pyd", "$destiny/exefile_Internal.exe", "$destiny/_destiny_portal_probe.pyd",
    "$check/res/Graphics/Effect.dx11/Managed/Space/System/FixedPortal.sm_hi")) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Missing native prerequisite $required. See doc/fixed-portal.md in the Trinity checkout."
    }
}
$log = Join-Path $out 'native.log'
$compiler = "$check/shader/Release/ShaderCompiler.exe"
$effectDir = "$check/res/Graphics/Effect.dx11/Managed/Space/System"
$shaderInclude = "$PSScriptRoot/../../shaders/include/Carbon"
$sceneHeaders = @("$shaderInclude/System.fxh", "$shaderInclude/SpaceScene/PerSceneData.fxh")
foreach ($name in @('PortalFollowFixture','PortalFollowHull')) {
    $shader = "$scripts/follow-material/$name.fx"
    $inputs = @($shader) + $sceneHeaders
    if ($name -eq 'PortalFollowHull') { $inputs += "$shaderInclude/SpaceScene/PortalHullClip.fxh" }
    $newest = ($inputs | ForEach-Object { (Get-Item -LiteralPath $_ -ErrorAction Stop).LastWriteTimeUtc } |
        Sort-Object -Descending | Select-Object -First 1)
    foreach ($tier in @(@('hi', 4), @('lo', 3), @('depth', 5))) {
        $target = "$effectDir/$name.sm_$($tier[0])"
        if (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
            (Get-Item -LiteralPath $target).LastWriteTimeUtc -lt $newest) {
            if (-not (Test-Path -LiteralPath $compiler)) { throw "Missing Trinity shader compiler $compiler" }
            & $compiler /single /O3 /define SHADERMODEL $tier[1] /define PLATFORM 2 $shader $target
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $target)) { throw "Could not compile $target" }
        }
    }
}
$oldHost = $env:TRINITY_TEST_CWD
$env:TRINITY_TEST_CWD = (New-Item -ItemType Directory -Force -Path "$out/host").FullName
try {
    [IO.File]::WriteAllText($log, '')
    $liveOptions = @()
    if ($Live) { $liveOptions += '--live' }
    python "$check/run-python.py" "$scripts/native_follow_capture.py" "$check/res" $out `
        --dll-dir "$prefix/bin" --dll-dir "$prefix/lib" --dll-dir "$prefix/bin/python" `
        --dll-dir $module --dll-dir $destiny @liveOptions 2>&1 | Tee-Object -FilePath $log
    if ($LASTEXITCODE -ne 0 -or -not (Select-String -LiteralPath $log -SimpleMatch 'PASS native portal follow' -Quiet)) {
        throw "Native Trinity capture failed. See $log"
    }
} finally {
    if ($null -ne $oldHost) { $env:TRINITY_TEST_CWD = $oldHost }
    else { Remove-Item Env:TRINITY_TEST_CWD -ErrorAction SilentlyContinue }
}
python -B "$scripts/verify_follow.py" $out
if ($LASTEXITCODE -ne 0) { throw "Crossing verification failed. See $out" }
python -B "$scripts/verify_hull.py" $out
if ($LASTEXITCODE -ne 0) { throw "Ship visibility verification failed. See $out/hull-visibility.json" }
$splitPython = $MediaPython
if (-not $splitPython) {
    $local = "$root/build/portal-follow-tools/Scripts/python.exe"
    $splitPython = if (Test-Path -LiteralPath $local) { $local } else { 'python' }
}
$comparison = @()
if ($LegacyCapture) { $comparison = @('--legacy', (Resolve-Path -LiteralPath $LegacyCapture).Path) }
& $splitPython -B "$scripts/verify_split_hull.py" $out @comparison
if ($LASTEXITCODE -ne 0) { throw "Split hull silhouette verification failed. See $out/split-silhouette.json" }
& $splitPython -B "$PSScriptRoot/write_split_review.py" $out
if ($LASTEXITCODE -ne 0) { throw "Could not write the split hull close-up. Select a Python with Pillow using -MediaPython." }
python -B "$PSScriptRoot/write_replay.py" $out
if ($LASTEXITCODE -ne 0) { throw "Could not assemble the frame viewer." }
$encode = @{Capture = $out}
if ($MediaPython) { $encode.Python = $MediaPython }
& "$scripts/encode_follow.ps1" @encode
if ($LASTEXITCODE -ne 0) { throw "Video packaging failed. Raw frames and replay are in $out" }
Write-Host "Open $out/replay.html to play the native capture or step across either crossing."
if ($Play) { Start-Process -FilePath (Join-Path $out 'replay.html') }
