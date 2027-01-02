# Inno Setup SignTool wrapper for compile-time Authenticode signing.
#
# ISCC invokes this script for the installer executable, the temporary setup
# copy and (with SignedUninstaller=yes) the uninstaller executable.
# The final argument ($f from Inno Setup) arrives already unquoted as FilePath.
#
# Secrets are inherited from environment variables, never passed on the
# command line (keeps PFX passwords out of process listings and ISCC logs):
#   L2D_SIGN_COMMAND, L2D_SIGN_PFX_BASE64, L2D_SIGN_PFX_PASSWORD,
#   L2D_SIGN_THUMBPRINT, L2D_SIGN_TIMESTAMP_URL
#
# Fail-closed: Mode is forced to 'required'; any failure exits non-zero so ISCC
# aborts the compile.

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$FilePath
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($FilePath) -or -not (Test-Path -LiteralPath $FilePath -PathType Leaf)) {
    Write-Host "    [FAIL] inno_sign: target file does not exist: $FilePath" -ForegroundColor Red
    exit 1
}

$params = @{
    Path = @($FilePath)
    Mode = 'required'
}
if (-not [string]::IsNullOrWhiteSpace($env:L2D_SIGN_COMMAND)) { $params['SignCommand'] = $env:L2D_SIGN_COMMAND }
if (-not [string]::IsNullOrWhiteSpace($env:L2D_SIGN_PFX_BASE64)) { $params['PfxBase64'] = $env:L2D_SIGN_PFX_BASE64 }
if ($null -ne $env:L2D_SIGN_PFX_PASSWORD) { $params['PfxPassword'] = $env:L2D_SIGN_PFX_PASSWORD }
if (-not [string]::IsNullOrWhiteSpace($env:L2D_SIGN_THUMBPRINT)) { $params['Thumbprint'] = $env:L2D_SIGN_THUMBPRINT }
if (-not [string]::IsNullOrWhiteSpace($env:L2D_SIGN_TIMESTAMP_URL)) { $params['TimestampUrl'] = $env:L2D_SIGN_TIMESTAMP_URL }

try {
    $global:LASTEXITCODE = 0
    & (Join-Path $PSScriptRoot 'sign_artifacts.ps1') @params
    if ($LASTEXITCODE -ne 0) {
        exit 1
    }
    exit 0
}
catch {
    Write-Host "    [FAIL] inno_sign failed for $FilePath : $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
