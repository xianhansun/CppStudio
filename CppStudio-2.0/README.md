# CppStudio 2.0

本版由 Rust 负责文件读取与保存、编码初判、混合编码分段及 UTF-8/GBK 编解码。Python 负责歧义提示、UTF-16 兼容和错误处理。保留 PySide6 界面、快捷键和 MinGW 编译调试工具。Windows x64 分享版内置原生模块，接收方无需安装 Rust。


[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Platform: Windows x64](https://img.shields.io/badge/platform-Windows%20x64-blue)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![PySide6 6.12](https://img.shields.io/badge/GUI-PySide6%206.12-41CD52?logo=qt&logoColor=white)

**C/C++ 单文件**编译 / 运行 / 调试定位工具，仿 Dev-C++ 5.11 的菜单与操作习惯，
**不含工程管理器**（无「文件/工程」面板，不处理 `.dev` 工程）。绿色版，解压即用，
仅 Windows x64，无需 Python、无需 Dev-C++、无需管理员权限。

> **普通用户**：到本仓库的 [Releases](https://github.com/xianhansun/CppStudio/releases/latest) 页面下载 `CppStudio-Windows-x64.zip`（绿色版，解压即用，无需 Python）。
> **开发者**：克隆源码后见下方「[从源码运行与构建](#从源码运行与构建开发者)」；
> 本源码仓库只跟踪源码、脚本与文档，不含 MinGW 工具链、打包产物与二进制发布包。

- 界面外壳暗色系；代码编辑区默认 **Dev-C++ 5.11 白底配色 + SynEdit 风格语法高亮**。
- 可选 **「深色主题」** 编辑区方案（`themes\CppStudio_Dark.syntax`），`Ctrl+Shift+E` 切换；
  `Ctrl+Shift+Y` 打开「样式自定义与导出」（属性配色、样式自定义修改区域、导出栏）。
- 16x16 小图标工具栏，可归类功能聚合到末端「功能」下拉栏（5 组，含插件管理入口）。
- **滚动条**：编辑区与输出面板滚动条始终显示（可切自动/隐藏），无箭头圆角滑块，配色随编辑区配色与界面主题自适应；详见「滚动条显示规则与主题适配」。
- **文件标签颜色与图标**：按扩展名区分——头文件（`.h` / `.hpp` / `.hh` / `.hxx` / `.h++`）固定红色（红色 H 文件图标），源文件（`.c` / `.cpp` / `.cc` / `.cxx`）蓝色（蓝色 C 文件图标），其余扩展名不着色（灰白文档图标）；详见「文件标签颜色与图标（按扩展名）」。
- **资源管理器文件图标**：点「文件关联」后，Windows 资源管理器里头文件（`.h` / `.hpp` / `.hh` / `.hxx` / `.h++`）显示红色 C++ 牌图标（`header.ico`），源文件（`.c` / `.cpp` / `.cc` / `.cxx`）显示蓝色 C++ 牌图标（`source.ico`，与应用图标同款）；图标沿用程序图标的圆角牌造型，仅按类别换配色；详见「资源管理器文件图标（头文件红 / 源文件蓝）」。
- **编码转换**：「工具 → 编码转换」可把当前 GBK 文件一键转为 UTF-8（无 BOM / 带 BOM）并写盘，混合编码文件按段识别后可无损统一为 UTF-8/GBK，也可勾选「保存时自动将 GBK 转为 UTF-8（无 BOM）」；详见「编码转换（GBK → UTF-8）」。
- **开放插件接口**：`plugins\` 目录按清单注册，可在「插件 → 插件管理」勾选启用/禁用，插件动作挂到「插件」菜单并拥有独立设置存储；详见「插件接口与插件管理」。
- 新建文件**默认空白，不套用任何初始模板**；可在「工具 → 新建文件模板」选择
  「基础 C++ 框架 / C 框架」，设置写入 `settings.json` 的 `new_file_template`。
- 新建文件首次按 `Ctrl+S` 会弹出「另存为」，可自行选择保存目录与文件名（默认用上次目录），
  不再固定写到项目根的 `untitled.cpp`；之后保存直接覆盖该文件。
- 文件标签栏**右键** → 「在资源管理器中打开所在文件夹」，打开该文件所在目录并选中它；
  未保存的新建文件该项自动禁用。
- **单实例 + 快速打开**：先开软件再双击文件，或连续双击多个源文件，都会合并进同一个窗口，
  不再各开一个 CppStudio 进程；重复打开同一文件只聚焦已有标签，不重载、不丢未保存内容。
  根目录启动器会先判断实例：已有实例时**直接投递文件请求后立即退出**，不再启动 Python 进程
  （实测约 13ms，对比完整启动约 340ms），且全程为 GUI 子系统、不弹控制台黑框；
  单实例存活检测走 Win32 API（`OpenProcess`），不调用 `tasklist` 控制台子进程。
- **单一编辑区**：只有一个软件窗口、一个代码编辑区；打开的多个文件排在顶部标签栏，
  点击标签即可切换文本，关闭标签不影响其余文件；不会为文件开第二个窗口或并排视图。
- 行号栏：**左键按住上下滑动**可从起始行到结束行整行选中光标划过的所有行
  （Keil5 习惯），向上/向下均有效，拖动时行号栏高亮、拖出上下边缘会自动滚动；
  **左键单击**（不拖动）切换断点，右键为编辑器标准菜单；
  拖动期间不弹菜单，松开后选区保留，可直接配合 `Ctrl+/` 批量注释。
- 自绘 `app.ico` 已嵌入根目录 EXE 与打包版 EXE；根目录 `CppStudio.exe` 是免依赖启动器，
  先做单实例路由（复用已开窗口），无实例时才转发到 `dist\CppStudio\CppStudio.exe`。
- 根目录 `header.ico` / `source.ico` 是 Windows 资源管理器按扩展名显示的文件类型图标
  （头文件红色牌 / 源文件蓝色牌，均为应用图标的 C++ 牌面换色），由文件关联写入 `DefaultIcon` 使用。

## 启动与卸载

| 动作 | 方式 |
|---|---|
| 启动 | 双击根目录 `CppStudio.exe` 或 `启动.bat` |
| 注册 9 种 C/C++ 文件类型 | 双击根目录 `一键关联C文件.bat`（直接注册到当前用户，无需管理员） |
| 命令行打开源文件 | `CppStudio.exe <文件.cpp>`（供文件关联调用，参数会转发） |
| 卸载（清注册表） | 双击 `卸载.bat`，或 `CppStudio.exe --uninstall --out <报告.json>`；然后手动删除整个文件夹 |
| 解除文件关联 | `CppStudio.exe --restore --out <报告.json>`，或「工具 → C/C++ 文件关联」 |

首次启动会把本机工具链路径自动写回 `settings.json`，因此**必须解压到可写目录**
（不要放 `C:\Program Files`，也不要只解压单个 exe）。
关闭窗口时把当前窗口位置、大小与最大化状态写入 `settings.json` 的 `window_geometry`，
下次启动自动恢复；配置缺失/损坏或窗口已不在可用屏幕内时安全回落到默认 1120x720。
想让 `.cpp` 双击默认用本软件打开，在「工具 → C/C++ 文件关联」里点「关联」即可。

### 资源管理器文件图标（头文件红 / 源文件蓝）

文件关联同时写入两类 ProgID，使 Windows 资源管理器像 Dev-C++ 5.11 一样按文件类型显示不同颜色的文件图标：

| 类别 | 扩展名 | 注册表 ProgID | DefaultIcon 图标 |
|---|---|---|---|
| 头文件 | `.h` `.hpp` `.hh` `.hxx` `.h++` | `CppStudio.Header` | `header.ico`（红色 C++ 牌：红底渐变 + 白 `C++` + 浅暖色提示符） |
| 源文件 | `.c` `.cpp` `.cc` `.cxx` | `CppStudio.Source` | `source.ico`（蓝色 C++ 牌：与应用图标同款蓝底 + 青提示符） |

- 两类 ProgID 共用同一打开命令（`"<安装根>\CppStudio.exe" "%1"`），资源管理器「类型」列分别显示
  `CppStudio C/C++ 头文件` / `CppStudio C/C++ 源文件`；
- Windows 11 对 `HKLM\Software\Classes` 已有 `OpenWithProgids` 的扩展名（如 `.hh` / `.hxx` / `.cxx`）
  在 `HKCU\...\Explorer\FileExts\<ext>\OpenWithList` 为空时会忽略 HKCU 默认 ProgID 并回退到
  「选择应用」；关联时会在 `OpenWithList` 中登记 `CppStudio.exe`（保留其它程序条目，仅缺失时追加），
  解除关联/卸载时移除本软件写入的记录；
- 写入后调用 `SHChangeNotify(SHCNE_ASSOCCHANGED)` 通知资源管理器刷新关联与图标；
  若仍显示旧图标，按 `F5` 刷新或重新打开文件夹，个别系统需在任务管理器重启「Windows 资源管理器」；
- 资源管理器图标沿用应用图标的牌面造型（圆角渐变牌 + 白色 `C++` + 提示符条 + 右上圆点），
  只按类别换配色：源文件保留原蓝青配色，头文件换成红色牌面（`header.ico` 内不含蓝 / 青像素）；
  软件内标签图标（彩色文档 `H` / `C`）保持原样，两者互不影响；
- 扩展名规则与软件内标签共用 `src/file_colors.py` 的扩展名表（头文件红 / 其它源文件蓝），
  资源管理器图标配色由 `EXPLORER_ICON_PALETTES` 维护，标签图标由 `TAB_ICON_COLORS` 维护；
- Windows 已有默认选择时，需在系统设置里确认变更。
- `header.ico` / `source.ico` 缺失时「关联」会失败并提示重新解压完整分享包（源码目录可运行
  `scripts/make_ico.py` 重新生成）。

### 图标与配色接口（v1，冻结）

图标与配色已整理为统一接口并在 v1 冻结（只增不改）；改色 / 改文件名 / 改名都会触发自测失败。

| 归属 | 资源 / 接口 | 说明 |
|---|---|---|
| 应用图标 | `icons.app_pixmap()` / `icons.app_icon()` / `icons.write_app_ico()` → `app.ico` | 圆角蓝牌 + 白 `C++` + 青色提示符条 + 圆点 |
| 资源管理器图标 | `icons.explorer_file_pixmap(kind, size)` / `icons.write_explorer_file_ico(path, kind)` | `RED` → `header.ico`（红牌）、`BLUE` → `source.ico`（蓝牌，与应用图标同款）；其它类别抛 `ValueError` |
| 软件内标签图标 | `icons.file_tab_pixmap(kind, size, dark=)` / `icons.file_tab_icon(kind, dark=)` | 彩色文档 `H` / `C` 或灰白文档，随暗 / 亮主题，与资源管理器图标互不影响 |
| 工具栏 / 菜单图标 | `icons.tool_icon()` / `icons.icon_for()` / `icons.TOOL_ICON_KEYS` | 18 个工具图标键（按声明顺序） |
| 配色规则（唯一来源） | `file_colors.EXPLORER_ICON_FILES` / `EXPLORER_ICON_PALETTES` / `EXPLORER_GRADIENT_DARKEN` / `explorer_icon_palette(kind)` / `explorer_icon_color(kind)` | 文件名、底色 `base`、提示符 `accent`、圆点 `dot` 与渐变暗端系数；`header.ico`/`source.ico` 文件名也由此处派生到 `associations.ICON_FILES` 与 `scripts/build.py` |
| 标签配色规则 | `file_colors.TAB_TEXT_COLORS` / `TAB_ICON_COLORS` / `tab_text_color()` / `tab_icon_color()` | 软件内标签文字与图标（暗 / 亮主题分档） |

- v1 冻结配色：`RED = {base #D64545, accent #FFC9B8, dot #FFE6DE}`，`BLUE = {base #2E6EA8, accent #3FC1C9, dot #7FE3E8}`，
  渐变暗端 = `base.darker(185)`；文件名 `RED → header.ico`、`BLUE → source.ico`。
- 对外清单：`file_colors.__all__` 与 `icons.__all__`（`ICON_API_VERSION = "1"`）；导出入口只有 `scripts/make_ico.py`
  （`file_colors → icons → 根目录 .ico`），自测校验配色常量、接口清单与两个 `.ico` 的主通道颜色。
- 冻结后不建议改动：`EXPLORER_ICON_*` / `TAB_*` 色值与文件名、`icons` 公开函数名与签名的既有语义、
  `header.ico` / `source.ico` / `app.ico` 的造型与配色、`.ico` 必须位于安装根目录的约定、
  ProgID（`CppStudio.Source` / `CppStudio.Header`）与扩展名划分（头文件红 / 源文件蓝）；
  确需调整时应升 `ICON_API_VERSION` 并同步更新自测中的冻结断言与 README。

### 在其他电脑上注册和设置默认应用

双击 一键关联C文件.bat。脚本调用 --associate，先备份，再注册并回读验证，无需手工导入 REG。
右键文件可选择“使用 CppStudio 打开”，Windows 11 可能需要先点“显示更多选项”。
双击“设置默认应用.bat”，也可从软件的文件关联窗口打开 Windows 默认应用设置。若系统只打开列表，请搜索 CppStudio，按需确认各扩展名的默认值。
注册报告位于 %TEMP%\CppStudio_associations_report.json。移动文件夹后请从新目录重新注册。
不同版本共用 Windows 应用名称和文件类型标识，请只注册一份，切换前先从旧目录解除关联。

1. 必须完整解压到**可写目录**（如 `D:\CppStudio` 或桌面），不要直接在压缩包里双击运行；
   根目录 `CppStudio.exe`、`dist\`、`themes\` 的相对位置不要改。
2. 先双击根目录 `一键关联C文件.bat`；也可打开软件 →「工具 → C/C++ 文件关联」→ 点「关联」。
   窗口第 4 列「Windows 默认(UserChoice)」显示系统当前真正生效的默认应用。
3. 若第 4 列仍显示其它程序（或双击 `.cpp` 仍用旧程序打开），说明 Windows 的
   `UserChoice` 保护锁定了原默认应用，这是系统限制，不是软件或操作问题。此时请手动指定：
   - **Windows 11**：设置 → 应用 → 默认应用 → 按文件类型指定默认应用 → 输入/找到
     `.cpp`（以及 `.c`、`.cc`、`.cxx`、`.h`、`.hpp`、`.hh`、`.hxx`、`.h++`）→ 选择默认值 →
     「选择电脑上的应用」→ 浏览到 `CppStudio.exe`；
   - **Windows 10**：设置 → 应用 → 默认应用 → 按文件类型指定默认应用 → `.cpp` →
     选择其它应用 → 更多应用 → 在这台电脑上查找其它应用 → 选中 `CppStudio.exe`；
   - 或直接右键源文件 → 打开方式 → 选择其它应用 → 勾选「始终使用此应用」。
4. 若关联对话框提示「关联失败：无法写入关联备份」，说明解压目录没有写权限
   （常见于 `C:\Program Files`），把整个文件夹移到用户目录后重试。
5. 若提示「未找到已打包程序」，说明文件解压不完整或只复制了部分目录：确保根目录
   `CppStudio.exe` 与 `dist\CppStudio\CppStudio.exe` 同时存在。

底部「输出 / 调试 / 问题」面板**默认折叠**，启动和每次打开文件时都把完整高度留给代码区；
编译（F9）、运行（F10/F11）、调试（F5）产生结果时自动展开，也可用「视图 → 输出面板」或面板右上角 X 随时手动展开 / 关闭（仅本次会话有效）。

## 编译、运行与键盘输入（F9 / F10 / F11）

**按下 F11「编译运行」后**：先自动保存当前文件（**不弹确认框**；未命名文件才需选择保存路径），
再调用 `toolchain\MinGW64\bin\g++.exe` 编译当前标签页，编译成功才运行；失败则自动切到
「编译输出 / 问题列表」并在状态栏提示，不会弹出黑窗口，也不会关闭窗口或退出软件。

| 运行方式（「运行 → 运行方式」切换，写入 `settings.json`） | 行为 | 适用 |
|---|---|---|
| **临时控制台窗口**（默认） | 为程序新建独立控制台，可键盘输入；程序输出同步镜像到底部「程序输出」页；**程序结束后窗口保留并显示输出，按任意键才关闭** | 竞赛/OJ 类 `cin`/`scanf` 读输入的程序、需要看清运行结果的场景 |
| **输出面板**（Unicode，中文不乱码） | 输出捕获到底部「程序输出」页；页底**「输入(stdin)」栏**输入一行并回车（或点「发送」）写入子进程 stdin；完全不开窗口 | 中文字符串输出、需要保留输出记录 |

**无常驻窗口、无命令行脚本**：打包版由 Rust 启动器直接启动程序，结束后等待按键，
不生成任何 `.bat`/`.cmd` 脚本；仅在 `output\` 下临时生成一个 `cppstudio_console_*.log`
收集原始输出字节，供「程序输出」页按 UTF-8→GBK 解码显示，窗口关闭或点「停止」后立即删除。
运行服务每 250ms 轮询窗口进程，结束时回收句柄、清理临时文件并刷新按钮状态；
打包版为每次编译、面板运行或独立控制台运行创建单独的 Windows 作业对象。点击「停止」、关闭程序或编辑器进程意外退出时，系统会终止该作业内的子进程。运行结束后需要长期驻留的后台程序请在编辑器之外启动。
Rust 负责组装编译参数和启动进程，Qt 继续处理窗口事件、面板输入输出及诊断定位。GDB 同样由独立作业对象托管，Rust 解析 MI2 消息并跟踪断点请求，Qt 显示当前位置和变量。
图形界面按源文件完整路径区分同名文件，编译产物为 `output\<源文件名>-<路径摘要>.exe`。F10 和 Ctrl+F10 只运行当前源文件在本次会话中成功编译的版本。编辑后请用 F11 重新编译并运行。编译失败会使该文件的旧运行记录失效。

- `Ctrl+F10` / 工具栏终端图标：无论当前方式，强制在临时控制台窗口再运行一次。
- 控制台窗口模式下程序 stdout 被重定向到日志再由启动器回放到屏幕；C 标准库默认全缓冲，
  没有换行的提示可能到程序结束才显示，交互式输入仍可直接键盘传给 `cin`/`scanf`。
- 若程序需要输入却没在黑窗口/输入栏里给数据，会一直等待或读到 EOF 后退出——这是
  「按了 F11 好像什么都没发生」的常见原因，不是编译器坏了。

## C++ 标准与蓝桥杯专用预设

工具链 **TDM-GCC 4.9.2** 实测支持的标准（`__cplusplus`）：

| `-std=` | `__cplusplus` | 说明 |
|---|---|---|
| `c++98` / `gnu++98` | `199711` | GCC 4.9.2 默认 `gnu++98` |
| **`c++11`** / `gnu++11` | **`201103`** | **蓝桥杯官方标准** |
| `c++14` / `gnu++14` | `201300` | GCC 4.9 的实验性 C++1y（非最终 201402），比赛不建议 |
| `c++17` 及以上 | — | 不支持：`unrecognized command line option` |

**蓝桥杯官方比赛环境为 Dev-C++ 5.11「支持 C++11 标准」，需在编译选项里手动填 `-std=c++11`**
（严格 ISO C++11，不含 GNU 扩展，不使用 C++14 及以上特性，以与评测环境一致）。
本软件「工具 → C++ 标准 / 比赛预设」提供预设下拉（**蓝桥杯专用** / 通用开发 / 旧版兼容 / 自定义）
与标准下拉，并实时预览将执行的完整编译命令；选择写入 `settings.json` 的
`cxx_preset` / `cxx_standard`，**F9/F11 编译时立即使用 `-std=<所选标准>`**。
交付配置为 `cxx_preset="蓝桥杯专用"`、`cxx_standard="c++11"`。
命令行查询：`CppStudio.exe --std-status --out <报告.json>`。

编译参数：`-finput-charset=<UTF-8|GBK>`、`-std=<所选标准>`、`-g`、`-static-libgcc`；
不改 `-fexec-charset`；编译输出按 UTF-8→ACP 解码进 Unicode 面板，无需 `chcp`。

## 行注释与整行选区

`Ctrl+/`（「编辑 → 切换行注释」）按 Dev-C++ 5.11 习惯切换 `//` 行注释：

- 有选区：批量处理选区覆盖的所有行；选区恰好停在下一行行首时不多算那一行。
- 无选区：只处理光标所在行。
- `// ` 统一插在**每行行首（第 0 列）**，多行选区风格一致；空行不添加；已注释行不会出现 `// //`。
- 全部非空行都已注释 → 整段取消（兼容 `// ` 与 `//` 两种写法）；否则只给未注释行添加。
- 光标列随每行位移平移、选区保留，单次撤销即可回退整批修改。

## 编辑增强

- **成对符号自动补全**：输入 `(` `[` `{` `"` `'` `<` `“` `‘` 时自动补出对应闭符号，
  光标停在中间；再输入该闭符号会**智能跳过**而不重复插入；选中文本时按开符号直接包裹选区；
  退格落在空的成对符号中间时两侧一起删。`// ` 之后的内容与字符串/注释内的符号不会被误判。
  `<` 只在模板/头文件语境补 `>`（如 `vector<int>`、`#include <...>`），比较运算 `a < b` 不补。
- **换行自动缩进**：回车继承当前行缩进，`{` `(` `[` 后增一级（4 空格）；
  光标后紧跟闭合括号时自动把闭合括号另起一行并回到原缩进。
- **匹配括号高亮**：光标位于或选中某个括号时，成对高亮匹配的另一个括号。
- **预处理行整行同色**：以 `#` 开头的行（`#include`、`#define` 等，`#` 前允许空白）
  整行统一用预处理分类颜色，后面的关键字 / 数字 / 头文件 / 字符串不再拆成多种颜色；
  处于块注释内的 `#` 行仍按注释处理。
- **缩进辅助线**：按缩进层级绘制 VSCode 式竖直参考线，随编辑区配色变化。
- **Tab / Shift+Tab**：选中多行时整体缩进 / 反缩进；未选中时处理当前行。
- **双击选词 / 三击选行**：符合常见编辑器操作习惯。
- **查找替换**：`Ctrl+H` 打开非模态对话框，支持「查找下一个 / 替换 / 全部替换」、
  区分大小写、全词匹配。Rust 按文档版本缓存搜索位置和括号配对，非 ASCII 大小写匹配沿用 Qt。全部替换不再限制 20,000 处，`Ctrl+Z` 可回退。
- **撤销光标保护**：`Ctrl+Z` / `Ctrl+Y` 后光标停留在对应的编辑位置并保持可见，不跳回首行；
  光标常亮不闪烁，编辑时高亮按需刷新，避免逐字符重绘造成的闪烁与误操作。
- 多个程序文件以标签页在**同一窗口**的**同一个编辑区**集中管理，切换 / 关闭 / 另存互不干扰；
  不会为每个文件启动新的 CppStudio 进程，也不会开并排视图。

## 滚动条显示规则与主题适配

修改模块：`src/scrollbars.py`（模式常量、策略与 QSS 生成）、`src/theme.py`（浅/深色与外壳配色派生）、
`src/editor.py`（`CodeEditor.set_scrollbar_mode`）、`src/main_window.py`（菜单、同步、持久化）、
`src/settings_schema.py`（`scrollbar_mode` 校验，非法值回落默认）。

入口：`视图 → 滚动条`（三个互斥勾选项）。配置项为 `settings.json` 的 `scrollbar_mode`：

| 模式 | 值 | 显示规则 |
|---|---|---|
| 始终显示（默认） | `always` | 代码编辑区与三个底部输出面板的纵向+横向滚动条常显；内容不足以滚动时滑块置灰不可拖 |
| 自动 | `auto` | 内容超出可视区时才显示（`ScrollBarAsNeeded`），纵/横各自独立判断 |
| 隐藏 | `hidden` | 纵向+横向滚动条隐藏，仍可用鼠标滚轮、方向键与 PgUp/PgDn 滚动（已自测滚轮） |

- 作用范围：每个文件标签的 `CodeEditor`，以及「编译输出 / 程序输出 / 调试输出」只读面板。
  表格、列表、对话框内滚动条保持系统默认按需显示，但统一套用当前界面主题的滚动条样式，
  不受该开关影响。
- 外观：无箭头、12px 宽、圆角滑块，悬停/按下/禁用有独立明度；编辑区滚动条颜色由当前编辑区
  配色（5.11 白底 / 深色主题）按比例派生，输出面板与界面外壳随「暗色 / 亮色」界面主题切换。
- 同步：切换模式立即应用到现有标签与输出面板，并调用 `_save_settings()` 原子写入配置；
  新建/打开文件、启动、切换编辑区配色与缩放时都会重新套用；`sanitize_settings` 对未知值回退 `always`。

## 文件标签颜色与图标（按扩展名）

修改模块：`src/file_colors.py`（扩展名 → 颜色映射表，文字色阶 `TAB_TEXT_COLORS` 与图标主体色
`TAB_ICON_COLORS`）、`src/icons.py`（`file_tab_icon()` 自绘 16–48px 文档图标并缓存）、
`src/main_window.py`（`_apply_tab_colors` / `_set_tab_title`，打开/切换/拖动/另存/主题切换时同步图标与文字色）、
`src/theme.py`（标签样式表不再固定文字色，改由代码逐标签 `setTabTextColor` 设置）。

第一阶段仅支持蓝 / 红两色，颜色作用于顶部文件标签的**文件图标与文字**（不改文件名与任何编辑/编译逻辑）：

| 类别 | 扩展名 | 文件图标（暗 / 亮主体色） | 未选中文字（暗 / 亮） | 选中文字（暗 / 亮） |
|---|---|---|---|---|
| 头文件（固定红） | `.h` `.hpp` `.hh` `.hxx` `.h++` | 红色文档 + 白色 `H`（`#E53935` / `#C62828`） | `#FF6B6B` / `#C62828` | `#FFD6D6` / `#FFE0E0` |
| 其他着色（蓝） | `.c` `.cpp` `.cc` `.cxx` | 蓝色文档 + 白色 `C`（`#1E88E5` / `#1565C0`） | `#4FC3F7` / `#1565C0` | `#CFE8FF` / `#D8ECFF` |
| 未登记 | 其余（`.txt` / `.md` / 无扩展名等） | 灰白文档 + 行线（不使用红 / 蓝） | 主题前景色 | 白色 |

- 映射集中维护：`src/file_colors.py` 的 `HEADER_EXTENSIONS` / `SOURCE_EXTENSIONS` 两张集合派生
  `EXTENSION_COLORS` 映射表，文字与图标共用同一套 `color_kind()` 判定；扩展名不区分大小写，
  多后缀按最后一个后缀判定（`a.tar.h` 判为头文件，`a.hpp.bak` 不着色）。
- 红色只可能落到头文件：模块导入时校验两张集合不相交、`RED` 只属于 `HEADER_EXTENSIONS`，
  运行时 `color_kind()` 先判头文件，`tab_text_color()` 与 `tab_icon_color()` 对非红 / 蓝类别返回 `None`；
  未登记或非头文件扩展名不会得到红色（图标也不会选中红色主体色）。
- 文件图标：`icons.file_tab_icon(kind, dark=...)` 在 64×64 坐标系绘制后按 16/20/24/32/48px 栅格化
  （`QPainter` 矢量绘制，不依赖外部素材，`QIcon` 按 `(类别, 主题)` 缓存）；彩色文档带白色描边与右上折角，
  在深 / 浅标签底以及选中标签的蓝色高亮底上都保持清晰轮廓；未登记扩展名使用灰白文档图标，不带红 / 蓝。
- 选中标签沿用主题蓝色高亮底，文字使用同色系浅色阶保证对比度，图标自带白描边因此不随选中态换色；
  底部输出面板标签仍用原主题前景色 / 白色且不带文件图标，不受影响。
- 动态同步：打开/新建、编辑出现 `*`、另存为改变扩展名、切换/关闭/拖动标签、切换暗 / 亮界面主题时
  都会重新套用图标与文字颜色。
- Windows 资源管理器的文件图标使用同一套红 / 蓝规则：头文件显示 `header.ico`（红色 C++ 牌），
  源文件显示 `source.ico`（蓝色 C++ 牌，与应用图标同款）；由 `src/associations.py` 在关联时写入 `DefaultIcon`，
  详见「资源管理器文件图标（头文件红 / 源文件蓝）」。

## 编码转换（GBK → UTF-8）

修改模块：`src/encoding_service.py`（`ENCODING_TARGETS` / `target_info()` / `encode_as()`）、
`src/main_window.py`（「编码转换」子菜单与 `convert_current_encoding` /
`convert_all_open_to_utf8` / `set_auto_utf8_on_save`，`save_current` 自动转码）、
`src/settings_schema.py`（`auto_utf8_on_save` 校验，默认 `False`）。

入口：顶部 `工具 → 编码转换`（功能栏「工具与帮助」同步提供「当前文件转 UTF-8」与批量入口）：

| 菜单项 | 行为 |
|---|---|
| 当前文件转 UTF-8（无 BOM） (`Ctrl+Shift+U`) | 把当前标签页按 UTF-8 无 BOM 重新编码并立即写盘，保留原换行与末尾换行；GBK 文件一键转换 |
| 当前文件转 UTF-8（带 BOM） | 同上，目标为 UTF-8 BOM |
| 当前文件转 GBK/CP936 | 反向转换；遇到 GBK 无法表示的字符时停止转换并提示使用 UTF-8 |
| 保存时自动将 GBK 转为 UTF-8（无 BOM） | **设置项**（可勾选，写入 `settings.json` 的 `auto_utf8_on_save`，默认关闭）：勾选后保存 GBK 文件时自动转为 UTF-8（无 BOM）并写盘 |
| 所有已打开 GBK 文件转 UTF-8（无 BOM）... | 批量转换当前窗口所有 GBK 系文件并保存；无替换符的混合编码文件一并无损转换，含无法识别字节（替换符）的文件跳过并提示 |

规则与保护：

- 转换前确认源编码；已是目标编码时不写盘并保持字节不变（幂等）。转换保留原文件的换行风格
  （CRLF/LF）与末尾换行，并同步更新文档编码元数据、状态栏编码标签与面板显示，不改动编辑区文本。
- **混合编码逐段识别**：同一文件同时含 UTF-8 与 GBK 字节序列时，打开不再整篇按 GBK 解码，
  而是逐段识别（UTF-8 段按 UTF-8、GBK 段按 GBK；紧邻无 ASCII 分隔、GBK 尾字节落在 0x40-0x7E 也能正确拆开），
  两段中文均正常显示；只有两种编码都无法解码的字节才记 `U+FFFD` 替换符并计入替换符数量。
  打开确认框提供「按混合编码逐段识别打开（推荐）/ 全部按 GBK / 全部按 UTF-8 / 取消」。
- 转换混合编码文件（无替换符）时确认框说明将按段识别结果无损统一为目标编码，选「是」后
  UTF-8 段与 GBK 段都按原文转为 UTF-8（或 GBK/带 BOM），不再把 UTF-8 段写成乱码；
  含无法识别字节（U+FFFD）时确认框提示这些位置会保留为替换字符，选「否」不做任何修改；
  目标为 GBK 且含字符集外字符时拒绝保存，请改用 UTF-8。
- 写盘失败时保留编辑内容和修改标记，并尝试恢复已有文件的原始字节。若恢复失败，请立即另存为新文件。
- 「保存时自动转码」作用于源编码为 GBK 的文档及无替换符的混合编码文档；混合编码原地保存时
  按原主编码统一写回并刷新元数据，另存为后清除混合标记；「另存为」里显式选择 GBK 不受该设置影响；
  开启该设置后，未修改的 GBK 文件按 `Ctrl+S` 也会转为 UTF-8（无 BOM）。
- 未命名文件转换只更新编码元数据并标记待保存，首次保存仍走「另存为」。
- 配置示例：`"auto_utf8_on_save": true`；旧版 `settings.json` 缺省时自动补 `false`，
  默认行为与原有字节保真保存完全一致。

## 插件接口与插件管理

修改模块：`src/plugins.py`（清单发现、注册表、`PluginAPI`、启停/回滚/设置存储）、
`src/plugin_dialog.py`（非模态插件管理对话框）、`src/paths.py`（`PLUGINS_DIR = <安装根>/plugins`）、
`src/main_window.py`（`插件(&P)` 菜单、管理入口、重扫/打开目录）、`src/settings_schema.py`
（`plugins` / `plugin_settings` 校验）、`plugins/sample_header/`（内置示例插件）。

### 注册方式（清单 + 入口）

插件放在 `<安装根>/plugins/<插件目录>/` 下（源码版与打包版同规则，分享包已带示例）：

```
plugins\sample_header\
├─ plugin.json      清单（注册依据）
└─ plugin.py        入口：register(api) 必填，unregister(api) 可选
```

```json
{
  "id": "sample_header",
  "name": "示例插件：插入文件头注释",
  "version": "1.0.0",
  "api_version": "1",
  "entry": "plugin.py",
  "description": "演示用，默认禁用",
  "default_enabled": false
}
```

- 启动或点「重新扫描插件」时扫描 `plugins\*\plugin.json` 并登记到插件目录（**注册**）；
  目录缺失/无 `plugin.json`/JSON 损坏/id 非法或重复/`api_version` 不是 `"1"`/
  `entry` 不是 `.py`、不存在或越出插件目录 → 记为错误条目，在管理窗口显示原因且不可勾选，
  不影响其他插件与主程序。
- 只有**启用**时才动态导入入口并调用 `register(api)`；插件在 `register` 里用
  `api.add_action(...)` 把动作加到顶部「插件」菜单。
- `default_enabled` 仅在 `settings.json` 的 `plugins` 未显式配置该 id 时生效；未写时默认 `false`。

### 启用 / 禁用与配置入口

- **界面入口**：顶部 `插件 → 插件管理…`（功能栏「工具与帮助 → 插件管理…」同入口）列出
  名称/ID、版本、状态、说明，勾选后点「应用」；另有「重新扫描」「打开插件目录」。
  `插件 → 重新扫描插件` 不改变启用偏好，`插件 → 打开插件目录` 在资源管理器中打开 `plugins\`。
- **配置文件 settings.json**：

```json
{
  "plugins": { "sample_header": true },
  "plugin_settings": { "sample_header": { "run_count": 2 } }
}
```

  `plugins` 为 `{插件 id: bool}`；`plugin_settings` 为 `{插件 id: {键: JSON 值}}` 的插件私有设置，
  由 `PluginAPI.get_setting / set_setting` 读写。两处均经 `sanitize_settings` 过滤非法 id 与类型。
- **启用**：加载入口 → 调 `register(api)` → 动作进入「插件」菜单；失败（导入异常、
  缺少 `register`、`register` 抛错）自动回滚已加动作、卸载模块，状态置 `failed`，配置写回 `false`。
- **禁用**：先调可选 `unregister(api)`，再自动移除该插件全部动作并清理 `sys.modules` 模块缓存。
  禁用不影响该插件的 `plugin_settings`（下次启用可继续使用）。
- **写入示例**：复制 `plugins\sample_header` 改名 → 修改 `plugin.json` 的 `id/name` →
  改 `plugin.py` → 软件内「重新扫描插件」→ 勾选「应用」。源码开发时不要在 `src\` 下放置插件，
  分享包只需携带 `plugins\` 目录。

### PluginAPI v1 调用约定

| 成员 | 约定 |
|---|---|
| `api.api_version` / `api.plugin_id` / `api.app_name` / `api.window` | 只读标识与主窗口引用；`api_version` 当前为 `"1"` |
| `api.active_editor()` | 当前标签页 `CodeEditor`；没有打开文件时返回 `None` |
| `api.add_action(text, callback, tooltip="", shortcut="")` | 向「插件」菜单追加 `QAction` 并返回；`callback()` 必须为无参可调用对象；短字符串如 `"Ctrl+Alt+H"`；仅启用期间可调用，否则抛 `RuntimeError` |
| `api.get_setting(key, default=None)` | 读取当前插件私有设置；不存在返回 `default` |
| `api.set_setting(key, value)` | 写入并立即持久化；`value` 必须可 JSON 序列化（NaN/Inf/对象会被拒绝并抛 `ValueError`），返回 `True` |
| `api.show_status(text, timeout=5000)` | 主窗口状态栏提示 |
| `api.open_file(path)` | 请求主窗口按正常编码判定流程打开本地文件，不存在或打开失败返回 `False` |

- 动作回调抛异常时由插件管理器捕获并弹出「插件错误」提示框，不向外冒泡、不使软件崩溃；
  该插件仍保持启用，可修正后禁用/重新启用。
- 插件是运行在主进程内的本地 Python 代码，拥有与主程序相同权限；请只放置并启用可信插件，
  启用前可在「插件管理」中核对目录与说明。
- 与既有功能的兼容：默认示例插件禁用，不启用插件时菜单、编辑、编译运行调试、保存与设置行为不变；
  新增菜单入口与设置字段会被旧版 `settings.json` 的安全校验自动补默认值。

## 快捷键方案（菜单中逐项标注，另有「帮助 → 快捷键一览」）

| 功能 | 快捷键 | 所在菜单 / 功能栏 |
|---|---|---|
| 新建 / 打开 / 保存 / 另存为 / 关闭标签 | Ctrl+N / Ctrl+O / Ctrl+S / Ctrl+Shift+S / Ctrl+W | 文件 |
| 查找 / 查找替换 | Ctrl+F / Ctrl+H | 搜索 |
| **切换行注释**（5.11 风格，多行 / 当前行） | **Ctrl+/** | 编辑 / 功能栏 |
| 编译 / 运行 / 编译运行 | F9 / F10 / F11 | 运行 |
| 在控制台窗口运行 | Ctrl+F10 | 运行 / 功能栏 |
| 停止运行与调试 | Ctrl+Break | 运行 |
| 开始/继续调试 | F5 | 调试 |
| 切换断点（也可点击行号栏） | Ctrl+B | 调试 |
| 单步跳过 / 单步进入 | F8 / F7 | 调试 |
| 停止调试 | Shift+F5 | 调试 |
| 放大 / 缩小 / 重置缩放 | Ctrl++ / Ctrl+- / Ctrl+0 | 视图 |
| **界面缩放（滚轮）** | **Ctrl+滚轮** | 全局 / 视图 |
| 切换界面主题 | Ctrl+Shift+T（或「主题」菜单） | 工具 / 主题 |
| 切换编辑器配色（5.11 默认 ⇄ 深色主题） | Ctrl+Shift+E | 工具 / 主题 |
| 样式自定义与导出 | Ctrl+Shift+Y | 工具 / 主题 / 功能栏 |
| 当前文件转 UTF-8（无 BOM） | Ctrl+Shift+U | 工具 → 编码转换 / 功能栏 |
| 文字样式选择 | Ctrl+Shift+F | 工具 |

调试基于 gdb 7.8.1 MI2：断点、单步、继续、停止、当前执行行高亮、局部变量表；
编译错误可在「问题列表」**双击**跳转到 文件:行:列（Keil5 习惯）；跳转后输出/问题面板保持展开，
方便连续查看下一条错误，编译失败时也不会立刻收起或退出。
文件保存支持 UTF-8 无 BOM / UTF-8 BOM / GBK 判定与保真写回，歧义时弹窗，不静默转换；
「工具 → 编码转换」可把 GBK 一键转为 UTF-8（无 BOM/带 BOM），或勾选「保存时自动将 GBK 转为 UTF-8（无 BOM）」；
保存前核对磁盘内容，检测到外部修改或删除会停止写入，请另存为新文件后核对。保存采用**原地覆写**（不生成 `.tmp` 再替换），保留文件身份，桌面图标位置不会被重置。

**有意不做**：工程(.dev)管理、项目树、类浏览器、代码补全（智能提示）、多语言包、
AStyle 集成、检查更新、全部重编译/清除、逐项自定义快捷键。
（新建文件的**可选模板**是简单的文本预设，不是模板向导。）

## 目录结构

分享包解压后的结构（**只含运行与使用所需文件，不含源码、缓存、自检夹具与预览图**）：

```
CppStudio\
├─ CppStudio.exe                  免依赖启动器（双击这里启动）
├─ 启动.bat                       等效启动方式
├─ 一键关联C文件.bat               按当前目录直接注册并校验（9 个 C/C++ 类型 + 打开方式 + 系统设置应用注册）
├─ 卸载.bat                       清理 HKCU 文件关联注册表（不删文件）
├─ README.md                      使用说明（本文件）
├─ app.ico                        应用主图标（启动器 / 主程序 EXE 与窗口）
├─ header.ico                     资源管理器头文件图标（红色 C++ 牌，.h/.hpp/.hh/.hxx/.h++）
├─ source.ico                     资源管理器源文件图标（蓝色 C++ 牌，应用图标同款，.c/.cpp/.cc/.cxx）
├─ settings.json                  独立配置，首次启动自动写入本机工具链路径
├─ dist\CppStudio\                主程序 CppStudio.exe + _internal 运行库（免 Python）
├─ toolchain\MinGW64\             TDM-GCC 4.9.2（g++ / gcc）+ gdb 7.8.1
├─ themes\CppStudio_Dark.syntax   暗色主题样式文件（自定义修改区域 + 导出栏）
├─ plugins\sample_header\         示例插件（plugin.json + plugin.py，默认禁用；可自行新增插件目录）
└─ output\                        空目录，存放编译产物 .exe
```

目录层级 `dist\CppStudio\CppStudio.exe` 是程序定位工具链与配置的依据，**请勿改动结构**。

### 源码目录（开源仓库结构）

```
CppStudio\                      GitHub 仓库根目录（只跟踪源码 / 脚本 / 文档）
├─ LICENSE                      MIT 许可证
├─ .gitignore / .gitattributes  忽略规则与行尾策略（夹具与 .syntax 字节保真）
├─ README.md                    使用说明（本文件）
├─ src\                         Python 源码（打包时只含此目录及其依赖）
│  ├─ main_window.py            主窗口、菜单/工具栏/功能栏、标签与文件操作、保存回滚
│  ├─ paths.py                  路径与全局常量（源码版 / 打包版统一，frozen 兼容）
│  ├─ settings_schema.py        settings.json 默认值、类型校验、原子写入
│  ├─ cli.py                    命令行入口（关联/卸载/状态/自检钩子）与结果输出
│  ├─ compiler_service.py       g++ 编译/运行/控制台镜像、诊断解析、进程清理
│  ├─ debug_service.py          gdb MI2 调试会话
│  ├─ editor.py                 编辑器（行号栏、缩放、成对补全、缩进、注释、跳转）
│  ├─ encoding_service.py       UTF-8/GBK 判定、保真写回与编码转换
│  ├─ style_dialog.py           样式自定义与导出对话框
│  ├─ syntax_theme.py           主题样式文件解析/序列化
│  ├─ theme.py                  UI 主题与 5.11 配色常量（含滚动条样式生成）
│  ├─ file_colors.py            文件标签按扩展名着色的规则表（头文件红 / 源文件蓝）与文字/图标色阶
│  ├─ associations.py           HKCU 文件关联（可逆、带备份与幂等清理）
│  ├─ scrollbars.py             滚动条显示规则（auto/always/hidden）与统一 QSS
│  ├─ plugins.py                插件清单发现 / 注册表 / PluginAPI / 启停与设置存储
│  ├─ plugin_dialog.py          插件管理对话框（勾选启用/禁用、重扫、打开插件目录）
│  ├─ applog.py                 轻量运行日志（logs\cppstudio.log，512KB 轮转，未捕获异常记录）
│  └─ icons.py                  自绘图标（含按扩展名着色的文件标签类型图标）
├─ plugins\sample_header\      内置示例插件（默认禁用；manifest + 入口）
├─ themes\CppStudio_Dark.syntax 内置暗色主题样式文件
├─ tests\selftest.py            集成自测（编码/编译/调试/主题/文件标签颜色/滚动条/插件/打包版/关联/启动器）
├─ tests\fixtures\              自测夹具（编码样本、练习源码、基准样式.syntax）
├─ scripts\build.py             一键构建：启动器 → PyInstaller → 可选分享包 ZIP
├─ scripts\make_ico.py          由矢量绘制导出 app.ico、header.ico、source.ico 与图标预览
├─ launcher.cpp / launcher.rc   根目录免依赖启动器源码与图标资源
├─ CppStudio.spec               PyInstaller 打包配置（路径相对 spec 所在目录）
├─ 构建.bat / 自检.bat / 启动.bat / 卸载.bat
├─ requirements.txt             源码运行/打包依赖（仅 PySide6-Essentials + PyInstaller）
├─ app.ico                      应用主图标
└─ header.ico / source.ico      资源管理器文件类型图标（头文件红牌 / 源文件蓝牌，应用图标换色）
```

以下目录/文件**不入库**（已写入 `.gitignore`），由构建脚本生成或使用者在本地放置：

- `toolchain\MinGW64\`：TDM-GCC 4.9.2（`g++` / `gcc` / `gdb` / `windres`）——源码运行、打包、自测都需要它，请自行下载解压到此位置（见下一节）。
- `dist\`、`build\`、`CppStudio.exe`（根目录启动器）、`CppStudio_分享版.zip`、`output\`、`logs\`、`selftest_data\`、`.venv\`。
- `settings.json`、`associations_backup*.json`：本机配置与文件关联备份。

## 从源码运行与构建（开发者）

环境要求：Windows x64、Python 3.13、Git、Rust stable MSVC 和 Visual Studio C++ 构建工具。构建脚本通过 Cargo 锁定 PyO3 依赖，编译 native/src/lib.rs 并将 cppstudio_native.pyd 打入分享包。

1. 克隆并进入 2.0 工程目录：
   ```bat
   git clone https://github.com/xianhansun/CppStudio.git
   cd CppStudio\CppStudio-2.0
   ```
2. 创建虚拟环境并安装依赖：
   ```bat
   py -3.13 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. 准备工具链（不入库）：下载 **TDM-GCC 4.9.2**（`tdm64-gcc-4.9.2.exe`，32/64 位版皆可，解压后取 `bin\`、`include\`、`lib\` 等目录），
   放到 `toolchain\MinGW64\`，确认存在 `toolchain\MinGW64\bin\g++.exe` 与 `gdb.exe`。
4. 源码直接运行：
   ```bat
   .venv\Scripts\python.exe src\main_window.py
   ```
5. 打包（生成根目录启动器 `CppStudio.exe` 与 `dist\CppStudio\`）：
   ```bat
   .venv\Scripts\python.exe scripts\build.py
   ```
   追加 `--zip` 同时重建脱敏的 `releases/CppStudio_分享版.zip`；`--skip-launcher` / `--skip-app` 可跳过对应步骤；
   构建信息写入 `build\build_info.json`（两个 EXE 的 sha256 与大小）。也可双击 `构建.bat`。
6. 自测（**需先完成一次打包**，自测会调用打包版与根目录启动器）：
   ```bat
   .venv\Scripts\python.exe tests\selftest.py
   ```
   也可双击 `自检.bat`。自测只使用 `tests\fixtures\` 与本项目内夹具，不读取开发机桌面文件；
   旧工作区 P0 回归仅在设置了环境变量 `CPPSTUDIO_P0_WORKSPACE` 时执行，否则打印 SKIP。
   自测创建的窗口使用出厂配置且不写 `settings.json`；日志重定向到 `.tmp\logs`；
   关联测试在独立临时注册表分支运行，结束后清理，不修改日常关联。生成分享包后可运行 `.venv\Scripts\python.exe tests\portable_registry.py` 复测。
   滚动条/插件用例使用临时插件目录与 `persist_window=False` 窗口，不写用户配置。
   全部用例应输出 PASS（无 FAIL）后结束。

> 说明：`requirements.txt` 中的 PySide6-Essentials 与 PyInstaller 为当前锁定版本；
> 升级版本后请重新执行完整自测与打包，确认打包版与分享包校验通过。

## 运行日志与健壮性说明

- **日志位置**：`logs\cppstudio.log`（单文件上限 512KB，超限自动轮转为 `cppstudio.log.1`）。
  可用环境变量 `CPPSTUDIO_LOG_DIR` 重定向日志目录（自测即重定向到 `.tmp\logs`，不污染安装目录）。
  日志写入失败（如只读目录）会静默退化为不记录，绝不影响主程序功能。
- **记录内容**：仅记录异常与关键失败事件（配置读写失败、非法 `.syntax`/主题回退、编译启动失败、
  gdb 启动/停止异常、插件清单读取与持久化失败、文件打开失败、问题跳转异常、未捕获异常堆栈），
  不记录源码内容、不涉及用户隐私。
- **输入校验与异常兜底**：
  - `settings.json` 超过 2MB、损坏、顶层非对象、字段含 NUL/控制字符或非法路径时自动回落到默认值/安全值；
  - `.syntax` 样式文件缺键、行长度不足、颜色下标越界时使用安全默认值，不再抛异常；
  - 样式导出禁止绝对路径、`..` 与越出安装目录的路径（越界时明确报错且不改写配置）；
  - 编译器输出按字节流增量解码（UTF-8 / GBK 自动判定、跨读取块的多字节中文不会被截断）；
  - 编译输出目录不可写时不再崩溃，改为在输出面板提示「输出目录不可用」；
  - 控制台运行通过环境变量传递 exe/日志路径，路径含 `%`、`&`、空格等字符也能正确运行；
  - 插件目录不可读/清单异常、插件动作抛异常、配置持久化失败均被隔离并记录，不影响主程序；
  - 调试会话结束后释放 `QProcess` 并清空断点号、缓冲区与待处理断点，避免二次调试串用旧状态。


## 卸载与注册表清理

双击 卸载.bat，或在系统已安装的应用中卸载 CppStudio。仅清理当前用户的应用注册、默认应用候选、右键命令和打开方式条目，保留 Windows 管理的 UserChoice。
如果原关联备份可用且当前关联仍指向本程序，则恢复原有处理程序。脚本报告位于 %TEMP%\CppStudio_uninstall_report.json。
卸载成功后，备份个人代码，再手动删除已解压的程序目录。请勿删除其它版本所在的父目录。

### 调试和大文件回归测试

使用 Python 运行 tests/debug_editor.py，可传入 dist/CppStudio/_internal 验证打包后的原生模块。覆盖 GDB 单步、断点增删、变量读取及退出，并对 25,000 行混合文本执行查找、50,000 处替换和撤销。默认自检的文件关联写入测试使用隔离测试键。

### 进程管理回归测试

构建后运行 Python 脚本 tests/process_jobs.py。可以传入打包目录 dist/CppStudio/_internal 来测试随包分发的原生模块与启动器。测试会创建临时进程和独立控制台，覆盖标准输入输出、超时取消、关闭窗口、异常退出与子进程清理。

### 原生编码回归测试

构建后运行 Python 脚本 tests/native_encoding.py，可附加旧版 src/encoding_service.py 的路径作为对照。测试覆盖 GBK 字节对、基本多文种平面字符、混合编码、截断字节、文件读取与换行策略。构建时从 Python 标准库生成 GBK 映射，无需接收方另装编码库。

## 参与贡献

- **问题反馈 / 功能建议**：在本仓库 **Issues** 提交，请附上复现步骤、软件版本（`build\build_info.json` 或关于对话框）、
  相关配置字段与 `logs\cppstudio.log` 中的报错片段；提交前请去掉本机路径、用户名等隐私信息。
- **代码贡献**：Fork → 新建分支 → 修改 → 执行全量自测确认全部 PASS → 提交 Pull Request，并在描述中说明改了什么、为什么改、如何验证。
- **约定**：保持「单文件编译 / 运行 / 调试定位、无工程管理器」的产品定位；新增第三方依赖需说明理由
  （当前运行期仅 PySide6-Essentials）；修改 `src\` 后请同步补充 `tests\selftest.py` 用例，
  并重新执行 `scripts\build.py --zip` 确认打包版与分享包校验通过。

## 开源许可

- 本项目源码以 **MIT License** 发布，详见 [LICENSE](LICENSE)。
- 第三方组件：
  - **PySide6 / Qt for Python**（LGPLv3）——GUI 框架，随打包版与分享包分发；
  - **TDM-GCC 4.9.2**（MinGW64 `g++` / `gcc` / `gdb`，GPLv3 + GCC Runtime Library Exception）——
    仅随 Release 分享包分发，用于编译用户自己的 C/C++ 代码；本源码仓库不包含工具链二进制。
- 本仓库不跟踪任何二进制产物（`toolchain\`、`dist\`、`build\`、`CppStudio.exe`、`CppStudio_分享版.zip` 等），
  均由构建脚本生成或由使用者在本地放置。
