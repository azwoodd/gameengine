# PowerShell 7.4+ uses JSON Schema 2020-12. Validate examples without fetching packages.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    foreach ($pair in @(
        @('source','fixtures/golden/source.json'),
        @('collection','fixtures/golden/collection.json'),
        @('interior','fixtures/golden/interior.json'),
        @('world','sample_worlds/castlefield.world.json')
    )) {
        if (-not (Test-Json -Json (Get-Content $pair[1] -Raw) -SchemaFile "schemas/$($pair[0]).schema.json")) {
            throw "Schema mismatch in $($pair[1])"
        }
        Write-Output "PASS $($pair[0])"
    }
    # Synthetic lock values exercise shape only, never persisted as a real dependency.
    $record = @{ name='fixture'; source='https://example.invalid/fixture'; acquisition='git'
        resolved=('a' * 40); source_sha256=('0' * 64); submodules=@(); licence='fixture'
        toolchain='fixture'; crt='fixture'; options=@(); clean_build_evidence='fixture'; fixture_evidence='fixture' }
    $lock = @{ version=1; entries=@($record) } | ConvertTo-Json -Depth 6
    if (-not (Test-Json -Json $lock -SchemaFile schemas/dependency-lock.schema.json)) { throw 'Lock shape failed' }
    $bad = $lock.Replace(('0' * 64), 'invalid')
    if (Test-Json -Json $bad -SchemaFile schemas/dependency-lock.schema.json -ErrorAction SilentlyContinue) {
        throw 'Invalid dependency lock accepted'
    }
    Write-Output 'PASS lock example and invalid digest rejection'
} finally {
    Pop-Location
}
