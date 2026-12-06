<# Capture both mouths using the prepared Windows Carbon DX11 build. #>
[CmdletBinding()]
param([string]$Workspace=(Join-Path $PSScriptRoot '../../..'),
      [string]$Trajectory, [string]$OutputDirectory)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Workspace).Path
$check=Join-Path $root 'build/trinity-render-check'
$prefix="$check/installed/x64-windows-145-internal"
$mod="$check/native/trinity/Windows/x64/v145"
$destiny="$root/build/mergehere-validation/native/Internal"
if (-not $Trajectory) { $Trajectory="$root/build/portal-voxel-cut/trajectory.json" }
if (-not $OutputDirectory) { $OutputDirectory="$root/build/voxel-portal-close/native" }
$out=(New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
$traj=(Resolve-Path -LiteralPath $Trajectory).Path
$effects="$check/res/Graphics/Effect.dx11/Managed/Space/System"
$compiler="$check/shader/Release/ShaderCompiler.exe"
foreach ($shader in @("$PSScriptRoot/VoxelSurface.fx","$PSScriptRoot/VoxelPatch.fx",
                      "$PSScriptRoot/../../tests/portal/follow-material/PortalFollowFixture.fx")) {
    $src=Get-Item -LiteralPath $shader
    foreach ($tier in @(@('hi',4),@('lo',3),@('depth',5))) {
        $target="$effects/$($src.BaseName).sm_$($tier[0])"
        $headers=@((Get-Item -LiteralPath "$PSScriptRoot/../../shaders/include/Carbon/System.fxh").LastWriteTimeUtc,
                   (Get-Item -LiteralPath "$PSScriptRoot/../../shaders/include/Carbon/SpaceScene/PerSceneData.fxh").LastWriteTimeUtc,
                   $src.LastWriteTimeUtc)
        if (-not (Test-Path -LiteralPath $target) -or (Get-Item -LiteralPath $target).LastWriteTimeUtc -lt ($headers | Sort-Object -Descending)[0]) {
            & $compiler /single /O3 /define SHADERMODEL $tier[1] /define PLATFORM 2 $src.FullName $target
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $target)) { throw "Failed to build $target" }
        }
    }
}
$old=$env:TRINITY_TEST_CWD
try {
    $env:TRINITY_TEST_CWD=(New-Item -ItemType Directory -Force "$out/host").FullName
    python "$check/run-python.py" "$PSScriptRoot/capture.py" "$check/res" $traj $out `
        --dll-dir "$prefix/bin" --dll-dir "$prefix/lib" --dll-dir "$prefix/bin/python" `
        --dll-dir $mod --dll-dir $destiny 2>&1 | Tee-Object -FilePath "$out/native.log"
    if ($LASTEXITCODE -ne 0 -or -not (Select-String -LiteralPath "$out/native.log" -SimpleMatch 'PASS native voxel capture' -Quiet)) {
        throw "Native voxel capture failed. See $out/native.log"
    }
} finally {
    $env:TRINITY_TEST_CWD=$old
}
