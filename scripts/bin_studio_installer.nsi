Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!ifndef APP_VERSION
  !error "APP_VERSION must be supplied by the pinned builder"
!endif
!ifndef PRODUCT_VERSION
  !error "PRODUCT_VERSION must be supplied by the pinned builder"
!endif
Name "A7CR BIN Studio ${APP_VERSION}"
OutFile "${OUTPUT_FILE}"
Icon "${ICON_FILE}"
InstallDir "$LOCALAPPDATA\Programs\A7CR BIN Studio"
InstallDirRegKey HKCU "Software\A7CRBINStudio" "InstallDir"
RequestExecutionLevel user
SetCompressor lzma
VIProductVersion "${PRODUCT_VERSION}"
VIAddVersionKey "ProductName" "A7CR BIN Studio"
VIAddVersionKey "FileDescription" "A7CR six-slot BIN authoring tool"
VIAddVersionKey "FileVersion" "${APP_VERSION}"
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
  ReadRegStr $0 HKCU "Software\A7CRBINStudio" "InstallDir"
  ReadRegStr $1 HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "DisplayVersion"
  ${If} $0 != ""
  ${OrIf} $1 != ""
    MessageBox MB_ICONSTOP "An existing BIN Studio installation is registered. Uninstall it before installing another copy." /SD IDOK
    SetErrorLevel 1
    Abort
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This package requires 64-bit Windows."
    Abort
  ${EndIf}
FunctionEnd
Function RequireEmptyInstallDirectory
  ClearErrors
  FindFirst $0 $1 "$INSTDIR\*.*"
  ${IfNot} ${Errors}
    directory_loop:
      ${If} $1 != ""
      ${AndIf} $1 != "."
      ${AndIf} $1 != ".."
        FindClose $0
        MessageBox MB_ICONSTOP "Choose an empty installation directory. Existing files are preserved; uninstall the previous application first." /SD IDOK
        SetErrorLevel 1
        Abort
      ${EndIf}
      ClearErrors
      FindNext $0 $1
      IfErrors directory_done directory_loop
    directory_done:
    FindClose $0
  ${EndIf}
FunctionEnd
Section "Application"
  Call RequireEmptyInstallDirectory
  SetShellVarContext current
  !include "${INSTALL_MANIFEST}"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\A7CR BIN Studio"
  CreateShortcut "$SMPROGRAMS\A7CR BIN Studio\A7CR BIN Studio.lnk" "$INSTDIR\A7CR BIN Studio.exe"
  CreateShortcut "$SMPROGRAMS\A7CR BIN Studio\使用说明.lnk" "$INSTDIR\_internal\docs\BIN-STUDIO.zh-CN.txt"
  CreateShortcut "$SMPROGRAMS\A7CR BIN Studio\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\A7CRBINStudio" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "DisplayName" "A7CR BIN Studio"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio" "NoRepair" 1
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  !include "${DELETE_MANIFEST}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\A7CR BIN Studio\A7CR BIN Studio.lnk"
  Delete "$SMPROGRAMS\A7CR BIN Studio\使用说明.lnk"
  Delete "$SMPROGRAMS\A7CR BIN Studio\Uninstall.lnk"
  RMDir "$SMPROGRAMS\A7CR BIN Studio"
  DeleteRegKey HKCU "Software\A7CRBINStudio"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRBINStudio"
SectionEnd
