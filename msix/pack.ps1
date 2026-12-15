<#
  Builds the Microsoft Store package, dist\Qass.msix, from the folder build.

    python tools\build.py store      makes dist\Qass\ (do this first)
    .\msix\pack.ps1                  packs it into dist\Qass.msix
    .\msix\pack.ps1 -Register        installs it on this PC for testing instead of packing
                                     (needs Developer Mode: Settings > System > For developers)

  The Store signs the package itself, so nothing here needs a certificate.
#>
param(
    [string]$Dir = "dist\Qass",
    [string]$Out = "dist",
    [switch]$Register
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

# Store versions have four parts and the last one must be 0: 1.0.0 -> 1.0.0.0
$m = (Select-String -Path qass\__init__.py -Pattern '__version__ = "(\d+)\.(\d+)\.(\d+)"' | Select-Object -First 1).Matches[0]
$version = "{0}.{1}.{2}.0" -f $m.Groups[1].Value, $m.Groups[2].Value, $m.Groups[3].Value

if (-not (Test-Path (Join-Path $Dir "Qass.exe"))) { throw "$Dir\Qass.exe not found: run 'python tools\build.py store' first." }

$layout = Join-Path $Out "msix-layout"
Remove-Item -Recurse -Force $layout -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force (Join-Path $layout "Assets") | Out-Null
Copy-Item (Join-Path $Dir "*") $layout -Recurse
Copy-Item "msix\Assets\*.png" (Join-Path $layout "Assets")
(Get-Content "msix\AppxManifest.xml" -Raw).Replace("@VERSION@", $version) |
    Set-Content (Join-Path $layout "AppxManifest.xml") -Encoding utf8

if ($Register) {
    Add-AppxPackage -Register (Resolve-Path (Join-Path $layout "AppxManifest.xml"))
    Write-Host "Installed Qass $version for testing. Find it in the Start menu."
    Write-Host "Remove it later in Settings > Apps, or: Get-AppxPackage MohammedIB.Qass | Remove-AppxPackage"
    return
}

$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1
if (-not $makeappx) { throw "makeappx.exe not found: install the Windows SDK." }
& $makeappx.FullName pack /d $layout /p (Join-Path $Out "Qass.msix") /o
if ($LASTEXITCODE -ne 0) { throw "makeappx failed" }
Write-Host "Made $Out\Qass.msix (version $version)"
