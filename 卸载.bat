@echo off
chcp 936 >nul
echo ==========================================
echo   CppStudio  卸载 / 注册表清理
echo ==========================================
echo.
echo 本操作只清理 HKCU 文件关联注册表, 不删除任何文件。
echo.
"%~dp0CppStudio.exe" --uninstall --out "%~dp0uninstall_report.json"
if exist "%~dp0uninstall_report.json" (
  echo.
  echo 清理报告:
  type "%~dp0uninstall_report.json"
)
echo.
echo 注册表已清理。请关闭本窗口后手动删除整个 CppStudio 文件夹。
echo 如需保留 output 目录中的源码或程序, 请先复制出来。
echo.
pause
