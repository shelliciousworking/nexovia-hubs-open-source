# Run only in a dedicated local recovery shell. Nothing is printed or persisted.
[CmdletBinding()]
param([string]$Path = (Join-Path $env:USERPROFILE 'NexoviaVaultRecovery.dpapi'))
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$keys = @('NEXOVIA_VAULT_KEY','NEXOVIA_VAULT_VALIDATION','NEXOVIA_VAULT_CHECK')
foreach ($key in $keys) {
    if ([Environment]::GetEnvironmentVariable($key,'Process')) {
        throw 'Use an empty recovery shell to avoid mixing environments.'
    }
}
$raw = [Security.Cryptography.ProtectedData]::Unprotect(
    [IO.File]::ReadAllBytes($Path),$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
try {
    $values = ConvertFrom-Json -InputObject ([Text.Encoding]::UTF8.GetString($raw))
    foreach ($key in $keys) {
        if ($values.$key -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid recovery file.' }
    }
    $sha = [Security.Cryptography.SHA256]::Create()
    $pair = [Text.Encoding]::ASCII.GetBytes($values.NEXOVIA_VAULT_KEY+':'+$values.NEXOVIA_VAULT_VALIDATION)
    try {
        $check = [BitConverter]::ToString($sha.ComputeHash($pair)).Replace('-','').ToLowerInvariant()
        if ($check -cne $values.NEXOVIA_VAULT_CHECK) { throw 'Invalid recovery file.' }
    } finally {
        $sha.Dispose()
        [Array]::Clear($pair,0,$pair.Length)
    }
    foreach ($key in $keys) {
        [Environment]::SetEnvironmentVariable($key,$values.$key,'Process')
    }
    Write-Output 'Recovery parameters verified and loaded for this process only.'
} finally {
    [Array]::Clear($raw,0,$raw.Length)
}
