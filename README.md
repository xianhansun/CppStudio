# CppStudio 2.0

面向 Windows x64 的 C/C++ 单文件编辑器，保留 Dev-C++ 5.11 操作习惯，使用 PySide6 界面和 Rust 核心，支持编译、运行、GDB 调试和混合编码处理。

**[下载 Windows x64 绿色版](https://github.com/xianhansun/CppStudio/releases/latest/download/CppStudio-Windows-x64.zip)** · [所有版本](https://github.com/xianhansun/CppStudio/releases) · [源码构建说明](CppStudio-2.0/README.md#从源码运行与构建开发者)

绿色版完整解压后双击 `CppStudio.exe`。源码仓库需要先构建，再双击根目录的 `启动.bat`。根目录的批处理入口都转到 [当前工程](CppStudio-2.0/)。已注册的安装目录请保持原位。

## 分享给其他人

分享 Release 中的 CppStudio-Windows-x64.zip，或本地构建的 `CppStudio-2.0/releases/CppStudio_分享版.zip`。收件人完整解压到可写的固定目录，双击 `一键关联C文件.bat`。若要改变已有默认程序，双击 `设置默认应用.bat` 并在 Windows 设置中确认。右键菜单也可在“显示更多选项”中查找。

移除时先运行 `卸载.bat` 注销当前用户的关联，再备份个人文件并按需删除解压目录。卸载不会覆盖 Windows 保护的用户选择。

## 目录索引

| 目录 | 用途 |
| --- | --- |
| [CppStudio-2.0](CppStudio-2.0/README.md) | 当前版本使用与构建说明 |
| [src](CppStudio-2.0/src/) 和 [native](CppStudio-2.0/native/) | 编辑器与 Rust 组件 |
| [scripts](CppStudio-2.0/scripts/) 和 [tests](CppStudio-2.0/tests/) | 构建、隔离自检与分享版注册测试 |
| reports（本地生成） | 本地测试报告 |
| CppStudio-2.0/dist、build、output | 分别存放运行组件、构建中间文件和用户编译结果 |
| archive/legacy（仅本机） | 旧工程源码、配置及历史产物，仅供追溯。不要随分享包发送 |

根目录的 `自检.bat` 使用开发环境，对临时副本执行检查。复测已构建的分享包时，在 CppStudio-2.0 目录运行 `.venv\Scripts\python.exe tests\portable_registry.py`。仅使用自己构建的可信压缩包，测试会实际运行包内程序。
