# MCOS01A container build: binaries are produced by Docker, never shipped in patches.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
docker version
if ($LASTEXITCODE -ne 0) { throw "docker version failed" }
docker build -f "$here\Dockerfile.build" -t mcos01-build $here
if ($LASTEXITCODE -ne 0) { throw "docker build failed" }
docker run --rm -v "${here}:/out" mcos01-build
if ($LASTEXITCODE -ne 0) { throw "docker run failed" }
Get-FileHash "$here\mc_smoke64.exe", "$here\mc_smoke32.exe" -Algorithm SHA256
