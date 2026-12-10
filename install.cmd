@echo off
REM ==============================================================================
REM install.cmd - ai-launchers 安装器 (Windows 命令行)
REM ==============================================================================
REM 用法:
REM   install.cmd                进入交互式向导
REM   install.cmd -Apply         按已保存配置非交互分发
REM   install.cmd -Uninstall     移除生成的命令
REM ==============================================================================

setlocal

where powershell >nul 2>&1
if errorlevel 1 (
    echo [FAIL] 未找到 powershell，无法继续安装。
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
if errorlevel 1 (
    echo.
    echo [FAIL] 安装失败，请检查上方输出。
    exit /b 1
)

endlocal
