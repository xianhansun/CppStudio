@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if not exist "CppStudio.exe" goto fail
if not exist "dist\CppStudio\CppStudio.exe" goto fail
start "" /wait ".\CppStudio.exe" --uninstall --out "%TEMP%\CppStudio_uninstall_report.json"
if not "%errorlevel%"=="0" goto fail
echo 已清理本程序的注册项。Windows 保护的用户选择不会被改写。
echo 如需切换默认应用，请在系统设置中选择其他程序。备份个人文件后可手动删除程序目录。
echo 报告 "%TEMP%\CppStudio_uninstall_report.json"
popd
pause
exit /b 0
:fail
echo 操作失败。请完整解压到可写目录，检查文件和权限。
echo 如已生成报告，请查看 "%TEMP%\CppStudio_uninstall_report.json"
popd
pause
exit /b 1
