# Accept the previous launcher argument for existing commands and shortcuts.
param([switch] $Storefront)

$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) {
    throw 'The Python virtual environment is missing.'
}

if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'storefront/build/store.js'))) {
    throw 'The TypeScript build is missing. Run npm install and npm run build from the storefront folder.'
}

$previousPassword = [Environment]::GetEnvironmentVariable('ECOMMERCE_DB_PASSWORD', 'Process')
$password = Read-Host 'Local MySQL password' -AsSecureString

try {
    $env:ECOMMERCE_DB_PASSWORD = [Net.NetworkCredential]::new('', $password).Password
    & $python (Join-Path $PSScriptRoot 'storefront.py')
    if ($LASTEXITCODE -ne 0) {
        throw "The app exited with code $LASTEXITCODE."
    }
} finally {
    [Environment]::SetEnvironmentVariable('ECOMMERCE_DB_PASSWORD', $previousPassword, 'Process')
    $password.Dispose()
}
