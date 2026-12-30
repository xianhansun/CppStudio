@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if not exist "CppStudio.exe" goto fail
if not exist "dist\CppStudio\CppStudio.exe" goto fail
start "" /wait ".\CppStudio.exe" --associate --out "%TEMP%\CppStudio_associations_report.json"
if not "%errorlevel%"=="0" goto fail
echo 已注册 9 种 C/C++ 文件。右键可选“使用 CppStudio 打开”，Windows 11 可查看“显示更多选项”。
echo Windows 已选的默认程序需要本人确认。如需修改，双击“设置默认应用.bat”。
echo 报告 "%TEMP%\CppStudio_associations_report.json"
popd
pause
exit /b 0
:fail
echo 操作失败。请完整解压到可写目录，检查文件和权限。
echo 如已生成报告，请查看 "%TEMP%\CppStudio_associations_report.json"
popd
pause
exit /b 1
