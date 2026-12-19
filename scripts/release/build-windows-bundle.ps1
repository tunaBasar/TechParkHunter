<#
Windows kurulum paketine Python'u gömer: kurulumda internet, uv ve PowerShell kurulum adımı gerekmez.
Paket klasörüne (Setup.exe'nin kaynağı) şunları ekler:
  python\            taşınabilir CPython 3.12 (python-build-standalone, uv indirir)
  python\Lib\site-packages   arka ucun bağımlılıkları (uv.lock'tan, sürümler sabit)
  browsers\          Playwright Chromium headless shell (kısa yol: 260 karakter sınırına takılmasın)
Windows'ta tarayıcı otomasyonu hep görünmez çalışır (resolve_headless), bu yüzden yalnız headless shell gömülür.
Kullanım (derleme makinesinde, uv gerekir):
  powershell -File scripts\release\build-windows-bundle.ps1 -Stage stage\TechParkHunter
#>
param(
    [Parameter(Mandatory = $true)][string]$Stage,
    [string]$PythonVersion = '3.12'
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Stage = (Resolve-Path $Stage).Path
$Dest = Join-Path $Stage 'python'
$Py = Join-Path $Dest 'python.exe'
$Tmp = Join-Path ([IO.Path]::GetTempPath()) ("tph-bundle-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $Tmp | Out-Null

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    Write-Host "+ $Exe $($Arguments -join ' ')"
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe hata kodu $LASTEXITCODE ile bitti." }
}

try {
    if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest }

    Write-Host "== 1/4 Taşınabilir Python $PythonVersion"
    $pyDir = Join-Path $Tmp 'py'
    # --install-dir: kullanıcının uv Python'larına dokunmaz; --no-bin: PATH'e kısayol yazmaz.
    Invoke-Checked 'uv' @('python', 'install', $PythonVersion, '--install-dir', $pyDir, '--no-bin')
    # uv küçük sürüm için bağlantı (junction) da açar; gerçek klasörü kopyala.
    $src = Get-ChildItem $pyDir -Directory | Where-Object { $_.Name -like 'cpython-*' -and -not $_.LinkType } |
        Select-Object -First 1
    if (-not $src) { throw "uv Python klasörü bulunamadı: $pyDir" }
    Copy-Item -Recurse -Path $src.FullName -Destination $Dest
    # Gömülü Python'a paket kurulabilsin (PEP 668 işareti yalnız uv'nin kendi kopyaları için).
    Remove-Item (Join-Path $Dest 'Lib\EXTERNALLY-MANAGED') -ErrorAction SilentlyContinue

    Write-Host "== 2/4 Arka uç bağımlılıkları (uv.lock)"
    $req = Join-Path $Tmp 'requirements.txt'
    Invoke-Checked 'uv' @('export', '--project', (Join-Path $Root 'backend'), '--frozen', '--no-dev',
        '--no-hashes', '--no-emit-project', '--no-header', '-o', $req)
    Invoke-Checked 'uv' @('pip', 'install', '--python', $Py, '--link-mode', 'copy', '--compile-bytecode',
        '--no-cache', '-r', $req)

    Write-Host "== 3/4 Playwright Chromium (headless shell, <uygulama>\browsers)"
    # Playwright'ın varsayılanı (%LOCALAPPDATA%\ms-playwright) kullanıcıya özeldir; paketle birlikte taşınsın.
    $Browsers = Join-Path $Stage 'browsers'
    if (Test-Path $Browsers) { Remove-Item -Recurse -Force $Browsers }
    $env:PLAYWRIGHT_BROWSERS_PATH = $Browsers
    Invoke-Checked $Py @('-m', 'playwright', 'install', 'chromium', '--only-shell')
    Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH
    # Her giriş noktası (başlatıcı, Claude Desktop MCP, arka plan süreci) aynı yeri kullansın:
    # .pth satırı Python açılırken çalışır, <uygulama>\python'un yanındaki browsers klasörünü gösterir.
    $pth = Join-Path $Dest 'Lib\site-packages\techparkhunter_bundle.pth'
    $line = "import os, sys; os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', " +
            "os.path.join(os.path.dirname(sys.prefix), 'browsers'))`r`n"
    [IO.File]::WriteAllText($pth, $line, (New-Object Text.UTF8Encoding($false)))

    Write-Host "== 4/4 Denetim (içe aktarma ve görünmez Chromium)"
    $check = Join-Path $Tmp 'check.py'
    $code = @(
        'import asyncio, os, sys',
        'sys.path.insert(0, os.getcwd())',
        'import app.main, app.mcp.stdio',
        'from app.mcp.claude_config import is_bundled_python',
        'from playwright.async_api import async_playwright',
        'assert is_bundled_python(), sys.prefix',
        'assert os.environ["PLAYWRIGHT_BROWSERS_PATH"] == os.path.join(os.path.dirname(sys.prefix), "browsers")',
        'async def main():',
        '    async with async_playwright() as p:',
        '        b = await p.chromium.launch(headless=True)',
        '        page = await b.new_page()',
        '        await page.set_content("<p>tamam</p>")',
        '        assert await page.inner_text("p") == "tamam"',
        '        await b.close()',
        'asyncio.run(main())',
        'print("gömülü Python ve Chromium hazır")'
    ) -join "`n"
    [IO.File]::WriteAllText($check, $code, (New-Object Text.UTF8Encoding($false)))
    Push-Location (Join-Path $Stage 'backend')
    try { Invoke-Checked $Py @('-X', 'utf8', $check) } finally { Pop-Location }
    foreach ($d in @($Dest, $Browsers)) {
        $size = (Get-ChildItem -Recurse -File $d | Measure-Object Length -Sum).Sum / 1MB
        Write-Host ("{0}: {1:N0} MB" -f (Split-Path $d -Leaf), $size)
    }
    $long = Get-ChildItem -Recurse -File $Stage | ForEach-Object { $_.FullName.Length - $Stage.Length } |
        Measure-Object -Maximum
    Write-Host "en uzun göreli yol: $($long.Maximum) karakter"
} finally {
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}
