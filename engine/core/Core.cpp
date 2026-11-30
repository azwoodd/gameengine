#include "Core.hpp"

#include <cmath>
#include <cstdarg>
#include <cstring>
#include <fstream>
#include <iostream>

#if defined(_WIN32)
#    ifndef NOMINMAX
#        define NOMINMAX
#    endif
#    include <windows.h>
#    include <psapi.h>
#    include <dbghelp.h>
#    include <cwchar>
#else
#    include <execinfo.h>
#    include <fcntl.h>
#    include <signal.h>
#    include <unistd.h>
#endif

namespace bm {

namespace {
std::mutex g_log_mutex;
std::FILE* g_log_file = nullptr;
}  // namespace

void set_log_file(const fs::path& path) {
    std::lock_guard lock(g_log_mutex);
    if (g_log_file) std::fclose(g_log_file);
#if defined(_WIN32)
    g_log_file = _wfopen(path.wstring().c_str(), L"wb");
#else
    g_log_file = std::fopen(path.string().c_str(), "wb");
#endif
}

// ---- crash handler (V1.3) ---------------------------------------------------------------------------------
// The V1.2 traffic crash left only "player entered vehicle" in the log. Now a fatal exception/signal appends a
// line to the log (and stderr) and, on Windows, writes a minidump that a debugger opens at the faulting line.
// Async-signal context: no allocation, no locks (g_log_file may be mid-write; output may interleave).
namespace {
#if defined(_WIN32)
wchar_t g_dump_dir[1024] = L"";
LONG WINAPI crash_filter(EXCEPTION_POINTERS* ep) {
    static volatile LONG entered = 0;
    if (InterlockedExchange(&entered, 1)) return EXCEPTION_CONTINUE_SEARCH;
    DWORD code = ep && ep->ExceptionRecord ? ep->ExceptionRecord->ExceptionCode : 0;
    void* addr = ep && ep->ExceptionRecord ? ep->ExceptionRecord->ExceptionAddress : nullptr;
    void* base = GetModuleHandleW(nullptr);
    SYSTEMTIME st;
    GetLocalTime(&st);
    wchar_t path[1200] = L"";
    if (g_dump_dir[0]) {
        std::swprintf(path, 1200, L"%ls\\BobbinMill-crash-%04u%02u%02u-%02u%02u%02u.dmp", g_dump_dir, st.wYear, st.wMonth, st.wDay,
                      st.wHour, st.wMinute, st.wSecond);
        HANDLE f = CreateFileW(path, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (f != INVALID_HANDLE_VALUE) {
            MINIDUMP_EXCEPTION_INFORMATION mei{GetCurrentThreadId(), ep, FALSE};
            BOOL ok = MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), f,
                                        MINIDUMP_TYPE(MiniDumpWithIndirectlyReferencedMemory | MiniDumpScanMemory), &mei,
                                        nullptr, nullptr);
            CloseHandle(f);
            if (!ok) path[0] = 0;
        } else {
            path[0] = 0;
        }
    }
    char line[1600];
    std::snprintf(line, sizeof(line), "[  fatal  ] error crash: exception 0x%08lx at %p (module base %p, offset 0x%llx)%s%ls\n",
                  (unsigned long)code, addr, base, (unsigned long long)((char*)addr - (char*)base),
                  path[0] ? "; minidump " : "; no minidump", path);
    std::fputs(line, stderr);
    std::fflush(stderr);
    if (g_log_file) {
        std::fputs(line, g_log_file);
        std::fflush(g_log_file);
    }
    return EXCEPTION_EXECUTE_HANDLER;
}
#else
void crash_signal(int sig) {
    char line[160];
    int n = std::snprintf(line, sizeof(line), "[  fatal  ] error crash: signal %d (%s); backtrace:\n", sig,
                          sig == SIGSEGV ? "segmentation fault" : sig == SIGABRT ? "abort" : sig == SIGFPE ? "arithmetic" : sig == SIGBUS ? "bus error" : "illegal instruction");
    void* frames[64];
    int count = backtrace(frames, 64);
    for (int fd : {2, g_log_file ? fileno(g_log_file) : -1}) {
        if (fd < 0) continue;
        if (n > 0) (void)!write(fd, line, size_t(n));
        backtrace_symbols_fd(frames, count, fd);
    }
    signal(sig, SIG_DFL);
    raise(sig);
}
#endif
}  // namespace

void install_crash_handler(const fs::path& dump_dir) {
#if defined(_WIN32)
    std::error_code ec;
    if (!dump_dir.empty()) fs::create_directories(dump_dir, ec);
    std::wstring w = dump_dir.wstring();
    if (!ec && w.size() < 1000) std::wcsncpy(g_dump_dir, w.c_str(), 1023);
    SetUnhandledExceptionFilter(crash_filter);
#else
    (void)dump_dir;
    for (int sig : {SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGABRT}) signal(sig, crash_signal);
#endif
}

void log_message(LogLevel level, std::string_view text) {
    static const char* names[] = {"debug", "info", "warn", "error"};
    static const auto start = std::chrono::steady_clock::now();
    double t = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    std::lock_guard lock(g_log_mutex);
    char prefix[48];
    std::snprintf(prefix, sizeof(prefix), "[%9.3f] %-5s ", t, names[int(level)]);
    std::FILE* out = level >= LogLevel::Warn ? stderr : stdout;
#if defined(NDEBUG)
    if (level != LogLevel::Debug)
#endif
    {
        std::fputs(prefix, out);
        std::fwrite(text.data(), 1, text.size(), out);
        std::fputc('\n', out);
        std::fflush(out);
    }
    if (g_log_file) {
        std::fputs(prefix, g_log_file);
        std::fwrite(text.data(), 1, text.size(), g_log_file);
        std::fputc('\n', g_log_file);
        std::fflush(g_log_file);
    }
}

std::string format(const char* fmt, ...) {
    va_list args;
    va_start(args, fmt);
    va_list copy;
    va_copy(copy, args);
    int n = std::vsnprintf(nullptr, 0, fmt, copy);
    va_end(copy);
    std::string s(n > 0 ? size_t(n) : 0, '\0');
    if (n > 0) std::vsnprintf(s.data(), s.size() + 1, fmt, args);
    va_end(args);
    return s;
}

Bytes read_file(const fs::path& path, std::uint64_t max_bytes) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file) throw DataError("cannot open " + path.string());
    auto end = file.tellg();
    require(end >= 0 && std::uint64_t(end) <= max_bytes, "file exceeds size limit: " + path.string());
    Bytes data(static_cast<size_t>(end));
    file.seekg(0);
    if (!data.empty() && !file.read(reinterpret_cast<char*>(data.data()), std::streamsize(data.size())))
        throw DataError("read error: " + path.string());
    return data;
}

std::string read_text(const fs::path& path, std::uint64_t max_bytes) {
    Bytes b = read_file(path, max_bytes);
    return std::string(b.begin(), b.end());
}

void write_file_atomic(const fs::path& path, ByteSpan data) {
    fs::path tmp = path;
    tmp += ".tmp";
#if defined(_WIN32)
    HANDLE h = CreateFileW(tmp.wstring().c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                           FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) throw std::runtime_error("cannot create " + tmp.string());
    DWORD written = 0;
    BOOL ok = data.empty() || WriteFile(h, data.data(), DWORD(data.size()), &written, nullptr);
    ok = ok && written == data.size() && FlushFileBuffers(h);
    CloseHandle(h);
    if (!ok) {
        DeleteFileW(tmp.wstring().c_str());
        throw std::runtime_error("short write: " + tmp.string());
    }
    if (!MoveFileExW(tmp.wstring().c_str(), path.wstring().c_str(),
                     MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(tmp.wstring().c_str());
        throw std::runtime_error("replace failed: " + path.string());
    }
#else
    int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) throw std::runtime_error("cannot create " + tmp.string());
    size_t done = 0;
    while (done < data.size()) {
        auto n = ::write(fd, data.data() + done, data.size() - done);
        if (n <= 0) {
            ::close(fd);
            ::unlink(tmp.c_str());
            throw std::runtime_error("short write: " + tmp.string());
        }
        done += size_t(n);
    }
    bool ok = ::fsync(fd) == 0;
    ::close(fd);
    if (!ok || std::rename(tmp.c_str(), path.c_str()) != 0) {
        ::unlink(tmp.c_str());
        throw std::runtime_error("replace failed: " + path.string());
    }
    int dir = ::open(path.parent_path().empty() ? "." : path.parent_path().c_str(), O_RDONLY);
    if (dir >= 0) {
        ::fsync(dir);
        ::close(dir);
    }
#endif
}

std::uint32_t le32(ByteSpan d, std::size_t offset) {
    require(offset <= d.size() && d.size() - offset >= 4, "read past end");
    return std::uint32_t(d[offset]) | std::uint32_t(d[offset + 1]) << 8 | std::uint32_t(d[offset + 2]) << 16 |
           std::uint32_t(d[offset + 3]) << 24;
}
std::uint64_t le64(ByteSpan d, std::size_t offset) {
    return std::uint64_t(le32(d, offset)) | std::uint64_t(le32(d, offset + 4)) << 32;
}
float lef32(ByteSpan d, std::size_t offset) {
    std::uint32_t u = le32(d, offset);
    float f;
    std::memcpy(&f, &u, 4);
    return f;
}

// ---- SHA-256 (FIPS 180-4) -------------------------------------------------------------------------
namespace {
constexpr std::uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
inline std::uint32_t rotr(std::uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }
void block(std::uint32_t h[8], const std::uint8_t* p) {
    std::uint32_t w[64];
    for (int i = 0; i < 16; ++i)
        w[i] = std::uint32_t(p[4 * i]) << 24 | std::uint32_t(p[4 * i + 1]) << 16 | std::uint32_t(p[4 * i + 2]) << 8 |
               p[4 * i + 3];
    for (int i = 16; i < 64; ++i) {
        std::uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        std::uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    std::uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; ++i) {
        std::uint32_t t1 = hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
        std::uint32_t t2 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        hh = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}
}  // namespace

Digest sha256(ByteSpan data) {
    std::uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                          0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    size_t full = data.size() / 64;
    for (size_t i = 0; i < full; ++i) block(h, data.data() + 64 * i);
    std::uint8_t tail[128] = {};
    size_t rest = data.size() - full * 64;
    if (rest) std::memcpy(tail, data.data() + full * 64, rest);
    tail[rest] = 0x80;
    size_t len = rest + 1 + 8 <= 64 ? 64 : 128;
    std::uint64_t bits = std::uint64_t(data.size()) * 8;
    for (int i = 0; i < 8; ++i) tail[len - 1 - i] = std::uint8_t(bits >> (8 * i));
    block(h, tail);
    if (len == 128) block(h, tail + 64);
    Digest out;
    for (int i = 0; i < 8; ++i)
        for (int j = 0; j < 4; ++j) out[4 * i + j] = std::uint8_t(h[i] >> (24 - 8 * j));
    return out;
}

std::string to_hex(const Digest& d) {
    static const char* hex = "0123456789abcdef";
    std::string s(64, '0');
    for (int i = 0; i < 32; ++i) {
        s[2 * i] = hex[d[i] >> 4];
        s[2 * i + 1] = hex[d[i] & 15];
    }
    return s;
}

bool is_hex_digest(std::string_view s) {
    if (s.size() != 64) return false;
    for (char c : s)
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    return true;
}

ProcessMemory query_process_memory() {
    ProcessMemory m;
#if defined(_WIN32)
    PROCESS_MEMORY_COUNTERS_EX pmc{};
    if (GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&pmc), sizeof(pmc))) {
        m.private_bytes = pmc.PrivateUsage;
        m.working_set = pmc.WorkingSetSize;
        m.peak_working_set = pmc.PeakWorkingSetSize;
    }
    MEMORYSTATUSEX ms{};
    ms.dwLength = sizeof(ms);
    if (GlobalMemoryStatusEx(&ms)) {
        m.system_available = ms.ullAvailPhys;
        m.system_total = ms.ullTotalPhys;
    }
#else
    // Line-wise parse: most lines are not numeric ("Name:\tBobbinMill"), so never stream-extract blindly.
    auto scan = [](const char* file, auto&& fn) {
        std::ifstream in(file);
        std::string line;
        while (std::getline(in, line)) {
            auto colon = line.find(':');
            if (colon == std::string::npos) continue;
            unsigned long long v = 0;
            if (std::sscanf(line.c_str() + colon + 1, "%llu", &v) == 1) fn(line.substr(0, colon), std::uint64_t(v) * 1024);
        }
    };
    std::uint64_t data = 0, stack = 0;
    scan("/proc/self/status", [&](const std::string& k, std::uint64_t v) {
        if (k == "VmRSS") m.working_set = v;
        else if (k == "VmHWM") m.peak_working_set = v;
        else if (k == "VmData") data = v;
        else if (k == "VmStk") stack = v;
    });
    m.private_bytes = data + stack;
    scan("/proc/meminfo", [&](const std::string& k, std::uint64_t v) {
        if (k == "MemTotal") m.system_total = v;
        else if (k == "MemAvailable") m.system_available = v;
    });
#endif
    return m;
}

}  // namespace bm
