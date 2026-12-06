param(
    [Parameter(Mandatory=$true)][string]$Capture,
    [string]$Python
)
$ErrorActionPreference = 'Stop'
if (!$Python) {
    $local = Join-Path $PSScriptRoot '../../../build/portal-follow-tools/Scripts/python.exe'
    $Python = if (Test-Path -LiteralPath $local) { (Resolve-Path $local).Path } else { 'python' }
}
& $Python -c "import av; from PIL import Image; av.codec.Codec('libx264', 'w')"
if ($LASTEXITCODE) { throw 'Select a Python environment with Pillow and PyAV with libx264 using -Python.' }
& $Python (Join-Path $PSScriptRoot 'encode_follow.py') (Resolve-Path -LiteralPath $Capture).Path
exit $LASTEXITCODE

