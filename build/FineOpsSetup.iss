; Compile from the verified local release; never collect user runtime data.
#define AppVersion "2.1.0"
#ifndef PayloadDir
  #define PayloadDir SourcePath + "..\release\FineOps-" + AppVersion
#endif
#ifndef OutputPath
  #define OutputPath SourcePath + "..\release"
#endif
#ifndef InstallerAppId
  #define InstallerAppId "FineOpsWeeklyReport"
#endif
#ifndef AppTitle
  #define AppTitle "FineOps 周报助手"
#endif

#ifdef VerificationBuild
  #if InstallerAppId != "FineOpsWeeklyReport.CronVerification" || AppTitle != "FineOps Cron验收"
    #error Unexpected verification identity
  #endif
#endif

[Setup]
AppId={#InstallerAppId}
AppName={#AppTitle}
AppVersion={#AppVersion}
AppVerName={#AppTitle} {#AppVersion}
AppPublisher=Smile-Arc
VersionInfoCompany=Smile-Arc
VersionInfoDescription={#AppTitle} 安装程序
VersionInfoVersion=2.1.0.0
DefaultDirName={code:GetDefaultInstallDir}
DefaultGroupName={#AppTitle}
AllowNoIcons=yes
DisableProgramGroupPage=no
DisableWelcomePage=no
DisableDirPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
WizardSizePercent=100
WizardImageFile=
WizardSmallImageFile=
WizardImageBackColor=#FFFFFF
SetupIconFile={#SourcePath}..\assets\fineops.ico
UninstallDisplayIcon={app}\FineOps周报助手.exe
OutputDir={#OutputPath}
OutputBaseFilename=FineOps-{#AppVersion}-Setup-x64
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
Uninstallable=yes
UninstallDisplayName={#AppTitle}
SetupLogging=yes
UsePreviousAppDir=no
UsePreviousGroup=yes
UsePreviousTasks=yes
InfoBeforeFile={#SourcePath}installer-info.txt

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[LangOptions]
DialogFontName=Microsoft YaHei UI
DialogFontSize=10
WelcomeFontName=Microsoft YaHei UI
WelcomeFontSize=20

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked

[Files]
Source: "{#SourcePath}..\assets\installer\*.png"; Flags: dontcopy
Source: "{#PayloadDir}\FineOps周报助手.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\FineOpsCLI.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\使用说明.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\build-manifest.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\SHA256SUMS.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\docs\*.md"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppTitle}"; Filename: "{app}\FineOps周报助手.exe"; WorkingDir: "{app}"
Name: "{group}\{#AppTitle}（演示模式）"; Filename: "{app}\FineOps周报助手.exe"; Parameters: "--demo"; WorkingDir: "{app}"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.md"; WorkingDir: "{app}"
Name: "{group}\卸载 {#AppTitle}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppTitle}"; Filename: "{app}\FineOps周报助手.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\FineOps周报助手.exe"; Description: "启动 {#AppTitle}"; Flags: nowait postinstall skipifsilent unchecked

Filename: "{app}"; Description: "打开安装目录"; Flags: shellexec postinstall skipifsilent unchecked

[Messages]
chinesesimp.WizardSelectDir=选择安装位置
chinesesimp.WizardSelectProgramGroup=设置开始菜单
chinesesimp.WizardSelectTasks=设置快捷方式
chinesesimp.WizardReady=确认安装
chinesesimp.WizardInstalling=正在安装
chinesesimp.ButtonNext=下一步(&N)
chinesesimp.ButtonInstall=开始安装(&I)
chinesesimp.WelcomeLabel2=本向导将安装 [name/ver]。%n%n可按需创建开始菜单或桌面快捷方式。%n%n升级和卸载保留用户配置、日志与已生成的周报。请先完成正在执行的采集或写入任务，再继续安装。
chinesesimp.FinishedLabel=安装已完成。可勾选下方选项启动程序或打开安装目录。
chinesesimp.ConfirmUninstall=确定卸载 %1 吗？%n%n将移除程序及安装时创建的快捷方式，保留用户配置、日志和已生成的周报。%n%n若启用过定时统计，请先选择“否”，到“峰值统计 → 定时设置”停用并保存，再卸载。
chinesesimp.WizardUninstalling=正在卸载
chinesesimp.UninstallStatusLabel=正在移除 %1 的程序文件和快捷方式，请稍候。
chinesesimp.UninstalledAll=%1 已卸载。%n%n已保留用户配置、日志和已生成的周报。
chinesesimp.UninstalledMost=%1 已完成卸载，但仍有部分程序文件或快捷方式未移除。%n%n请关闭占用程序后核对安装目录。配置、日志和已生成的周报将保留。

[Code]
#include "installer-theme.iss"

function GetDefaultInstallDir(Param: String): String;
var
  PreviousDir: String;
begin
  Result := ExpandConstant('{localappdata}\Programs\{#InstallerAppId}');
  if RegQueryStringValue(HKCU,
     'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#InstallerAppId}_is1',
     'InstallLocation', PreviousDir) then
  begin
    PreviousDir := RemoveBackslashUnlessRoot(PreviousDir);
    if (Pos('\test-results\', Lowercase(PreviousDir)) = 0) and DirExists(PreviousDir) then
      Result := PreviousDir;
  end;
end;
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Target: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    Target := RemoveBackslashUnlessRoot(ExpandFileName(WizardDirValue));
    if (CompareText(Target, RemoveBackslashUnlessRoot(ExtractFileDrive(Target) + '\')) = 0) or
       (CompareText(Target, RemoveBackslashUnlessRoot(ExpandConstant('{localappdata}\FineOpsWeeklyReport'))) = 0) or
       (CompareText(Target, RemoveBackslashUnlessRoot(ExpandConstant('{userdesktop}'))) = 0) or
       (CompareText(Target, RemoveBackslashUnlessRoot(ExpandConstant('{userdocs}'))) = 0) then
    begin
      MsgBox('请选择独立的程序文件夹，不要直接安装到磁盘根目录、桌面、文档或用户数据目录。', mbError, MB_OK);
      Result := False;
    end;
  end;
end;
