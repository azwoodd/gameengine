// forge_tests: WorldForge M1a acceptance tests.
// Usage: forge_tests [--golden <file>] [--write-golden] [--tmp <dir>] [--filter <substring>]
//        forge_tests --crash-child <args...>   (internal: used by the store crash tests)
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <set>

#include "TestHarness.hpp"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

namespace ft {

std::vector<TestCase>& registry() {
    static std::vector<TestCase> r;
    return r;
}
Context& ctx() {
    static Context c;
    return c;
}

namespace {
int g_test_failures = 0;
int g_printed = 0;
std::map<std::string, uint64_t> g_golden_file;
std::map<std::string, uint64_t> g_golden_seen;
bool g_golden_loaded = false;
}  // namespace

void fail(const char* file, int line, const std::string& msg) {
    ++g_test_failures;
    if (g_printed++ < 25) std::printf("    FAIL %s:%d: %s\n", std::filesystem::path(file).filename().string().c_str(), line, msg.c_str());
}
int failures_in_current_test() { return g_test_failures; }

void measure(const std::string& name, double value, const char* unit) {
    std::printf("    MEASURE %s %.9g %s\n", name.c_str(), value, unit);
}

void golden(const std::string& name, uint64_t value) {
    if (g_golden_seen.count(name)) {
        fail(__FILE__, __LINE__, "golden name used twice: " + name);
        return;
    }
    g_golden_seen[name] = value;
    if (ctx().write_golden) return;
    auto it = g_golden_file.find(name);
    if (!g_golden_loaded) {
        fail(__FILE__, __LINE__, "golden file not loaded (pass --golden <file>)");
    } else if (it == g_golden_file.end()) {
        fail(__FILE__, __LINE__, "golden value missing from file: " + name);
    } else if (it->second != value) {
        char buf[160];
        std::snprintf(buf, sizeof buf, "golden mismatch %s: expected 0x%016llx got 0x%016llx", name.c_str(),
                      (unsigned long long)it->second, (unsigned long long)value);
        fail(__FILE__, __LINE__, buf);
    }
}

std::filesystem::path scratch_dir(const std::string& name) {
    auto p = ctx().tmp / name;
    std::error_code ec;
    std::filesystem::remove_all(p, ec);
    std::filesystem::create_directories(p);
    return p;
}

}  // namespace ft

int forge_crash_child(int argc, char** argv);    // test_store.cpp
int forge_journal_child(int argc, char** argv);  // test_runtime.cpp
int forge_tree_child(int argc, char** argv);     // test_tree_store.cpp

static bool load_golden(const std::filesystem::path& p) {
    std::ifstream in(p);
    if (!in) return false;
    std::string name, eq, hex;
    while (in >> name >> eq >> hex) {
        if (name.empty() || name[0] == '#') {
            std::string rest;
            std::getline(in, rest);
            continue;
        }
        ft::g_golden_file[name] = std::stoull(hex, nullptr, 16);
    }
    return true;
}

static void write_golden(const std::filesystem::path& p) {
    std::ofstream out(p, std::ios::binary);
    out << "# WorldForge M1a golden values. Regenerate only deliberately: forge_tests --write-golden --golden <this file>\n";
    for (auto& [k, v] : ft::g_golden_seen) {
        char buf[32];
        std::snprintf(buf, sizeof buf, "0x%016llx", (unsigned long long)v);
        out << k << " = " << buf << "\n";
    }
}

int main(int argc, char** argv) {
    if (argc >= 2 && std::strcmp(argv[1], "--crash-child") == 0) return forge_crash_child(argc - 2, argv + 2);
    if (argc >= 2 && std::strcmp(argv[1], "--journal-child") == 0) return forge_journal_child(argc - 2, argv + 2);
    if (argc >= 2 && std::strcmp(argv[1], "--tree-child") == 0) return forge_tree_child(argc - 2, argv + 2);

    std::string filter;
    ft::ctx().tmp = std::filesystem::temp_directory_path() / "worldforge_forge_tests";
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--golden" && i + 1 < argc) ft::ctx().golden = argv[++i];
        else if (a == "--write-golden") ft::ctx().write_golden = true;
        else if (a == "--tmp" && i + 1 < argc) ft::ctx().tmp = argv[++i];
        else if (a == "--filter" && i + 1 < argc) filter = argv[++i];
        else {
            std::printf("unknown argument: %s\n", a.c_str());
            return 2;
        }
    }
#ifdef _WIN32
    wchar_t buf[MAX_PATH * 2];
    const DWORD len = GetModuleFileNameW(nullptr, buf, (DWORD)(sizeof buf / sizeof buf[0]));
    ft::ctx().exe = std::filesystem::path(std::wstring(buf, len));
#else
    ft::ctx().exe = std::filesystem::absolute(argv[0]);
#endif
    std::filesystem::create_directories(ft::ctx().tmp);
    if (!ft::ctx().golden.empty() && !ft::ctx().write_golden) ft::g_golden_loaded = load_golden(ft::ctx().golden);

    int passed = 0, failed = 0;
    std::vector<std::string> failed_names;
    for (auto& tc : ft::registry()) {
        if (!filter.empty() && std::string(tc.name).find(filter) == std::string::npos) continue;
        std::printf("[ RUN  ] %s\n", tc.name);
        std::fflush(stdout);
        ft::g_test_failures = 0;
        ft::g_printed = 0;
        auto t0 = std::chrono::steady_clock::now();
        tc.fn();
        double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
        if (ft::g_test_failures == 0) {
            ++passed;
            std::printf("[ PASS ] %s (%.1f ms)\n", tc.name, ms);
        } else {
            ++failed;
            failed_names.push_back(tc.name);
            std::printf("[ FAIL ] %s (%d checks failed, %.1f ms)\n", tc.name, ft::g_test_failures, ms);
        }
        std::fflush(stdout);
    }
    if (ft::ctx().write_golden && !ft::ctx().golden.empty() && filter.empty()) {
        write_golden(ft::ctx().golden);
        std::printf("golden values written: %zu\n", ft::g_golden_seen.size());
    }
    std::printf("forge_tests: %d passed, %d failed\n", passed, failed);
    for (auto& n : failed_names) std::printf("  failed: %s\n", n.c_str());
    return failed == 0 ? 0 : 1;
}
