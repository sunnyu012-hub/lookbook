# 블로그 작업대 자동 발행 처리 — 사무실 PC 예약 작업 설치 (한 번만 실행)
# 평일 09:30~18:30 사이 10분마다, 창 없이 낮은 우선순위로 blog/autopub/run.py 를 돌린다.
# PowerShell(관리자 아님)에 아래 한 줄을 붙여넣으면 된다:
#   irm https://raw.githubusercontent.com/sunnyu012-hub/lookbook/claude/confident-darwin-9lmc14/blog/autopub/install.ps1 | iex
# 다시 실행하면 스크립트를 최신으로 받고 예약 작업을 새로 건다(설정은 유지할지 묻는다).
# 없애기: Unregister-ScheduledTask -TaskName "블로그 작업대 자동 발행" -Confirm:$false
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$branch = if ($env:AUTOPUB_BRANCH) { $env:AUTOPUB_BRANCH } else { "claude/confident-darwin-9lmc14" }
$dir = Join-Path $env:LOCALAPPDATA "blog-autopub"
$task = "블로그 작업대 자동 발행"
$start, $hours, $every = "09:30", 9, 10   # 09:30 부터 9시간(18:30 까지), 10분마다

Write-Host "1/5 폴더 준비 ($dir)"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

Write-Host "2/5 Python 찾기"
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { throw "python 을 찾지 못했습니다. Python 3 을 설치하고 'Add python.exe to PATH' 를 체크해 주세요." }
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "pythonw.exe 가 없습니다 ($pythonw). python.org 설치판 Python 을 써 주세요." }
Write-Host "   $pythonw"

Write-Host "3/5 스크립트 내려받기 ($branch)"
$py = Join-Path $dir "run.py"
Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/sunnyu012-hub/lookbook/$branch/blog/autopub/run.py" -OutFile $py

Write-Host "4/5 작업대 서버 설정"
$cfgPath = Join-Path $dir "config.json"
$keep = $false
if (Test-Path $cfgPath) { $keep = (Read-Host "   이미 저장된 설정이 있습니다. 그대로 쓸까요? (Y/n)") -notmatch '^[nN]' }
if (-not $keep) {
  Write-Host "   작업대 '설정'의 프록시 주소와 동기화 키를 그대로 붙여넣어 주세요."
  $proxy = (Read-Host "   프록시 주소").Trim()
  $key = (Read-Host "   업무 작업대 동기화 키").Trim()
  $keyY = (Read-Host "   개인(유링) 작업대 동기화 키 (없으면 그냥 Enter)").Trim()
  if (-not $proxy -or -not $key) { throw "프록시 주소와 동기화 키가 필요합니다." }
  $json = @{ proxy = $proxy; key = $key; key_yuring = $keyY } | ConvertTo-Json -Compress
  [System.IO.File]::WriteAllText($cfgPath, $json, (New-Object System.Text.UTF8Encoding $false))
  # 키 파일은 이 Windows 계정만 읽을 수 있게
  icacls $cfgPath /inheritance:r /grant:r "$($env:USERNAME):F" | Out-Null
}

Write-Host "   시험 실행 (맞춰 보기만, 작업대에는 저장하지 않음)…"
& $python $py --dry
if ($LASTEXITCODE -ne 0) { throw "시험 실행이 실패했습니다. 위 메시지를 확인해 주세요 (프록시 주소·동기화 키)." }

Write-Host "5/5 예약 작업 등록: 평일 $start 부터 $hours 시간, $every 분마다"
$log = Join-Path $dir "log.txt"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$py`" --log `"$log`"" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $start
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Minutes $every) `
  -RepetitionDuration (New-TimeSpan -Hours $hours)).Repetition
# 우선순위 7 = 낮음. 이전 실행이 안 끝났으면 건너뛰고, 5분 넘으면 끊는다. 노트북 배터리여도 돈다.
$settings = New-ScheduledTaskSettingsSet -Priority 7 -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5) `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null

Write-Host ""
Write-Host "완료! 평일 $start~18:30 사이 10분마다 네이버 발행 글을 확인해 작업대를 '발행'으로 바꿉니다."
Write-Host "기록: $log"
Write-Host "없애기: Unregister-ScheduledTask -TaskName `"$task`" -Confirm:`$false"
