param([Parameter(Mandatory=$true)][string]$Bundle, [string]$Report='windows-abi.json')
$ErrorActionPreference='Stop'
$Bundle=(Resolve-Path $Bundle).Path
$cases=Get-Content -Raw (Join-Path $Bundle 'abi-cases.json') | ConvertFrom-Json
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
$passed=$cases.Count -eq 3 -and $runs.Count -eq $cases.Count -and @($runs | Where-Object {-not $_.passed}).Count -eq 0
@{platform='windows-x86_64';scope='Rust ABI diagnostics, separate from full runtime';runs=$runs;passed=$passed;
  source_commit=$env:GITHUB_SHA} | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 $Report
Get-Content -Raw $Report | Write-Host
if (-not $passed) {exit 1}
