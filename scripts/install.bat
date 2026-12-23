@echo off
rem Install ESD tools and every library it uses (Windows).
rem
rem   scripts\install.bat               conda (recommended): an environment "esdtools"
rem   scripts\install.bat myenv         ... named otherwise
rem
rem Run it in the "Miniforge Prompt" (or "Anaconda Prompt"), from anywhere.
rem Running it again updates the environment. Nothing is installed outside
rem the environment and no administrator rights are asked for. See INSTALL.md.
setlocal
set "NAME=%~1"
if "%NAME%"=="" set "NAME=esdtools"
cd /d "%~dp0.."

where conda >nul 2>nul
if errorlevel 1 (
    echo No conda found. Install Miniforge ^(https://github.com/conda-forge/miniforge^),
    echo then run this again in the "Miniforge Prompt".
    exit /b 1
)

call conda env list | findstr /b /c:"%NAME% " >nul
if errorlevel 1 (
    echo == Making the environment "%NAME%"
    call conda env create -n "%NAME%" -f environment.yml || exit /b 1
) else (
    echo == Updating the environment "%NAME%"
    call conda env update -n "%NAME%" -f environment.yml --prune || exit /b 1
)
echo == ESD tools itself (from this folder: edits here apply at once)
call conda run -n "%NAME%" python -m pip install -e . --no-deps || exit /b 1
echo == Checking
call conda run -n "%NAME%" python scripts\check_install.py
echo.
echo Done. Each time, first:   conda activate %NAME%
echo then start Plot Studio:    plot-studio      (every app: esdtools)
endlocal