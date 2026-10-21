<#
    Make one till able to take a fingerprint, and keep taking them after a
    reboot.

    WHY THIS EXISTS

    Several separate things have to be true before a claim can carry a print,
    they are installed by different parties, and from inside RX5000 every one
    of those failures used to look identical: no reader. This script states
    which is missing, fixes the ones that are ours, and says exactly what to
    download for the ones that are not.

        1  the reader's own Windows driver          SecuGen's, or Windows Update
        2  SecuGen's WebAPI service (SgiBioSrv)     theirs, licensed per machine
        3  the RX5000 device agent, started with
           BIOMETRIC_DRIVER=secugen                 ours, and this does it

    THE INSTALLED APP NO LONGER NEEDS STEP 3 FOR A FINGERPRINT.

    It reads SecuGen's service itself, so steps 1 and 2 are the whole of what
    a pharmacy installs for the reader, and the licence key is typed into This
    Till rather than into a file. Step 3 is still worth doing on a till with a
    receipt printer, a label printer or a cash drawer on it, because those are
    the agent's and always were - and it is what lets a browser tab take a
    print in development.

    WHAT IT CHANGES ON THE MACHINE

    An .env file beside the agent, a scheduled task that starts the agent at
    logon, and nothing else. It installs no driver by itself: SecuGen's
    installers are licensed downloads and a script that fetched them silently
    would be a script that installs the wrong version on a till somebody is
    trying to serve a patient from. Run it again as often as you like - every
    step checks before it acts.

    USAGE

        powershell -ExecutionPolicy Bypass -File setup-till.ps1
        powershell -ExecutionPolicy Bypass -File setup-till.ps1 -License <key>
        powershell -ExecutionPolicy Bypass -File setup-till.ps1 -Check

    -Check reports and changes nothing, which is what a support call wants.
#>
[CmdletBinding()]
param(
    # SecuGen's WebAPI licence string for this machine. Their service runs
    # unlicensed for sixty days and then refuses every capture, which is the
    # failure that looks like a broken reader two months after installation.
    [string]$License = "",
    # Where the WebAPI answers, for a service somebody has moved. Left empty,
    # this script reads the port out of SecuGen's own Run entry and then tries
    # the ports their service is known to use, which is what the app does.
    [string]$WebApi = "",
    # Report only.
    [switch]$Check,
    # Do not register the logon task.
    [switch]$NoAutoStart
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$envFile = Join-Path $here ".env"
$taskName = "RX5000 device agent"

function Say([string]$text) { Write-Host "  $text" }
function Good([string]$text) { Write-Host "  OK   $text" -ForegroundColor Green }
function Miss([string]$text) { Write-Host "  TODO $text" -ForegroundColor Yellow }
function Bad([string]$text) { Write-Host "  NO   $text" -ForegroundColor Red }

Write-Host ""
Write-Host "RX5000 - the fingerprint reader on this till" -ForegroundColor Cyan
Write-Host ("  " + $env:COMPUTERNAME + " / " + $env:USERNAME)
Write-Host ""

# ---------------------------------------------------------------- 1  the reader
# SecuGen's USB vendor id. Every Hamster and every Hamster Pro answers to it,
# so this is "is a SecuGen reader plugged in", not "is it the model we expect".
Write-Host "1. The reader itself"
$readers = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
    Where-Object { $_.InstanceId -like "*VID_1162*" })
if ($readers.Count -eq 0) {
    Miss "No SecuGen reader is plugged into this machine."
    Say  "Plug it into a USB port directly, not through a hub with a printer"
    Say  "on it, and run this again."
} else {
    foreach ($r in $readers) {
        if ($r.Status -eq "OK") { Good ($r.FriendlyName + " (" + $r.Status + ")") }
        else {
            Bad ($r.FriendlyName + " (" + $r.Status + ")")
            Say "Windows sees the device and has no driver for it. Let Windows"
            Say "Update finish, or install SecuGen's WBF driver:"
            Say "  https://secugen.com/download"
        }
    }
}

# ------------------------------------------------------------- 2  their service
# What actually reads the sensor, for the app and for the agent alike.
#
# IT IS NOT A WINDOWS SERVICE, whatever the name says. SecuGen's installer puts
# it in the machine's Run key - "sgibiosrv.exe -s -p:8443" - so it starts when
# somebody logs in, and `Get-Service SgiBioSrv` finds nothing at all on a till
# where it is installed and running happily. That check is what this script
# used to make, so it reported a working till as having no service.
#
# The Run command also carries the port, which is the one place on the machine
# that states it: their manual says 8000, the build they ship today uses 8443.
Write-Host ""
Write-Host "2. SecuGen's WebAPI service"
$exe = Join-Path $env:ProgramFiles "SecuGen\SgiBioSrv\sgibiosrv.exe"
$runKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
$runCmd = ""
try {
    $runCmd = [string](Get-ItemProperty -Path $runKey -Name "SgiBioSrv" `
        -ErrorAction Stop).SgiBioSrv
} catch { $runCmd = "" }
$port = ""
if ($runCmd -match "-p:(\d+)") { $port = $Matches[1] }

if (-not (Test-Path $exe) -and $runCmd -eq "") {
    Miss "SecuGen's WebAPI (SgiBioSrv) is not installed on this machine."
    Say  "It is a free download and the reader cannot be read without it:"
    Say  "  https://webapi.secugen.com"
    Say  "Install it, then run this again. It is licensed per domain and runs"
    Say  "for sixty days without a key - pass -License <key> here once you have"
    Say  "one, or captures start failing two months in."
} else {
    Good ("Installed: " + $exe)
    if ($port -ne "") { Say ("Its Run entry asks for port " + $port + ".") }
    $proc = @(Get-Process -Name "sgibiosrv" -ErrorAction SilentlyContinue)
    if ($proc.Count -eq 0) {
        if ($Check) {
            Miss "It is installed and not running. It starts at logon."
        } elseif (Test-Path $exe) {
            Say "Starting it."
            $startArgs = @("-s")
            if ($port -ne "") { $startArgs += ("-p:" + $port) }
            Start-Process -FilePath $exe -ArgumentList $startArgs -WindowStyle Hidden
            Start-Sleep -Seconds 3
            $proc = @(Get-Process -Name "sgibiosrv" -ErrorAction SilentlyContinue)
        }
    }
    if ($proc.Count -gt 0) { Good "It is running." }
    else { Bad "It would not start. Sign out and in again, which is when its Run entry fires." }

    # Does it actually answer? Running and not answering is the same symptom at
    # a counter as not installed, and the three are fixed differently.
    try {
        # Their certificate is for SGWEBAPI, signed by their own authority; the
        # call does not leave the machine, so this does what the app does and
        # ignores the chain.
        Add-Type @"
using System.Net;
using System.Security.Cryptography.X509Certificates;
public class RX5000TrustLoopback {
    public static void Allow() {
        ServicePointManager.ServerCertificateValidationCallback =
            delegate { return true; };
    }
}
"@ -ErrorAction SilentlyContinue
        [RX5000TrustLoopback]::Allow()
        # The same four fields the app sends, and no others: a probe that asks
        # for something different from the real call can pass where the real
        # call fails. Quality is not one of their documented parameters.
        $body = "Timeout=1&TemplateFormat=ISO&FakeDetection=0&ImageWSQRate=0"
        # Whatever was asked for, then the port its own Run entry names, then
        # the two their service is known to use. Exactly what the app tries.
        $tries = @()
        foreach ($u in @($WebApi,
                         $(if ($port -ne "") { "https://localhost:" + $port } else { "" }),
                         "https://localhost:8443", "https://localhost:8000",
                         "http://localhost:8000")) {
            if ($u -ne "" -and $tries -notcontains $u) { $tries += $u }
        }
        $answered = ""
        foreach ($uri in $tries) {
            try {
                # THE ORIGIN HEADER IS NOT OPTIONAL: their licence is per
                # domain, so without one the service answers 10004 and never
                # looks at the sensor.
                $answer = Invoke-RestMethod -Method Post -Uri ($uri + "/SGIFPCapture") `
                    -Headers @{ "Origin" = "https://localhost" } `
                    -Body $body -ContentType "application/x-www-form-urlencoded" `
                    -TimeoutSec 10
            } catch {
                Say ("Nothing at " + $uri)
                continue
            }
            $answered = $uri
            # 0 is a print in one millisecond, which will not happen; 54 is "no
            # finger yet", which is exactly what a healthy idle reader says.
            if ($answer.ErrorCode -eq 0 -or $answer.ErrorCode -eq 54) {
                Good ("The service answered at " + $uri + " and has the reader" +
                      " (ErrorCode " + $answer.ErrorCode + ").")
            } elseif ($answer.ErrorCode -eq 55) {
                Miss ("The service answered at " + $uri + " and no reader is" +
                      " plugged into this till (ErrorCode 55).")
            } elseif ($answer.ErrorCode -eq 10004) {
                Bad ("The service refused the call for want of an origin" +
                     " header (10004). Report this - it is a fault in RX5000.")
            } else {
                Bad ("The service answered ErrorCode " + $answer.ErrorCode +
                     ". 10001 and 10002 are the licence; 10003 is a licence" +
                     " expired or mistyped.")
            }
            break
        }
        if ($answered -eq "") {
            Bad ("Nothing answered on this till at: " + ($tries -join ", "))
            Say "That is the service not running, not the reader. Sign out and in again."
        }
    } catch {
        Bad ("The port could not be tested: " + $_.Exception.Message)
    }
}

# ----------------------------------------------------------------- 3  our agent
Write-Host ""
Write-Host "3. The RX5000 device agent"
Say "Not needed for a fingerprint: the installed app reads the reader itself."
Say "It is for a receipt printer, a label printer or a cash drawer on this till."
$python = (Get-Command python -ErrorAction SilentlyContinue)
if ($null -eq $python) {
    Bad "Python is not on the PATH, so the agent cannot run on this machine."
    Say "Install Python 3.11 or later and tick 'Add python.exe to PATH'."
} else {
    Good ("Python at " + $python.Source)
}

# The agent reads its settings from the environment; an .env file beside it is
# how a till keeps them across reboots without anybody editing a shortcut.
$wanted = [ordered]@{
    "BIOMETRIC_DRIVER" = "secugen"
    # NH263's own word for the template they verify against, confirmed from
    # their consolidated specification: the sample claim carries ISO_19794_2.
    "BIOMETRIC_TEMPLATE_FORMAT" = "ISO"
}
# Only where somebody named one. Pinning the port that answered today is how a
# till stops reading its reader the day SecuGen's installer picks another.
if ($WebApi -ne "") { $wanted["BIOMETRIC_SECUGEN_URL"] = $WebApi }
if ($License -ne "") { $wanted["BIOMETRIC_LICENSE"] = $License }

if ($Check) {
    if (Test-Path $envFile) {
        Good (".env exists: " + $envFile)
        Get-Content $envFile | Where-Object { $_ -match "^BIOMETRIC_" } |
            ForEach-Object {
                # The licence is a secret and this output goes into support
                # emails, so it is reported as present and not printed.
                if ($_ -like "BIOMETRIC_LICENSE=*") { Say "BIOMETRIC_LICENSE=(set)" }
                else { Say $_ }
            }
    } else {
        Miss "No .env beside the agent, so it would start with no reader driver."
    }
} else {
    $lines = @()
    if (Test-Path $envFile) {
        # Anything already in there that is not ours is left exactly as it is.
        $lines = Get-Content $envFile | Where-Object {
            $_ -notmatch "^(BIOMETRIC_DRIVER|BIOMETRIC_SECUGEN_URL|BIOMETRIC_TEMPLATE_FORMAT|BIOMETRIC_LICENSE)="
        }
    }
    foreach ($k in $wanted.Keys) { $lines += ($k + "=" + $wanted[$k]) }
    Set-Content -Path $envFile -Value $lines -Encoding utf8
    Good ("Wrote " + $envFile)
    foreach ($k in $wanted.Keys) {
        if ($k -eq "BIOMETRIC_LICENSE") { Say "  BIOMETRIC_LICENSE=(set)" }
        else { Say ("  " + $k + "=" + $wanted[$k]) }
    }
    if (-not $wanted.Contains("BIOMETRIC_LICENSE")) {
        Say "No licence key given. SecuGen's service will capture for sixty"
        Say "days and then refuse; run this again with -License <key>."
    }
}

# A logon task rather than a service: the agent talks to a printer, a drawer and
# now a reader, all of which are the logged-on user's devices on Windows.
Write-Host ""
Write-Host "4. Starting with Windows"
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($Check -or $NoAutoStart) {
    if ($null -eq $task) { Miss "No logon task, so the agent starts by hand." }
    else { Good ("Registered: " + $taskName + " (" + $task.State + ")") }
} else {
    $agentPy = Join-Path $here "agent.py"
    if (-not (Test-Path $agentPy)) {
        Bad ("agent.py is not beside this script (" + $here + ").")
    } elseif ($null -eq $python) {
        Bad "No Python, so there is nothing to register."
    } else {
        # pythonw, so a till does not carry a console window all day.
        $exe = $python.Source -replace "python\.exe$", "pythonw.exe"
        if (-not (Test-Path $exe)) { $exe = $python.Source }
        $action = New-ScheduledTaskAction -Execute $exe `
            -Argument ('"' + $agentPy + '"') -WorkingDirectory $here
        $trigger = New-ScheduledTaskTrigger -AtLogOn
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -StartWhenAvailable `
            -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        Register-ScheduledTask -TaskName $taskName -Action $action `
            -Trigger $trigger -Settings $settings -Force | Out-Null
        Good ("Registered: " + $taskName)
        Say  "It starts at logon. Starting it now as well."
        Start-ScheduledTask -TaskName $taskName
        Start-Sleep -Seconds 3
    }
}

# ------------------------------------------------------------------- the proof
Write-Host ""
Write-Host "5. What the till can see"
try {
    $status = Invoke-RestMethod -Uri "http://127.0.0.1:9110/status" -TimeoutSec 5
    $bio = $status.biometric
    if ($null -eq $bio) {
        Bad "The agent is running and reports no biometric section at all."
        Say "That is an agent older than the reader. Update RX5000."
    } elseif ($bio.ready) {
        Good ("The agent has the reader: " + $bio.driver +
              " / " + $bio.device_id)
        Write-Host ""
        Write-Host "  Done. Open This Till in RX5000 and press Test the reader." `
            -ForegroundColor Green
    } else {
        Bad ("The agent cannot use the reader: " + $bio.message)
        Say "Fix whichever of 1 and 2 above is still TODO, then run this again."
    }
} catch {
    Bad ("The agent did not answer on http://127.0.0.1:9110 : " +
         $_.Exception.Message)
    Say "Start it by hand to see why:"
    Say ("  cd " + $here + " ; python agent.py")
    Say "The reader does not depend on this. If 1 and 2 above are OK, open"
    Say "This Till in the installed RX5000 and press Test the reader."
}
Write-Host ""
