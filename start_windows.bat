@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %ERRORLEVEL%==0 (
  set PYTHON_CMD=py -3
) else (
  where python >nul 2>nul
  if %ERRORLEVEL%==0 (
    set PYTHON_CMD=python
  ) else (
    echo 没有找到 Python 3。请先安装 Python 3，并勾选 Add Python to PATH。
    echo 下载地址：https://www.python.org/downloads/
    pause
    exit /b 1
  )
)

echo 正在启动 BOSS 岗位筛选投递工具...
echo 控制台地址：http://127.0.0.1:8765
echo.
echo 如果页面没有自动打开，请手动复制上面的地址到浏览器。
echo 停止工具：回到这个窗口按 Ctrl + C。
echo.

%PYTHON_CMD% -m boss_autopilot.main web --port 8765
pause
