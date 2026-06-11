# ============================================================================
#  Lokale Transkription mit Sprecher-Erkennung - Installer
#  Legt eine isolierte Python-Umgebung an und installiert alles Noetige.
# ============================================================================

$ErrorActionPreference = "Stop"
$ProjectDir = $PSScriptRoot
Set-Location $ProjectDir

function Write-Step($msg)  { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)    { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Warn($msg)  { Write-Host "  [!]  $msg" -ForegroundColor Yellow }
function Write-Err($msg)   { Write-Host "  [X]  $msg" -ForegroundColor Red }

# PATH aus Registry neu laden (nach winget-Install, ohne PowerShell-Neustart)
function Update-PathFromRegistry {
    $machine = [System.Environment]::GetEnvironmentVariable("Path", "Machine")
    $user    = [System.Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

# Liefert die Python-Version (z.B. "Python 3.11.9") wenn eine taugliche 3.x da ist, sonst $null
function Get-PythonVersion {
    try {
        $pyver = (python --version 2>&1).ToString()
        if ($pyver -match "Python 3\.(\d+)\.") { return $pyver }
    } catch {}
    return $null
}

Write-Host @"
============================================================
  Lokale Transkription mit Sprecher-Erkennung
  Installer
============================================================
"@ -ForegroundColor White

# ----------------------------------------------------------------------------
# 1. Voraussetzungen pruefen
# ----------------------------------------------------------------------------
Write-Step "Voraussetzungen pruefen"
$problems = @()

# Python
$pyver = Get-PythonVersion
if ($pyver) {
    if ($pyver -match "Python 3\.(1[0-3])\.") {
        Write-Ok "$pyver gefunden"
    } else {
        Write-Warn "$pyver gefunden - empfohlen ist Python 3.11. Kann funktionieren, ist aber ungetestet."
    }
} else {
    # Kein Python -> automatisch per winget installieren (Python.Python.3.11,
    # exakt 3.11 weil PyTorch cu124-Wheels nur bis Python 3.13 existieren).
    Write-Warn "Python nicht gefunden."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $ans = Read-Host "Python 3.11 jetzt automatisch per winget installieren? (j/n)"
        if ($ans -match '^[jyJY]') {
            Write-Step "Python 3.11 per winget installieren"
            winget install --id Python.Python.3.11 -e --source winget `
                --accept-package-agreements --accept-source-agreements
            Update-PathFromRegistry
            $pyver = Get-PythonVersion
            if ($pyver) {
                Write-Ok "$pyver installiert"
            } else {
                $problems += "Python wurde installiert, ist aber noch nicht im PATH. Bitte dieses Fenster schliessen und install.bat erneut starten."
            }
        } else {
            $problems += "Python 3.11 fehlt."
        }
    } else {
        $problems += "Python 3.11 fehlt und winget ist nicht verfuegbar (Windows 10 1809+ noetig)."
    }
}

# FFmpeg
$ffmpegOk = $false
try {
    ffmpeg -version *> $null
    Write-Ok "FFmpeg gefunden"
    $ffmpegOk = $true
} catch {}
if (-not $ffmpegOk) {
    Write-Warn "FFmpeg nicht gefunden."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $ans = Read-Host "FFmpeg jetzt automatisch per winget installieren? (j/n)"
        if ($ans -match '^[jyJY]') {
            Write-Step "FFmpeg per winget installieren"
            winget install --id Gyan.FFmpeg -e --source winget `
                --accept-package-agreements --accept-source-agreements
            Update-PathFromRegistry
            try { ffmpeg -version *> $null; Write-Ok "FFmpeg installiert" }
            catch { $problems += "FFmpeg wurde installiert, ist aber noch nicht im PATH. Bitte dieses Fenster schliessen und install.bat erneut starten." }
        } else {
            $problems += "FFmpeg fehlt."
        }
    } else {
        $problems += "FFmpeg fehlt und winget ist nicht verfuegbar."
    }
}

# NVIDIA-GPU
try {
    nvidia-smi *> $null
    Write-Ok "NVIDIA-GPU erkannt"
} catch {
    Write-Warn "Keine NVIDIA-GPU erkannt. Laeuft dann auf der CPU - deutlich langsamer, kleineres Modell."
}

if ($problems.Count -gt 0) {
    Write-Host ""
    Write-Err "Es fehlen Voraussetzungen:"
    foreach ($p in $problems) { Write-Host "       - $p" -ForegroundColor Red }
    Write-Host @"

Manuell installieren (per winget), dann install.bat erneut starten:

  Python 3.11 :  winget install --id Python.Python.3.11 -e
  FFmpeg      :  winget install --id Gyan.FFmpeg -e

Danach dieses Fenster schliessen und install.bat neu starten
(PATH wird sonst nicht uebernommen).

"@ -ForegroundColor Yellow
    Read-Host "Enter zum Beenden"
    exit 1
}

# ----------------------------------------------------------------------------
# 2. venv anlegen
# ----------------------------------------------------------------------------
Write-Step "Isolierte Python-Umgebung (venv) anlegen"
if (Test-Path "$ProjectDir\venv") {
    Write-Ok "venv existiert bereits - wird wiederverwendet"
} else {
    python -m venv venv
    Write-Ok "venv angelegt"
}

$py = "$ProjectDir\venv\Scripts\python.exe"

# ----------------------------------------------------------------------------
# 3. Pakete installieren
# ----------------------------------------------------------------------------
Write-Step "pip aktualisieren"
& $py -m pip install --upgrade pip --quiet
Write-Ok "pip aktuell"

Write-Step "PyTorch mit CUDA installieren (kann einige Minuten dauern, ~2.5 GB)"
& $py -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
Write-Ok "PyTorch installiert"

Write-Step "Restliche Pakete installieren (whisperX, pyannote, Resemblyzer, Gradio)"
& $py -m pip install -r "$ProjectDir\requirements.txt"
Write-Ok "Alle Pakete installiert"

# ----------------------------------------------------------------------------
# 4. HuggingFace-Token einrichten
# ----------------------------------------------------------------------------
Write-Step "HuggingFace-Token einrichten"
Write-Host @"
Fuer die Sprecher-Trennung (Diarization) wird ein kostenloser
HuggingFace-Token benoetigt, und der Zugang zu zwei Modellen muss
einmalig freigeschaltet werden:

  1. Account anlegen:    https://huggingface.co/join
  2. Token erstellen:    https://huggingface.co/settings/tokens  (Typ: Read)
  3. Modell-Zugang freischalten (jeweils 'Agree' klicken):
       https://huggingface.co/pyannote/speaker-diarization-community-1
       https://huggingface.co/pyannote/segmentation-3.0

"@ -ForegroundColor White

$token = Read-Host "HuggingFace-Token hier einfuegen (oder leer lassen und spaeter nachtragen)"
if ($token.Trim().Length -gt 0) {
    Set-Content -Path "$ProjectDir\hf_token.txt" -Value $token.Trim() -Encoding ASCII -NoNewline
    Write-Ok "Token gespeichert in hf_token.txt"
} else {
    Write-Warn "Kein Token gespeichert. Vor dem ersten Lauf hf_token.txt anlegen oder beim Start eingeben."
}

# ----------------------------------------------------------------------------
# Fertig
# ----------------------------------------------------------------------------
Write-Host @"

============================================================
  Installation abgeschlossen.

  Starten mit Doppelklick auf:  start.bat

  Beim ersten Start werden ~3-4 GB Modelle heruntergeladen
  (einmalig, danach offline). Bitte etwas Geduld.
============================================================

"@ -ForegroundColor Green
Read-Host "Enter zum Beenden"
