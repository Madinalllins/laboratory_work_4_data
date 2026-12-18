param([ValidateSet('menu','check','all')][string]$Action = 'menu')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
$env:PYTHONIOENCODING = 'utf-8'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Create .venv and install requirements.txt first. See RUN_WINDOWS.md.'
}
if (-not $env:DATABASE_URL) {
    throw 'Set DATABASE_URL for the isolated workshop database. See RUN_WINDOWS.md.'
}
function Invoke-Lab {
    param([string[]]$LabArgs)
    & $python demo.py @LabArgs
    if ($LASTEXITCODE -ne 0) { throw "Lab check failed (exit $LASTEXITCODE)" }
}
if ($Action -ne 'menu') { Invoke-Lab -LabArgs @($Action); exit }
while ($true) {
    Write-Host @'
WARNING: 2, 3, 4 and 6 recreate users, products and orders in workshop.
1 - Check Python and PostgreSQL connection
2 - Balance: SELECT FOR UPDATE
3 - Balance: conditional UPDATE
4 - Last product: both strategies
5 - Apply migration and check constraints (after setup)
6 - Full verification (recreates workshop tables)
0 - Exit
'@
    $choice = Read-Host 'Select'
    if ($choice -eq '0') { break }
    try {
        switch ($choice) {
            '1' { Invoke-Lab -LabArgs @('check') }
            '2' { Invoke-Lab -LabArgs @('balance','--strategy','locking') }
            '3' { Invoke-Lab -LabArgs @('balance','--strategy','atomic') }
            '4' {
                Invoke-Lab -LabArgs @('stock','--strategy','locking')
                Invoke-Lab -LabArgs @('stock','--strategy','atomic')
            }
            '5' { Invoke-Lab -LabArgs @('migrate') }
            '6' { Invoke-Lab -LabArgs @('all') }
            default { Write-Host 'Choose 0-6' }
        }
    } catch { Write-Host $_ -ForegroundColor Red }
    Read-Host 'Press Enter to continue'
}
