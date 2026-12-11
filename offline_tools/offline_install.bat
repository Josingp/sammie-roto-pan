@echo off
setlocal
cd /d "%~dp0"
rem ================================================================
rem  Sammie-Roto PAN - OFFLINE install (no internet needed)
rem  The program MUST live at C:\Tools\Sammie-Roto-PAN (same path it was built in)
rem ================================================================
set "SRC=%~dp0Sammie-Roto-PAN"
set "APP=C:\Tools\Sammie-Roto-PAN"

if not exist "%SRC%\.venv\Scripts\python.exe" (
  echo [ERROR] Package folder not found next to this file: %SRC%
  pause & exit /b 1
)
if exist "%APP%\.venv" (
  echo %APP% already exists. Files will be overwritten (your work in temp is kept^).
  choice /m "Continue"
  if errorlevel 2 exit /b 0
)

echo.
echo  1/3  Copying to %APP%   (~13GB, takes a while)
if not exist "C:\Tools" mkdir "C:\Tools"
robocopy "%SRC%" "%APP%" /E /R:1 /W:1 /NFL /NDL /NP
if errorlevel 8 ( echo [ERROR] copy failed - check free space on C: - need about 20GB. & pause & exit /b 1 )

echo.
echo  2/3  Desktop shortcut
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Sammie-Roto PAN.lnk'));$s.TargetPath='%APP%\run_sammie.bat';$s.WorkingDirectory='%APP%';$i='%APP%\sammie\resources\icon.ico';if(Test-Path $i){$s.IconLocation=$i};$s.Save()"

echo.
echo  3/3  GPU check
"%APP%\.venv\Scripts\python.exe" -c "import torch;ok=torch.cuda.is_available();print('  torch',torch.__version__,'| GPU:',torch.cuda.get_device_name(0) if ok else 'NOT AVAILABLE')"

echo.
echo ================================================================
echo  DONE. Start "Sammie-Roto PAN" on the desktop.
echo  If GPU shows NOT AVAILABLE: update the NVIDIA driver (580 or newer).
echo ================================================================
pause
