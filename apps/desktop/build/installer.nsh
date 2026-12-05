; 프로그램 제거 시 사건 데이터 폴더 삭제(2026-12-03 사용자 결정: 확인 후 삭제).
; - 업데이트·덮어 설치(isUpdated)일 때는 묻지도 지우지도 않는다.
; - 무인 제거(/S)는 기본값 '아니요'로 처리해 지우지 않는다.
; - 대상: %LOCALAPPDATA%\DisciplineAssistant(암호화 DB·백업·한글 사본, backend/app/config.py 기본 위치)
;         %APPDATA%\DisciplineAssistant(Electron 화면 캐시)
!macro customUnInstall
  ${ifNot} ${isUpdated}
    SetShellVarContext current
    ${If} ${FileExists} "$LOCALAPPDATA\DisciplineAssistant\*.*"
      MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 \
        "사건 데이터와 백업도 모두 삭제할까요?$\r$\n$\r$\n삭제 위치: $LOCALAPPDATA\DisciplineAssistant$\r$\n(암호화된 사건 기록, 백업 파일, 한글로 열기 사본)$\r$\n$\r$\n삭제하면 되돌릴 수 없습니다. 필요한 백업은 먼저 다른 곳에 옮겨 두세요.$\r$\n'아니요'를 누르면 프로그램만 제거하고 데이터는 남깁니다." \
        /SD IDNO IDYES da_delete_data IDNO da_keep_data
      da_delete_data:
        ; 백엔드가 남아 있으면 DB 파일이 잠겨 지워지지 않으므로 먼저 끝낸다.
        nsExec::Exec 'taskkill /F /T /IM DisciplineAssistantBackend.exe'
        Pop $0
        Sleep 500
        RMDir /r "$LOCALAPPDATA\DisciplineAssistant"
        RMDir /r "$APPDATA\DisciplineAssistant"
        ${If} ${FileExists} "$LOCALAPPDATA\DisciplineAssistant\*.*"
          MessageBox MB_OK|MB_ICONEXCLAMATION "일부 데이터를 지우지 못했습니다. 다음 폴더를 직접 삭제해 주세요.$\r$\n$LOCALAPPDATA\DisciplineAssistant" /SD IDOK
        ${EndIf}
      da_keep_data:
    ${EndIf}
  ${endIf}
!macroend
