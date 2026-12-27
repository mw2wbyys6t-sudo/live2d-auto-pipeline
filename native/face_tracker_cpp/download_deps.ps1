# Windows PowerShell 5.1+ | pinned inference dependencies for the x64 tracker.
param([switch]$Offline)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$headers = Join-Path $PSScriptRoot 'third_party'
$native = Join-Path $PSScriptRoot 'build'
$models = Join-Path $project 'models\face'
$cache = Join-Path $project '.cache\desktop-bundle'
New-Item -ItemType Directory -Force -Path $headers,$native,$models,$cache | Out-Null

function Get-TrackerDigest([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
    } finally {
        $stream.Dispose()
        $sha.Dispose()
    }
}

function Get-PinnedTrackerResource([string]$Url, [string]$Path, [string]$Digest) {
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        if ((Get-TrackerDigest $Path) -eq $Digest) { return }
        throw "Unexpected file, left intact: $Path. Check its provenance before replacing it."
    }
    if ($Offline) { throw "Missing offline dependency: $Path" }
    $candidate = $Path + '.' + [Guid]::NewGuid().ToString('N') + '.partial'
    Invoke-WebRequest -Uri $Url -UseBasicParsing -OutFile $candidate
    if ((Get-TrackerDigest $candidate) -ne $Digest) {
        throw "Dependency failed SHA256 verification: $candidate"
    }
    Move-Item -LiteralPath $candidate -Destination $Path
}

# Use headers AND DLL from the same NuGet archive. Python's DirectML build
# provides a different C API version and must never be copied into this folder.
$package = Join-Path $cache 'onnxruntime-1.30.0-win-x64.nupkg'
Get-PinnedTrackerResource 'https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime/1.30.0/microsoft.ml.onnxruntime.1.30.0.nupkg' $package '30df119bd9164eaa187666d93147448fdd4a9a1a3caf83f1505daf7af2d1c5d2'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($package)
try {
    foreach ($entry in $archive.Entries) {
        if ($entry.FullName -match '^build/native/include/[a-zA-Z0-9_.-]+\.(h|hpp)$') {
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $headers $entry.Name), $true)
        }
    }
    $dll = $archive.GetEntry('runtimes/win-x64/native/onnxruntime.dll')
    $runtime = Join-Path $native 'onnxruntime.dll'
    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($dll, $runtime, $true)
} finally {
    $archive.Dispose()
}
if ((Get-TrackerDigest $runtime) -ne '7e39e2bdbba836d98071ef28620735ba36a47c554cf794585269aecc50fab0da') {
    throw 'Unexpected ONNX Runtime DLL.'
}
Get-PinnedTrackerResource 'https://raw.githubusercontent.com/nlohmann/json/v3.11.3/single_include/nlohmann/json.hpp' (Join-Path $headers 'json.hpp') '9bea4c8066ef4a1c206b2be5a36302f8926f7fdc6087af5d20b417d0cf103ea6'
Get-PinnedTrackerResource 'https://raw.githubusercontent.com/nothings/stb/master/stb_image.h' (Join-Path $headers 'stb_image.h') 'dfc2aadda6295f67f677587773f25e5bf8c8ad427ed0db7c518525c91e72e020'
Get-PinnedTrackerResource 'https://github.com/yakhyo/mediapipe-face-mesh-onnx/releases/download/weights/face_landmarker_Nx3x256x256.onnx' (Join-Path $models 'face_landmark_478.onnx') '111795f8703cdeb6d0c68a9f3cc966a0f23f8786bb00f4577a11f461fc4276ac'
Get-PinnedTrackerResource 'https://raw.githubusercontent.com/yakhyo/mediapipe-face-mesh-onnx/main/LICENSE' (Join-Path $models 'LICENSE-face478.txt') '5be6cf80c710a3ec4fc2c269119b00ba714c58acb3cb1e0225a86e3d0c37084b'
Get-PinnedTrackerResource 'https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx' (Join-Path $models 'face_detection_yunet_2023mar.onnx') '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
Write-Host '[ok] Tracker resources verified.'
