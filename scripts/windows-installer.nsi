Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

!ifndef SOURCE_DIR
  !error "SOURCE_DIR is required"
!endif
!ifndef OUTPUT_FILE
  !error "OUTPUT_FILE is required"
!endif
Name "A7CR Firmware Studio 1.1.0-rc2"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\A7CR Firmware Studio"
InstallDirRegKey HKCU "Software\A7CRFirmwareStudio" "InstallDir"
RequestExecutionLevel user
SetCompressor lzma
VIProductVersion "1.1.0.2"
VIAddVersionKey "ProductName" "A7CR Firmware Studio"
VIAddVersionKey "FileDescription" "A7CR Firmware Studio installer"
VIAddVersionKey "FileVersion" "1.1.0-rc2"
VIAddVersionKey "LegalCopyright" "Third-party notices accompany this application"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This package requires 64-bit Windows."
    Abort
  ${EndIf}
FunctionEnd

Function RequireEmptyInstallDirectory
  FindFirst $0 $1 "$INSTDIR\*.*"
  ${IfNot} ${Errors}
    directory_loop:
      ${If} $1 != ""
      ${AndIf} $1 != "."
      ${AndIf} $1 != ".."
        FindClose $0
        MessageBox MB_ICONSTOP "Please choose an empty installation directory. Existing files will not be replaced. Uninstall the previous app first; device logs and backups are preserved." /SD IDOK
        SetErrorLevel 1
        Abort
      ${EndIf}
      FindNext $0 $1
      IfErrors directory_done directory_loop
    directory_done:
    FindClose $0
  ${EndIf}
FunctionEnd

Section "Application"
  ; Check the FINAL directory after the Directory page or silent /D override.
  Call RequireEmptyInstallDirectory
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r /x "firmware" "${SOURCE_DIR}\*.*"
  ; The encrypted DAT is not compressible. Store it without a lengthy LZMA pass.
  SetCompress off
  SetOutPath "$INSTDIR\firmware"
  File "${SOURCE_DIR}\firmware\BODYDATA-2.01.DAT"
  SetCompress auto
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\A7CR Firmware Studio"
  CreateShortcut "$SMPROGRAMS\A7CR Firmware Studio\A7CR Firmware Studio.lnk" "$INSTDIR\A7CR Firmware Studio.exe"
  CreateShortcut "$SMPROGRAMS\A7CR Firmware Studio\Windows 使用说明.lnk" "$INSTDIR\docs\WINDOWS.zh-CN.txt"
  CreateShortcut "$SMPROGRAMS\A7CR Firmware Studio\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\A7CRFirmwareStudio" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio" "DisplayName" "A7CR Firmware Studio"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio" "DisplayVersion" "1.1.0-rc2"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ; Delete only installed application files. Never remove the user's jobs or backups.
  !include "${DELETE_MANIFEST}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\A7CR Firmware Studio\A7CR Firmware Studio.lnk"
  Delete "$SMPROGRAMS\A7CR Firmware Studio\Windows 使用说明.lnk"
  Delete "$SMPROGRAMS\A7CR Firmware Studio\Uninstall.lnk"
  RMDir "$SMPROGRAMS\A7CR Firmware Studio"
  DeleteRegKey HKCU "Software\A7CRFirmwareStudio"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio"
SectionEnd
