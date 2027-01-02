; 프로그램 제거 시 정리(2026-12-03 사용자 결정: 사건 데이터는 확인 후 삭제, 2026-12-06 보완: 제거 목록 잔존·ProgramData 잔여 파일).
; - 업데이트·덮어 설치(isUpdated)일 때는 아무것도 지우지 않는다.
; - 무인 제거(/S)는 기본값 '아니요'로 처리해 사건 데이터를 지우지 않는다.
; - 사건 데이터: %LOCALAPPDATA%\DisciplineAssistant(암호화 DB·백업·한글 사본, backend/app/config.py 기본 위치),
;               %APPDATA%\DisciplineAssistant(Electron 화면 캐시),
;               %ProgramData%\DisciplineAssistant\<사건명>(HWPX 저장 기본 위치, apps/desktop/main.mjs) → '예'일 때만 삭제.
; - AI 모델 묶음: %ProgramData%\DisciplineAssistant\models(install_model.ps1 기본 위치, 약 4.4GB) → 제거 때 항상 삭제(프로그램 구성 요소).
;
; 주의(2026-12-06 원인 분석): 이 매크로가 끝난 뒤 electron-builder가 SHELL_CONTEXT(SetShellVarContext로 정해지는 HKCU/HKLM)에서
; 제거 목록 키(UNINSTALL_REGISTRY_KEY)를 지운다. 예전에는 'SetShellVarContext current'로 바꾼 뒤 되돌리지 않아,
; '모든 사용자'로 설치한 경우 HKLM의 키 대신 HKCU를 지워 Windows '설치된 앱' 목록에 프로그램이 남았다.
; 그래서 경로는 SetShellVarContext 없이 환경 변수로 읽고, 문맥은 바꾸지 않는다.
; 현재 사용자용으로만 설치한다(2027-01-03 자동 업데이트 설계 9절). '모든 사용자' 선택 화면을 건너뛴다.
; 사용자 폴더(%LOCALAPPDATA%\Programs)에 설치해야 업데이트 때마다 관리자 확인이 뜨지 않는다.
!macro customInstallMode
  StrCpy $isForceCurrentInstall "1"
!macroend

; 예전에 '모든 사용자'로 설치한 PC에서 설치 파일을 직접 열면 두 벌이 된다. 옛 판을 먼저 제거하는 install_all.cmd로 안내한다.
!macro customInit
  ReadRegStr $R0 HKLM "${INSTALL_REGISTRY_KEY}" InstallLocation
  ${If} $R0 != ""
  ${AndIf} ${FileExists} "$R0\${APP_EXECUTABLE_FILENAME}"
  ${AndIfNot} ${Silent}
    MessageBox MB_OK|MB_ICONEXCLAMATION "이 PC에는 예전 방식(모든 사용자용)으로 설치한 프로그램이 있습니다.$\r$\n$\r$\n설치본 폴더의 install_all.cmd를 실행해 주세요. 옛 판을 제거하고 새로 설치합니다. 사건 자료와 AI 모델은 그대로 둡니다."
    Quit
  ${EndIf}
!macroend

; 설치가 끝난 뒤(자동 업데이트, packages/bridge/update-install.mjs): 되살리기용 바로 가기와 예약, 설치 틀이 남긴 설치 파일 사본을 지운다.
; 예약(RunOnce)으로 실행된 설치(--da-resume)는 자기를 실행한 예약을 지우지 않는다. Windows가 실행이 끝난 뒤 지운다.
; 파일을 풀지 못했는데도 설치 틀이 계속한 경우에는 되살릴 수단을 남긴다.
!macro customInstall
  ${If} ${FileExists} "$INSTDIR\${APP_EXECUTABLE_FILENAME}"
  ${AndIf} ${FileExists} "$INSTDIR\resources\app.asar"
  Delete "$DESKTOP\징계업무보조 AI 설치 이어서 하기.lnk"
  Push $R0
  Push $R1
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "--da-resume" $R1
  ${If} ${Errors}
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\RunOnce" "!DisciplineAssistantUpdate"
  ${EndIf}
  ClearErrors
  Pop $R1
  Pop $R0
  !ifdef APP_INSTALLER_STORE_FILE
    Delete "$LOCALAPPDATA\${APP_INSTALLER_STORE_FILE}"
  !endif
  ${EndIf}
!macroend

!macro customUnInstall
  ${ifNot} ${isUpdated}
    ; 백엔드가 남아 있으면 DB·모델 파일이 잠겨 지워지지 않으므로 먼저 끝낸다.
    nsExec::Exec 'taskkill /F /T /IM DisciplineAssistantBackend.exe'
    Pop $0
    Sleep 500
    ReadEnvStr $R7 LOCALAPPDATA
    ReadEnvStr $R8 APPDATA
    ReadEnvStr $R9 PROGRAMDATA
    ${If} $R9 == ""
      StrCpy $R9 "C:\ProgramData"
    ${EndIf}
    ; AI 모델 묶음(프로그램 구성 요소)은 항상 지운다.
    RMDir /r "$R9\DisciplineAssistant\models"
    ${If} ${FileExists} "$R7\DisciplineAssistant\*.*"
    ${OrIf} ${FileExists} "$R9\DisciplineAssistant\*.*"
      MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 \
        "사건 데이터와 백업도 모두 삭제할까요?$\r$\n$\r$\n삭제 위치:$\r$\n  $R7\DisciplineAssistant$\r$\n  (암호화된 사건 기록, 백업 파일, 한글로 열기 사본)$\r$\n  $R9\DisciplineAssistant$\r$\n  (저장한 HWPX 문서)$\r$\n$\r$\n삭제하면 되돌릴 수 없습니다. 필요한 백업·문서는 먼저 다른 곳에 옮겨 두세요.$\r$\n'아니요'를 누르면 프로그램만 제거하고 데이터는 남깁니다." \
        /SD IDNO IDYES da_delete_data IDNO da_keep_data
      da_delete_data:
        RMDir /r "$R7\DisciplineAssistant"
        RMDir /r "$R8\DisciplineAssistant"
        RMDir /r "$R9\DisciplineAssistant"
        ${If} ${FileExists} "$R7\DisciplineAssistant\*.*"
        ${OrIf} ${FileExists} "$R9\DisciplineAssistant\*.*"
          MessageBox MB_OK|MB_ICONEXCLAMATION "일부 데이터를 지우지 못했습니다. 다음 폴더를 직접 삭제해 주세요.$\r$\n$R7\DisciplineAssistant$\r$\n$R9\DisciplineAssistant" /SD IDOK
        ${EndIf}
      da_keep_data:
    ${EndIf}
    ; 모델만 있던 ProgramData 폴더가 비었으면 지운다(사건 문서가 있으면 비어 있지 않아 남는다).
    RMDir "$R9\DisciplineAssistant"
  ${endIf}
!macroend
