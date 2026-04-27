@echo off
echo 작업 스케줄러에 등록 중...

schtasks /create /tn "용가_네이버_스마트블록_모니터링" ^
  /tr "python \"C:\Users\User\Desktop\예지\claude에게 먹일 파일\naver_monitor.py\"" ^
  /sc DAILY /st 08:00 ^
  /ru "%USERNAME%" ^
  /f ^
  /it

:: 절전 모드 해제 옵션 추가
schtasks /change /tn "용가_네이버_스마트블록_모니터링" /WAKE

echo.
echo 완료! 매일 오전 8시에 자동 실행됩니다.
echo 절전 모드에서도 자동으로 깨어납니다.
pause
