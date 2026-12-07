@echo off
chcp 65001 >nul
setlocal

if "%~1"=="" (
    echo ==============================================================
    echo   ShellCrash user.yaml 一键生成工具
    echo ==============================================================
    echo.
    echo   用法：直接把机场的 config.yaml 拖到本批处理文件图标上即可！
    echo   生成的 user.yaml 会自动保存在 config.yaml 同一目录下。
    echo.
    echo   （也可直接双击 ShellCrash-UserYaml-Tool.html 使用可视化界面）
    echo.
    pause
    exit /b 0
)

where python >nul 2>nul
if errorlevel 1 (
    echo [提示] 未检测到 Python，正在为你打开离线网页版工具...
    start "" "%~dp0ShellCrash-UserYaml-Tool.html"
    pause
    exit /b 1
)

python "%~dp0convert.py" "%~1"
echo.
pause
