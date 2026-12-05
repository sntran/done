param(
  [Parameter(Mandatory = $true)][string]$Bundle,
  [string]$Report = 'windows-validation.json'
)
$ErrorActionPreference = 'Stop'
$Bundle = (Resolve-Path $Bundle).Path
$artifact = Join-Path $Bundle 'done.com'
$spec = Get-Content -Raw (Join-Path $Bundle 'cases.json') | ConvertFrom-Json
$linux = Get-Content -Raw (Join-Path $Bundle 'linux-result.json') | ConvertFrom-Json
$digest = (Get-FileHash -Algorithm SHA256 $artifact).Hash.ToLowerInvariant()
if ($digest -ne $spec.artifact_sha256) { throw 'Windows artifact differs from Linux-qualified bytes' }
$temporary = Join-Path ([IO.Path]::GetTempPath()) ('done-ci-' + [Guid]::NewGuid())
[void][IO.Directory]::CreateDirectory($temporary)
$runs = @()
try {
  foreach ($case in $spec.cases) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $artifact
    foreach ($argument in $case.arguments) { $start.ArgumentList.Add([string]$argument) }
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [Text.Encoding]::UTF8
    $start.StandardErrorEncoding = [Text.Encoding]::UTF8
    $cache = Join-Path $temporary 'cache'
    $start.Environment['DENO_DIR'] = ($cache -replace '\\', '/' -replace '^([A-Za-z]):/', '/$1/')
    $start.Environment['DENO_NO_UPDATE_CHECK'] = '1'
    $start.Environment['NO_COLOR'] = '1'
    $start.Environment['RUST_BACKTRACE'] = '1'
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $start
    try {
      [void]$process.Start()
      $stdout = $process.StandardOutput.ReadToEndAsync()
      $stderr = $process.StandardError.ReadToEndAsync()
      $finished = $process.WaitForExit(30000)
      if (-not $finished) { $process.Kill($true); $process.WaitForExit() }
      $output = $stdout.Result.Replace("`r`n", "`n")
      $good = $finished -and $process.ExitCode -eq 0 -and $output -ceq $case.expected
      $runs += [ordered]@{
        case = $case.name; arguments = $case.arguments; started = $true
        timed_out = (-not $finished); exit = $process.ExitCode
        stdout = $output; stderr = $stderr.Result; passed = $good
      }
    } catch {
      $good = $false
      $runs += [ordered]@{ case = $case.name; started = $false; error = $_.Exception.Message; passed = $false }
    } finally { $process.Dispose() }
    Write-Host "$($case.name): $good"
    if (-not $good) {
      if ($env:GITHUB_ACTIONS -eq 'true') {
        $message = ($runs[-1] | ConvertTo-Json -Depth 8 -Compress).Replace('%', '%25').Replace("`r", '%0D').Replace("`n", '%0A')
        Write-Host "::error::$message"
      }
      break
    }
  }
} finally { Remove-Item -Recurse -Force $temporary }
$unchanged = (Get-FileHash -Algorithm SHA256 $artifact).Hash.ToLowerInvariant() -eq $digest
$passed = $unchanged -and $runs.Count -eq $spec.cases.Count -and @($runs | Where-Object { -not $_.passed }).Count -eq 0
$result = [ordered]@{
  platform = 'windows-x86_64'; artifact_sha256 = $digest; unchanged = $unchanged
  fresh_cache = $true; runs = $runs; passed = $passed
  linux_smoke_passed = $linux.passed; source_commit = $env:GITHUB_SHA
}
$result | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 $Report
Get-Content -Raw $Report | Write-Host
if ($passed -and $env:GITHUB_ACTIONS -eq 'true') {
  Write-Host "::notice::Windows $($runs.Count)/$($spec.cases.Count) passed; SHA-256 $digest; Linux smoke passed: $($linux.passed)"
}
if (-not $passed) { exit 1 }
