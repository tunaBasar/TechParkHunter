<#
TechParkHunter kurulumu (Windows).
Kullanım: Kur.cmd dosyasına çift tıkla ya da
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\local\install.ps1 [-DryRun] [-NoShortcut] [-BuildWeb]
-DryRun: hiçbir şey değiştirmez, yapılacakları yazar.
-NoShortcut: Başlat menüsü ve masaüstü kısayolu oluşturmaz.
-BuildWeb: hazır web derlemesi olsa da Node.js ile yeniden derler (geliştirme).
Her çalıştırma kurulum klasörüne kurulum.log yazar. Sorun bildirirken bu dosyayı ekle.
#>
param([switch]$DryRun, [switch]$NoShortcut, [switch]$BuildWeb)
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
$Web = Join-Path $Root 'web'
$Launcher = Join-Path $PSScriptRoot 'techparkhunter.ps1'
$Icon = Join-Path $PSScriptRoot 'techparkhunter.ico'
$LogFile = Join-Path $Root 'kurulum.log'
# uv.lock biçimini okuyabilen en eski uv sürümünden biraz yenisi; daha eskisi güncellenir.
$MinUv = [version]'0.8.0'

function Step([string]$Text) { Write-Host "== $Text" -ForegroundColor Cyan }
function Invoke-Checked([string]$Exe, [string[]]$Arguments, [string]$Dir) {
    Write-Host "+ $Exe $($Arguments -join ' ')"
    if ($DryRun) { return }
    Push-Location $Dir
    $eap = $ErrorActionPreference
    try {
        # stderr satırları (uv ilerleme iletileri) hata sayılmasın ve günlüğe de yazılsın.
        $ErrorActionPreference = 'Continue'
        & $Exe @Arguments 2>&1 | ForEach-Object { Write-Host "$_" }
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $eap; Pop-Location }
    if ($code -ne 0) { throw "$Exe hata kodu $code ile bitti." }
}
function Get-UvVersion {
    $line = (& uv --version 2>$null | Select-Object -First 1)
    if ("$line" -match '(\d+\.\d+\.\d+)') { return [version]$Matches[1] }
    return [version]'0.0.0'
}
function Install-Uv {
    $ps = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
    Invoke-Checked $ps @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', 'irm https://astral.sh/uv/install.ps1 | iex') $Root
    $bin = Join-Path $env:USERPROFILE '.local\bin'
    $env:Path = "$bin;$env:Path"
}

if (-not $DryRun) { try { Start-Transcript -Path $LogFile -Force | Out-Null } catch { } }
try {
    Write-Host "TechParkHunter kurulumu: $Root"
    if ($DryRun) { Write-Host "(kuru çalıştırma: hiçbir şey değişmeyecek)" }

    # uv: Python'u ve bağımlılıkları kurar. Yoksa resmî kurulum betiğiyle kullanıcı dizinine kurulur.
    foreach ($d in @((Join-Path $env:USERPROFILE '.local\bin'), (Join-Path $env:USERPROFILE '.cargo\bin'))) {
        if ((Test-Path (Join-Path $d 'uv.exe')) -and -not ($env:Path -split ';' -contains $d)) { $env:Path = "$d;$env:Path" }
    }
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host "uv bulunamadı. Resmî kurulum betiğiyle kuruluyor: https://astral.sh/uv/install.ps1"
        Install-Uv
    } elseif (-not $DryRun -and (Get-UvVersion) -lt $MinUv) {
        Write-Host "uv $(Get-UvVersion) eski (en az $MinUv gerekli). Güncelleniyor."
        $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        & uv self update 2>&1 | ForEach-Object { Write-Host "$_" }
        $ErrorActionPreference = $eap
        if ((Get-UvVersion) -lt $MinUv) { Install-Uv }
    }
    if (-not $DryRun) {
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv kurulamadı. https://docs.astral.sh/uv/ adresinden kurup tekrar dene." }
        if ((Get-UvVersion) -lt $MinUv) { throw "uv $(Get-UvVersion) çok eski. https://docs.astral.sh/uv/ adresinden güncelleyip tekrar dene." }
        Write-Host "uv $(Get-UvVersion): $((Get-Command uv).Source)"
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
} catch {
    Write-Host ""
    Write-Host "HATA: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Ayrıntılar: $LogFile"
    if (-not $DryRun) { try { Stop-Transcript | Out-Null } catch { } }
    exit 1
}
if (-not $DryRun) { try { Stop-Transcript | Out-Null } catch { } }
