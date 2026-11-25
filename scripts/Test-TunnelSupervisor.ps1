# Exercise one supervisor iteration without opening a connection or killing a process.
$source = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'Start-AiReviewTunnel.ps1')
$source = $source.Replace('$PSScriptRoot', "'" + $PSScriptRoot.Replace("'", "''") + "'")
foreach ($scenario in @('all-fail', 'recovery-then-fail')) {
    $script:probeCount = 0
    $script:messages = @()
    $script:child = [pscustomobject]@{ Id = 12345; HasExited = $false; Killed = $false }
    $script:child | Add-Member ScriptMethod WaitForExit { param($timeout) return $false }
    $script:child | Add-Member ScriptMethod Kill { $this.Killed = $true; $this.HasExited = $true }
    $script:child | Add-Member ScriptMethod Dispose { }

    function Start-Process {
        param($FilePath, $ArgumentList, [switch]$PassThru, $WindowStyle)
        return $script:child
    }
    function Invoke-WebRequest {
        param($Uri, [switch]$UseBasicParsing, $TimeoutSec, $ErrorAction)
        $script:probeCount++
        if ($scenario -eq 'recovery-then-fail' -and $script:probeCount -eq 2) {
            return [pscustomobject]@{ StatusCode = 200 }
        }
        throw 'Simulated unavailable origin'
    }
    function Add-Content {
        param($LiteralPath, $Value)
        $script:messages += $Value
    }
    function Start-Sleep { param($Seconds) throw 'TEST_ITERATION_FINISHED' }

    try { & ([scriptblock]::Create($source)) }
    catch { if ($_.Exception.Message -ne 'TEST_ITERATION_FINISHED') { throw } }

    $expected = if ($scenario -eq 'all-fail') { 3 } else { 5 }
    if ($script:probeCount -ne $expected -or -not $script:child.Killed) {
        throw "Failed $scenario : probes=$script:probeCount expected=$expected killed=$($script:child.Killed)"
    }
    if (-not ($script:messages -match 'Restarting dedicated Plink PID 12345')) {
        throw "Missing restart event for $scenario"
    }
    Write-Output "PASS: $scenario ($expected probes; only owned child terminated)"
}
