<#
TechParkHunter başlatıcı (Windows).
Arka ucu 127.0.0.1'de gizli pencerede başlatır, hazır olunca Edge/Chrome uygulama penceresi açar.
Zaten çalışıyorsa yalnız pencere açar. Pencere kapanınca başlattığı arka ucu durdurur.
Edge ya da Chrome yoksa varsayılan tarayıcı açılır ve arka uç çalışmaya devam eder.
-NoWindow: pencere açmadan arka ucu başlatır, sağlık denetimini yapar, adresi yazar ve durdurur (deneme).
#>
param([switch]$NoWindow)
$ErrorActionPreference = 'Stop'
# PowerShell 7'den başlatılınca devralınan modül yolu Windows PowerShell'de çekirdek modülleri bozar.
if ($PSVersionTable.PSEdition -eq 'Desktop') {
    $env:PSModulePath = (@(
        (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'WindowsPowerShell\Modules'),
        (Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules'),
        (Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\Modules')
    ) -join ';')
}
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Backend = Join-Path $Root 'backend'
# Setup.exe Python'u gömer (<uygulama>\python); zip/kaynak kurulumu uv sanal ortamını kullanır.
$Py = Join-Path $Root 'python\python.exe'
if (-not (Test-Path $Py)) { $Py = Join-Path $Backend '.venv\Scripts\python.exe' }

function Show-Message([string]$Text) {
    if ($NoWindow) { Write-Host $Text; return }
    try {
        Add-Type -AssemblyName PresentationFramework
        [void][System.Windows.MessageBox]::Show($Text, 'TechParkHunter')
    } catch { Write-Host $Text }
}

if (-not (Test-Path $Py)) {
    Show-Message "Kurulum tamamlanmamış. Önce Kur.cmd dosyasını çalıştır."
    exit 1
}

Set-Location $Backend
# Windows'ta Python varsayılan kodlaması cp1252/cp1254: Türkçe günlükler ve dosyalar UTF-8 kalsın.
$env:PYTHONUTF8 = '1'
# Eski backend/.env DATA_DIR değeri yerel uygulamaya taşınmaz: ortamda yoksa işletim sistemi varsayılanı.
if (-not $env:DATA_DIR) {
    $env:DATA_DIR = (& $Py -c "from app.config import default_data_dir; print(default_data_dir())").Trim()
}
New-Item -ItemType Directory -Force -Path $env:DATA_DIR | Out-Null
$Runtime = Join-Path $env:DATA_DIR 'server.json'
$Log = Join-Path $env:DATA_DIR 'techparkhunter.log'
$ErrLog = Join-Path $env:DATA_DIR 'techparkhunter.err.log'
$WindowProfile = Join-Path $env:DATA_DIR 'app_window'

function Test-Healthy([string]$Url) {
    try {
        $r = Invoke-RestMethod -Uri "$Url/health" -TimeoutSec 2 -UseBasicParsing
        return ($r.app -eq 'techparkhunter')
    } catch { return $false }
}

function Get-RuntimeUrl {
    if (-not (Test-Path $Runtime)) { return $null }
    try { return (Get-Content $Runtime -Raw | ConvertFrom-Json).url } catch { return $null }
}

function Find-Browser {
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),
        (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),
        (Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Google\Chrome\Application\chrome.exe'),
        (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe'),
        (Join-Path $env:LOCALAPPDATA 'Chromium\Application\chrome.exe')
    )
    foreach ($p in $candidates) { if ($p -and (Test-Path $p)) { return $p } }
    return $null
}

function Get-WindowProcesses {
    # Yalnız bu uygulamanın ayrı tarayıcı profiliyle açılan süreçler.
    Get-CimInstance Win32_Process -Filter "Name='msedge.exe' OR Name='chrome.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($WindowProfile) }
}

function Test-WindowOpen {
    foreach ($w in @(Get-WindowProcesses)) {
        $p = Get-Process -Id $w.ProcessId -ErrorAction SilentlyContinue
        if ($p -and $p.MainWindowHandle -ne 0) { return $true }
    }
    return $false
}

function Open-AppWindow([string]$Url) {
    $browser = Find-Browser
    if (-not $browser) {
        Start-Process $Url
        return $false
    }
    $args = @("--app=$Url", "--user-data-dir=`"$WindowProfile`"", '--no-first-run',
              '--no-default-browser-check', '--disable-background-mode')
    Start-Process -FilePath $browser -ArgumentList $args | Out-Null
    return $true
}

# Zaten çalışıyor mu?
$url = Get-RuntimeUrl
if ($url -and (Test-Healthy $url)) {
    if ($NoWindow) { Write-Host "Zaten çalışıyor: $url"; exit 0 }
    [void](Open-AppWindow $url)
    exit 0
}

$server = Start-Process -FilePath $Py -ArgumentList @('-m', 'app.serve') -WorkingDirectory $Backend `
    -WindowStyle Hidden -RedirectStandardOutput $Log -RedirectStandardError $ErrLog -PassThru

function Stop-Server {
    if (-not $server.HasExited) { Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue }
    try {
        $rt = Get-Content $Runtime -Raw | ConvertFrom-Json
        if ($rt.pid -eq $server.Id) { Remove-Item $Runtime -Force -ErrorAction SilentlyContinue }
    } catch { }
}

$url = $null
for ($i = 0; $i -lt 240; $i++) {
    if ($server.HasExited) {
        Show-Message "Arka uç başlamadı. Günlük: $ErrLog"
        exit 1
    }
    $candidate = Get-RuntimeUrl
    if ($candidate -and (Test-Healthy $candidate)) { $url = $candidate; break }
    Start-Sleep -Milliseconds 500
}
if (-not $url) {
    Stop-Server
    Show-Message "Arka uç zamanında hazır olmadı. Günlük: $ErrLog"
    exit 1
}

if ($NoWindow) {
    Write-Host "Hazır: $url"
    Stop-Server
    exit 0
}

if (-not (Open-AppWindow $url)) {
    Show-Message "Uygulama $url adresinde varsayılan tarayıcıda açıldı. Arka uç çalışmaya devam ediyor; yeniden açmak için kısayolu kullan."
    exit 0
}

# Pencerenin açılmasını bekle (en çok 60 sn), sonra kapanmasını izle.
for ($i = 0; $i -lt 60 -and -not (Test-WindowOpen); $i++) { Start-Sleep -Seconds 1 }
while (Test-WindowOpen) { Start-Sleep -Seconds 2 }
# Pencere kapandı: arka planda kalan tarayıcı süreçlerini ve arka ucu kapat.
foreach ($w in @(Get-WindowProcesses)) { Stop-Process -Id $w.ProcessId -Force -ErrorAction SilentlyContinue }
Stop-Server
