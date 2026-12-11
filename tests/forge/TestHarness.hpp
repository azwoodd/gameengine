#pragma once
// Minimal test harness for forge_tests (no external test framework).
#include <cstdint>
#include <filesystem>
#include <sstream>
#include <string>
#include <vector>

namespace ft {

struct TestCase {
    const char* name;
    void (*fn)();
};
std::vector<TestCase>& registry();
struct Registrar {
    Registrar(const char* n, void (*f)()) { registry().push_back({n, f}); }
};

struct Context {
    std::filesystem::path tmp;       // scratch directory for this run
    std::filesystem::path golden;    // golden value file
    bool write_golden = false;
    std::filesystem::path exe;       // this executable (crash tests spawn it)
};
Context& ctx();

void fail(const char* file, int line, const std::string& msg);
int failures_in_current_test();
// Prints "MEASURE <name> <value> <unit>" for the evidence record.
void measure(const std::string& name, double value, const char* unit);
// Compares a named value with the golden file (or records it with --write-golden).
void golden(const std::string& name, uint64_t value);
// Fresh empty directory under ctx().tmp.
std::filesystem::path scratch_dir(const std::string& name);

}  // namespace ft

#define FT_TEST(name)                                     \
    static void name();                                   \
    static ft::Registrar name##_registrar(#name, &name);  \
    static void name()

#define CHECK(cond)                                         \
    do {                                                    \
        if (!(cond)) ft::fail(__FILE__, __LINE__, #cond);   \
    } while (0)

#define CHECK_MSG(cond, msg)                                                   \
    do {                                                                       \
        if (!(cond)) {                                                         \
            std::ostringstream ft_os_;                                         \
            ft_os_ << msg;                                                     \
            ft::fail(__FILE__, __LINE__, std::string(#cond) + " :: " + ft_os_.str()); \
        }                                                                      \
    } while (0)
