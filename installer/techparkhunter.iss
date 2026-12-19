; TechParkHunter Windows kurulum programı (Inno Setup 6).
; Derleme (CI): ISCC.exe /DAppVersion=1.0.1 /DSourceDir=<paket klasörü> /O<çıktı> installer\techparkhunter.iss
; Paket klasörü package.sh'deki içeriktir: backend (testsiz), web\dist, scripts\local, belgeler.
; Yönetici izni istemez: kullanıcıya kurulur. Veriler %APPDATA%\TechParkHunter'da kalır, kaldırmada silinmez.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\stage\TechParkHunter"
#endif
#define PS "{sys}\WindowsPowerShell\v1.0\powershell.exe"
; Paket klasöründe gömülü Python varsa (scripts\release\build-windows-bundle.ps1) kurulum internetsizdir:
; uv, Python ve Chromium indirme adımı ve onarma kısayolu olmaz.
#if FileExists(AddBackslash(SourceDir) + "python\python.exe")
  #define Bundled
#endif

[Setup]
AppId={{6B0F2C4E-3A1D-4C8B-9E57-2F4A8D1C7B30}
AppName=TechParkHunter
AppVersion={#AppVersion}
AppVerName=TechParkHunter {#AppVersion}
AppPublisher=TechParkHunter
DefaultDirName={localappdata}\Programs\TechParkHunter
DefaultGroupName=TechParkHunter
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=TechParkHunter-{#AppVersion}-Setup
SetupIconFile={#SourceDir}\scripts\local\techparkhunter.ico
UninstallDisplayIcon={app}\scripts\local\techparkhunter.ico
UninstallDisplayName=TechParkHunter
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
SetupLogging=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstüne kısayol koy"; GroupDescription: "Kısayollar:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\TechParkHunter"; Filename: "{#PS}"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\scripts\local\techparkhunter.ps1"""; \
  WorkingDir: "{app}"; IconFilename: "{app}\scripts\local\techparkhunter.ico"; Comment: "İş arama ve başvuru asistanı"
#ifndef Bundled
Name: "{autoprograms}\TechParkHunter kurulumunu onar"; Filename: "{#PS}"; \
  Parameters: "-NoExit -NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\local\install.ps1"" -NoShortcut"; \
  WorkingDir: "{app}"; IconFilename: "{app}\scripts\local\techparkhunter.ico"; Comment: "Bağımlılıkları yeniden kurar"
#endif
Name: "{autodesktop}\TechParkHunter"; Filename: "{#PS}"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\scripts\local\techparkhunter.ps1"""; \
  WorkingDir: "{app}"; IconFilename: "{app}\scripts\local\techparkhunter.ico"; Comment: "İş arama ve başvuru asistanı"; Tasks: desktopicon

[Run]
Filename: "{#PS}"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\scripts\local\techparkhunter.ps1"""; \
  Description: "TechParkHunter'ı aç"; Flags: postinstall nowait skipifsilent unchecked

#ifdef Bundled
[InstallDelete]
; 1.0.1'den güncelleme: uv sanal ortamı ve onarma kısayolu artık kullanılmıyor.
Type: filesandordirs; Name: "{app}\backend\.venv"
Type: files; Name: "{autoprograms}\TechParkHunter kurulumunu onar.lnk"
Type: files; Name: "{app}\KURULUM-HATASI.txt"

#endif
[UninstallRun]
Filename: "{#PS}"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""Get-Process python,pythonw -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -like '{app}\*' } | Stop-Process -Force"""; \
  Flags: runhidden waituntilterminated; RunOnceId: "StopTechParkHunter"

[UninstallDelete]
; Kurulumdan sonra oluşan sanal ortam ve önbellekler; veriler %APPDATA%'da olduğu için korunur.
Type: filesandordirs; Name: "{app}"

[Code]
function StopRunningApp(): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(ExpandConstant('{#PS}'),
    '-NoProfile -ExecutionPolicy Bypass -Command "Get-Process python,pythonw -ErrorAction SilentlyContinue | ' +
    'Where-Object { $_.Path -like ''' + ExpandConstant('{app}') + '\*'' } | Stop-Process -Force"',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  { Güncellemede açık uygulama dosyaları kilitlemesin. }
  StopRunningApp();
  Result := '';
end;

#ifndef Bundled
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Ok: Boolean;
  Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Python, bağımlılıklar ve tarayıcı bileşeni kuruluyor. Bu birkaç dakika sürebilir...';
    Ok := Exec(ExpandConstant('{#PS}'),
      '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\scripts\local\install.ps1') + '" -NoShortcut',
      ExpandConstant('{app}'), SW_SHOW, ewWaitUntilTerminated, ResultCode);
    if (not Ok) or (ResultCode <> 0) then
    begin
      SetArrayLength(Lines, 3);
      Lines[0] := 'Bağımlılık kurulumu tamamlanamadı (kod ' + IntToStr(ResultCode) + ').';
      Lines[1] := 'İnternet bağlantısını kontrol edip Başlat menüsündeki "TechParkHunter kurulumunu onar" kısayolunu çalıştır.';
      Lines[2] := 'Ayrıntılar: ' + ExpandConstant('{app}\kurulum.log');
      SaveStringsToUTF8File(ExpandConstant('{app}\KURULUM-HATASI.txt'), Lines, False);
      SuppressibleMsgBox('Bağımlılıklar kurulamadı (kod ' + IntToStr(ResultCode) + ').' + #13#10 + #13#10 +
        'İnternet bağlantını kontrol et, sonra Başlat menüsündeki "TechParkHunter kurulumunu onar" kısayolunu çalıştır.' + #13#10 + #13#10 +
        'Ayrıntılar: ' + ExpandConstant('{app}\kurulum.log'),
        mbError, MB_OK, IDOK);
    end;
  end;
end;

#endif

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopRunningApp();
end;
