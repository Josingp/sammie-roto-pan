@echo off
setlocal
cd /d "%~dp0"
rem ================================================================
rem  Sammie-Roto PAN - build an OFFLINE package (run on a PC WITH internet)
rem  Target PC: NVIDIA GPU, driver 580+  -> CUDA 13.0 (cu130)
rem ================================================================
set "ZIP=%~dp0Sammie-Roto-PAN-2.5.0-PAN.7.zip"
set "APP=C:\Tools\Sammie-Roto-PAN"
set "OUT=%~dp0Sammie-Roto-PAN-offline"

if not exist "%ZIP%" (
  echo [ERROR] %ZIP% not found. Put this file next to the install zip.
  pause & exit /b 1
)

echo.
echo  1/4  Extracting program (PAN.7) to %APP%
if not exist "C:\Tools" mkdir "C:\Tools"
if exist "%APP%\.venv" echo       Existing install found - updating program files, keeping models.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%ZIP%' -DestinationPath 'C:\Tools' -Force"
if not exist "%APP%\install.bat" ( echo [ERROR] extract failed & pause & exit /b 1 )

echo.
echo  2/4  Installing Python, packages (CUDA 13.0) and ALL models  (~13GB, can take 30+ min)
echo       When the installer says "Press any key", press a key to continue here.
set "PAN_BACKEND=cu130"
set "PAN_AUTO=reinstall"
call "%APP%\install.bat"
set "PAN_BACKEND="
set "PAN_AUTO="

echo.
echo  3/4  Checking that everything was downloaded
if not exist "%APP%\.venv\Scripts\python.exe" ( echo [ERROR] install failed - run this file again. & pause & exit /b 1 )
pushd "%APP%"
"%APP%\.venv\Scripts\python.exe" -c "import os,sys;os.environ['QT_QPA_PLATFORM']='offscreen';from sammie.model_downloader import MODEL_REGISTRY as R;m=[k for k,v in R.items() if not v.final_path.exists()];print('  models: %%d/%%d'%%(len(R)-len(m),len(R)));print('  MISSING:',m) if m else None;sys.exit(1 if m else 0)"
if errorlevel 1 (
  popd
  echo [ERROR] Some models are missing. Run this file again - finished files are skipped.
  pause & exit /b 1
)
"%APP%\.venv\Scripts\python.exe" -c "import torch;print('  torch',torch.__version__)"
popd

echo.
echo  4/4  Copying to %OUT%   (this takes a while)
robocopy "%APP%" "%OUT%\Sammie-Roto-PAN" /E /R:1 /W:1 /NFL /NDL /NP /XD "%APP%\temp" "%APP%\.uv\uv_cache" "%APP%\patch_backup" "%APP%\pan_dev"
if errorlevel 8 ( echo [ERROR] copy failed - check free space on this drive - need about 20GB. & pause & exit /b 1 )
copy /y "%~dp0offline_install.bat" "%OUT%\" >nul

echo.
echo ================================================================
echo  DONE.  Take the folder below to the offline PC:
echo    %OUT%
echo  On the offline PC run:  offline_install.bat
echo ================================================================
pause
