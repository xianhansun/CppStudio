/* CppStudio 免依赖启动器：不依赖 Python / venv。
 *
 * 启动流程：
 *   1) 先按项目根路径的 SHA1 定位单实例标记 %TEMP%\CppStudio_<hash>\owner.json；
 *   2) 若已有实例存活：直接把命令行参数写成请求 JSON 后退出，不启动 Python 进程
 *      （双击打开文件几乎瞬时，且不会出现 tasklist 的控制台黑框）；
 *   3) 否则：转发到 dist\CppStudio\CppStudio.exe 并同步等待，保证 --associate /
 *      --selftest-* 等命令行模式可正确取结果。
 * 资源里嵌入 app.ico，作为根目录 EXE 与注册表文件关联显示的图标。
 */
#include <windows.h>
#include <string>
#include <cstring>
#include <vector>
#include <ctime>

/* ---------- SHA1（纯 C 实现，避免依赖 CryptoAPI 与哈希字符串编码问题） ---------- */
struct SHA1 {
    unsigned int h0, h1, h2, h3, h4;
    unsigned char buf[64];
    unsigned int blen;
    unsigned long long total;
    SHA1() : h0(0x67452301), h1(0xEFCDAB89), h2(0x98BADCFE), h3(0x10325476),
             h4(0xC3D2E1F0), blen(0), total(0) {}
    static unsigned int rol(unsigned int v, int n) { return (v << n) | (v >> (32 - n)); }
    void block(const unsigned char *p) {
        unsigned int w[80];
        for (int i = 0; i < 16; i++)
            w[i] = (p[i*4] << 24) | (p[i*4+1] << 16) | (p[i*4+2] << 8) | p[i*4+3];
        for (int i = 16; i < 80; i++) w[i] = rol(w[i-3] ^ w[i-8] ^ w[i-14] ^ w[i-16], 1);
        unsigned int a = h0, b = h1, c = h2, d = h3, e = h4;
        for (int i = 0; i < 80; i++) {
            unsigned int f, k;
            if (i < 20)      { f = (b & c) | ((~b) & d); k = 0x5A827999; }
            else if (i < 40) { f = b ^ c ^ d;            k = 0x6ED9EBA1; }
            else if (i < 60) { f = (b & c) | (b & d) | (c & d); k = 0x8F1BBCDC; }
            else             { f = b ^ c ^ d;            k = 0xCA62C1D6; }
            unsigned int t = rol(a, 5) + f + e + k + w[i];
            e = d; d = c; c = rol(b, 30); b = a; a = t;
        }
        h0 += a; h1 += b; h2 += c; h3 += d; h4 += e;
    }
    void update(const unsigned char *d, unsigned int n) {
        total += n;
        while (n) {
            unsigned int take = 64 - blen; if (take > n) take = n;
            memcpy(buf + blen, d, take); blen += take; d += take; n -= take;
            if (blen == 64) { block(buf); blen = 0; }
        }
    }
    std::string hex12() {
        unsigned long long bits = total * 8;
        unsigned char pad = 0x80; update(&pad, 1);
        unsigned char z = 0; while (blen != 56) update(&z, 1);
        unsigned char len[8];
        for (int i = 0; i < 8; i++) len[i] = (unsigned char)(bits >> (56 - 8 * i));
        update(len, 8);
        unsigned int out[5] = {h0, h1, h2, h3, h4};
        static const char *H = "0123456789abcdef";
        std::string s;
        for (int i = 0; i < 5 && s.size() < 12; i++)
            for (int b = 3; b >= 0 && s.size() < 12; b--) {
                unsigned char x = (out[i] >> (8 * b)) & 255;
                s += H[x >> 4]; s += H[x & 15];
            }
        return s;
    }
};

static std::wstring self_path() {
    wchar_t p[MAX_PATH];
    GetModuleFileNameW(NULL, p, MAX_PATH);
    return std::wstring(p);
}
static std::wstring parent_dir(const std::wstring &path) {
    size_t cut = path.find_last_of(L"\\/");
    return cut == std::wstring::npos ? L"" : path.substr(0, cut + 1);
}
/* 与 Python 侧一致：对「项目根目录」的 UTF-8 字节取 SHA1 前 12 位 hex */
static std::wstring instance_dir() {
    std::wstring dir = parent_dir(self_path());
    if (!dir.empty() && (dir.back() == L'\\' || dir.back() == L'/')) dir.pop_back();
    int n = WideCharToMultiByte(CP_UTF8, 0, dir.c_str(), (int)dir.size(), NULL, 0, NULL, NULL);
    std::string u(n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, dir.c_str(), (int)dir.size(), &u[0], n, NULL, NULL);
    SHA1 s; s.update((const unsigned char *)u.data(), (unsigned int)u.size());
    std::string h = s.hex12();
    wchar_t tmp[MAX_PATH];
    GetTempPathW(MAX_PATH, tmp);
    std::wstring t(tmp);
    if (!t.empty() && (t.back() == L'\\' || t.back() == L'/')) t.pop_back();
    return t + L"\\CppStudio_" + std::wstring(h.begin(), h.end()) + L"\\requests";
}

/* 把从 GetCommandLineW 得到的参数拆成独立 token（保留引号内空格） */
static std::vector<std::wstring> command_args() {
    int argc = 0;
    LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    std::vector<std::wstring> out;
    if (argv) {
        for (int i = 1; i < argc; i++) out.push_back(argv[i]);
        LocalFree(argv);
    }
    return out;
}
static std::wstring tail_params() {
    const wchar_t *cmd = GetCommandLineW();
    if (*cmd == L'"') {
        ++cmd;
        while (*cmd && *cmd != L'"') ++cmd;
        if (*cmd) ++cmd;
    } else {
        while (*cmd && *cmd != L' ' && *cmd != L'\t') ++cmd;
    }
    while (*cmd == L' ' || *cmd == L'\t') ++cmd;
    return std::wstring(cmd);
}

/* 检测 owner 进程是否存活：GUI 子系统直接调 Win32 API，无控制台黑框 */
static bool owner_alive(const std::wstring &owner_file, DWORD *pid_out) {
    *pid_out = 0;
    HANDLE h = CreateFileW(owner_file.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                           NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return false;
    char buf[4096];
    DWORD n = 0;
    BOOL ok = ReadFile(h, buf, sizeof(buf) - 1, &n, NULL);
    CloseHandle(h);
    if (!ok || n == 0) return false;
    buf[n] = '\0';
    const char *p = strstr(buf, "\"pid\"");
    if (!p) return false;
    p = strchr(p, ':');
    if (!p) return false;
    ++p;
    while (*p == ' ' || *p == '\t') ++p;
    DWORD pid = 0;
    while (*p >= '0' && *p <= '9') { pid = pid * 10 + (DWORD)(*p - '0'); ++p; }
    if (!pid) return false;
    *pid_out = pid;
    HANDLE proc = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!proc) return false;
    DWORD code = 0;
    BOOL got = GetExitCodeProcess(proc, &code);
    CloseHandle(proc);
    return got && code == 259;   /* STILL_ACTIVE */
}

/* 从宽字符请求路径构造请求 JSON：{"files": ["绝对路径", ...]} */
static bool post_requests(const std::wstring &req_dir, const std::vector<std::wstring> &files) {
    CreateDirectoryW(req_dir.c_str(), NULL);
    std::wstring json = L"{\"files\": [";
    for (size_t i = 0; i < files.size(); i++) {
        if (i) json += L", ";
        std::wstring full(MAX_PATH, L'\0');
        DWORD len = GetFullPathNameW(files[i].c_str(), MAX_PATH, &full[0], NULL);
        if (len > 0 && len < MAX_PATH) full.resize(len); else full = files[i];
        std::wstring esc;
        for (size_t k = 0; k < full.size(); k++) {
            wchar_t c = full[k];
            if (c == L'\\') esc += L"\\\\";
            else if (c == L'"') esc += L"\\\"";
            else esc += c;
        }
        json += L"\"" + esc + L"\"";
    }
    json += L"]}";
    int bytes = WideCharToMultiByte(CP_UTF8, 0, json.c_str(), (int)json.size(), NULL, 0, NULL, NULL);
    std::string u(bytes, '\0');
    WideCharToMultiByte(CP_UTF8, 0, json.c_str(), (int)json.size(), &u[0], bytes, NULL, NULL);

    wchar_t name[128];
    swprintf(name, 128, L"%lu_%u_%u.json", (unsigned long)GetCurrentProcessId(),
             (unsigned)time(NULL), (unsigned)(rand() & 0xFFFF));
    std::wstring req = req_dir + L"\\" + name;
    std::wstring tmpf = req + L".tmp";
    HANDLE f = CreateFileW(tmpf.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                           FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return false;
    DWORD written = 0;
    BOOL ok = WriteFile(f, u.data(), (DWORD)u.size(), &written, NULL);
    CloseHandle(f);
    if (!ok) return false;
    return MoveFileExW(tmpf.c_str(), req.c_str(), MOVEFILE_REPLACE_EXISTING) != 0;
}

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    std::wstring self = self_path();
    std::wstring dir = parent_dir(self);
    std::wstring target = dir + L"dist\\CppStudio\\CppStudio.exe";
    if (GetFileAttributesW(target.c_str()) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"未找到 dist\\CppStudio\\CppStudio.exe，请保持目录结构完整。",
                    L"CppStudio", MB_ICONERROR | MB_OK);
        return 1;
    }

    std::vector<std::wstring> args = command_args();
    std::wstring params = tail_params();

    /* 命令行控制模式（--version / --selftest-* / --associate ...）必须交给 Python 处理，
       不做单实例转发，否则取不到命令行输出。 */
    bool cli_mode = false;
    for (size_t i = 0; i < args.size(); i++)
        if (args[i].size() >= 2 && args[i][0] == L'-' && args[i][1] == L'-') { cli_mode = true; break; }

    std::wstring req_dir = instance_dir();
    std::wstring owner = req_dir.substr(0, req_dir.rfind(L'\\')) + L"\\owner.json";
    DWORD owner_pid = 0;
    if (!cli_mode && owner_alive(owner, &owner_pid)) {
        /* 已有实例：只投递文件请求，不启动 Python 进程。
           无文件参数时投递空请求（仅激活窗口），与 Python 侧 acquire_instance([]) 行为一致。 */
        std::vector<std::wstring> files;
        for (size_t i = 0; i < args.size(); i++) {
            if (args[i].size() >= 2 && args[i][0] == L'-' && args[i][1] == L'-') continue;
            if (GetFileAttributesW(args[i].c_str()) != INVALID_FILE_ATTRIBUTES)
                files.push_back(args[i]);
        }
        if (post_requests(req_dir, files)) return 0;
        /* 写请求失败则回退到原逻辑：启动 Python 主程序 */
    }

    std::wstring cmdline = L"\"" + target + L"\"" + (params.empty() ? L"" : L" " + params);
    STARTUPINFOW si;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi;
    ZeroMemory(&pi, sizeof(pi));
    if (!CreateProcessW(target.c_str(), &cmdline[0], NULL, NULL, FALSE, 0,
                        NULL, dir.empty() ? NULL : dir.c_str(), &si, &pi)) {
        MessageBoxW(NULL, L"启动 CppStudio 失败。", L"CppStudio", MB_ICONERROR | MB_OK);
        return 2;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)code;
}
