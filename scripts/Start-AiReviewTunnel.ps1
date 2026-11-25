$plink = 'C:\Program Files\PuTTY\plink.exe'
$health = Join-Path $PSScriptRoot 'Check-Tunnel.sh'
$origin = 'https://api.nhwwnhww.xyz/aireview/'
$log = Join-Path $PSScriptRoot 'tunnel-watchdog.log'

function Write-TunnelLog([string]$message) {
    Add-Content -LiteralPath $log -Value ('{0:o} {1}' -f (Get-Date), $message)
}

while ($true) {
    $tunnel = $null
    try {
        # Keep the existing authenticated destination and loopback-only forwarding.
        $arguments = '-batch -ssh -T -R 127.0.0.1:25566:127.0.0.1:80 -m "{0}" ubuntu@YOUR_SERVER_HOST' -f $health
        $tunnel = Start-Process -FilePath $plink -ArgumentList $arguments -PassThru -WindowStyle Hidden
        Write-TunnelLog ('Started dedicated Plink PID {0}' -f $tunnel.Id)
        $failures = 0

        # A child can remain connected after its remote listener disappears.
        # Probe from Windows as well as using the existing remote health command.
        while (-not $tunnel.WaitForExit(20000)) {
            try {
                $response = Invoke-WebRequest -Uri $origin -UseBasicParsing -TimeoutSec 8 -ErrorAction Stop
                if ($response.StatusCode -ne 200) { throw 'Origin did not return HTTP 200' }
                $failures = 0
            }
            catch {
                $failures++
                Write-TunnelLog ('Origin probe failed ({0}/3): {1}' -f $failures, $_.Exception.Message)
                if ($failures -ge 3) {
                    Write-TunnelLog ('Restarting dedicated Plink PID {0} after failed probes' -f $tunnel.Id)
                    break
                }
            }
        }
    }
    catch {
        Write-TunnelLog ('Tunnel supervisor error: {0}' -f $_.Exception.Message)
    }
    finally {
        # Kill only the process created by this iteration, never other SSH sessions.
        if ($null -ne $tunnel) {
            if (-not $tunnel.HasExited) {
                $tunnel.Kill()
                $tunnel.WaitForExit()
            }
            $tunnel.Dispose()
        }
    }
    Start-Sleep -Seconds 5
}
