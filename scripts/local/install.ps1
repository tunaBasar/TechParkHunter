<#
TechParkHunter kurulumu (Windows).
Kullanım: Kur.cmd dosyasına çift tıkla ya da
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\local\install.ps1 [-DryRun] [-NoShortcut] [-BuildWeb]
-DryRun: hiçbir şey değiştirmez, yapılacakları yazar.
-NoShortcut: Başlat menüsü ve masaüstü kısayolu oluşturmaz.
-BuildWeb: hazır web derlemesi olsa da Node.js ile yeniden derler (geliştirme).
#>
param([switch]$DryRun, [switch]$NoShortcut, [switch]$BuildWeb)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Backend = Join-Path $Root 'backend'
$Web = Join-Path $Root 'web'
$Launcher = Join-Path $PSScriptRoot 'techparkhunter.ps1'
$Icon = Join-Path $PSScriptRoot 'techparkhunter.ico'

function Step([string]$Text) { Write-Host "== $Text" -ForegroundColor Cyan }
function Invoke-Checked([string]$Exe, [string[]]$Arguments, [string]$Dir) {
    Write-Host "+ $Exe $($Arguments -join ' ')"
    if ($DryRun) { return }
    Push-Location $Dir
    try {
        & $Exe @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Exe hata kodu $LASTEXITCODE ile bitti." }
    } finally { Pop-Location }
}

Write-Host "TechParkHunter kurulumu: $Root"
if ($DryRun) { Write-Host "(kuru çalıştırma: hiçbir şey değişmeyecek)" }

# uv: Python'u ve bağımlılıkları kurar. Yoksa resmî kurulum betiğiyle kullanıcı dizinine kurulur.
foreach ($d in @((Join-Path $env:USERPROFILE '.local\bin'), (Join-Path $env:USERPROFILE '.cargo\bin'))) {
    if ((Test-Path (Join-Path $d 'uv.exe')) -and -not ($env:Path -split ';' -contains $d)) { $env:Path = "$d;$env:Path" }
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv bulunamadı. Resmî kurulum betiğiyle kuruluyor: https://astral.sh/uv/install.ps1"
    if (-not $DryRun) {
        powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
        $env:Path = "$(Join-Path $env:USERPROFILE '.local\bin');$env:Path"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv kurulamadı. https://docs.astral.sh/uv/ adresinden kurup tekrar dene." }
    }
}

Step "1/3 Arka uç bağımlılıkları (Python 3.12 gerekirse uv indirir)"
Invoke-Checked 'uv' @('sync') $Backend
Invoke-Checked 'uv' @('run', '--no-sync', 'playwright', 'install', 'chromium') $Backend

Step "2/3 Web arayüzü"
$distIndex = Join-Path $Web 'dist\index.html'
if ((Test-Path $distIndex) -and -not $BuildWeb) {
    Write-Host "Hazır derleme kullanılıyor: web\dist"
} else {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "web\dist yok ve npm bulunamadı. Hazır paket için GitHub Releases'tan Windows zip'ini indir ya da Node.js 20+ kur."
    }
    Invoke-Checked 'npm' @('ci') $Web
    Invoke-Checked 'npx' @('expo', 'export', '-p', 'web') $Web
}

Step "3/3 Kısayollar"
if ($NoShortcut) {
    Write-Host "Atlandı (-NoShortcut)."
} else {
    $ps = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $targets = @(
        (Join-Path ([Environment]::GetFolderPath('Programs')) 'TechParkHunter.lnk'),
        (Join-Path ([Environment]::GetFolderPath('Desktop')) 'TechParkHunter.lnk')
    )
    foreach ($lnk in $targets) {
        Write-Host "+ kısayol $lnk"
        if ($DryRun) { continue }
        $shell = New-Object -ComObject WScript.Shell
        $s = $shell.CreateShortcut($lnk)
        $s.TargetPath = $ps
        $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Launcher`""
        $s.WorkingDirectory = $Root
        $s.IconLocation = "$Icon,0"
        $s.Description = 'İş arama ve başvuru asistanı'
        $s.WindowStyle = 7
        $s.Save()
    }
}

Write-Host ""
Write-Host "Tamam. Başlat menüsünden ya da masaüstünden TechParkHunter'ı aç." -ForegroundColor Green
Write-Host "Veriler: %APPDATA%\TechParkHunter (yedeklerken secret.key dosyasını da sakla)."
