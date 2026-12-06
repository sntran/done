param([Parameter(Mandatory=$true)][string]$Bundle, [string]$Report='windows-abi.json', [switch]$InventoryOnly)
$ErrorActionPreference='Stop'
$Bundle=(Resolve-Path $Bundle).Path
$cases=Get-Content -Raw (Join-Path $Bundle 'abi-cases.json') | ConvertFrom-Json
$linux=Get-Content -Raw (Join-Path $Bundle 'linux-result.json') | ConvertFrom-Json
$required=@('statfs-musl-buffer-boundary','socket-constants-errors-ipv4-ipv6','rust-error-strings','rust-thread-contention')
$crypto=@($linux.crypto_probe.results)
$inventoryGood=$linux.crypto_probe.passed -eq $true -and $crypto.Count -gt 0
foreach ($probe in $crypto) {
  $program=[IO.Path]::GetFileName($probe.artifact)
  $name=[IO.Path]::GetFileNameWithoutExtension($program)
  $required+= $name
  $matching=@($cases | Where-Object {$_.name -eq $name})
  if ($matching.Count -ne 1) { $inventoryGood=$false; continue }
  $case=$matching[0]
  if (-not $probe.passed -or $case.program -ne $program -or $case.sha256 -ne $probe.artifact_sha256 -or
      $case.field -ne 'passed' -or $case.expected -ne $true -or @($case.arguments).Count -ne 0) {
    $inventoryGood=$false
  }
}
$names=@($cases | ForEach-Object {$_.name})
$inventoryGood=$inventoryGood -and $cases.Count -eq $required.Count -and
  @($names | Select-Object -Unique).Count -eq $required.Count -and
  @($required | Where-Object {$_ -notin $names}).Count -eq 0
if ($InventoryOnly) {
  @{scope='diagnostic inventory only';required_cases=$required;passed=$inventoryGood} |
    ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 $Report
  if (-not $inventoryGood) {exit 1}
  exit 0
}
$runs=@()
foreach ($case in $cases) {
  $artifact=Join-Path $Bundle $case.program
  $start=[Diagnostics.ProcessStartInfo]::new()
  $start.FileName=$artifact
  foreach ($argument in $case.arguments) { $start.ArgumentList.Add([string]$argument) }
  $start.UseShellExecute=$false
  $start.RedirectStandardOutput=$true
  $start.RedirectStandardError=$true
  $process=[Diagnostics.Process]::new()
  $process.StartInfo=$start
  try {
    if ((Get-FileHash -Algorithm SHA256 $artifact).Hash.ToLowerInvariant() -ne $case.sha256) {
      throw 'ABI executable differs from Linux-verified bytes'
    }
    [void]$process.Start()
    $stdout=$process.StandardOutput.ReadToEndAsync()
    $stderr=$process.StandardError.ReadToEndAsync()
    $finished=$process.WaitForExit(30000)
    if (-not $finished) { $process.Kill($true); $process.WaitForExit() }
    $data=$null
    try { $data=$stdout.Result | ConvertFrom-Json } catch {}
    $unchanged=(Get-FileHash -Algorithm SHA256 $artifact).Hash.ToLowerInvariant() -eq $case.sha256
    $good=$finished -and $process.ExitCode -eq 0 -and $data.($case.field) -eq $case.expected -and $unchanged
    $runs+=@{case=$case.name;artifact_sha256=$case.sha256;started=$true;passed=$good;unchanged=$unchanged;
             timed_out=(-not $finished);exit=$process.ExitCode;stdout=$stdout.Result;stderr=$stderr.Result}
  } catch {
    $runs+=@{case=$case.name;artifact_sha256=$case.sha256;started=$false;passed=$false;error=$_.Exception.Message}
  } finally { $process.Dispose() }
  Write-Host "$($case.name): $($runs[-1].passed)"
  if (-not $runs[-1].passed -and $env:GITHUB_ACTIONS -eq 'true') {
    $message=($runs[-1] | ConvertTo-Json -Depth 8 -Compress).Replace('%','%25').Replace("`r",'%0D').Replace("`n",'%0A')
    Write-Host "::error::$message"
  }
}
$passed=$inventoryGood -and $runs.Count -eq $cases.Count -and @($runs | Where-Object {-not $_.passed}).Count -eq 0
@{platform='windows-x86_64';scope='ABI and crypto diagnostics, separate from full runtime';required_cases=$required;runs=$runs;passed=$passed;
  source_commit=$env:GITHUB_SHA} | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 $Report
Get-Content -Raw $Report | Write-Host
if (-not $passed) {exit 1}
