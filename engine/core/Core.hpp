// Bobbin Mill core utilities: logging, errors, bounded file IO, SHA-256, process memory.
#pragma once
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <mutex>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace bm {

using Bytes = std::vector<std::uint8_t>;
using ByteSpan = std::span<const std::uint8_t>;
namespace fs = std::filesystem;

// Validation failure of untrusted data (asset, revision, save, config). Never fatal to the process.
struct DataError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

inline void require(bool ok, const char* message) {
    if (!ok) throw DataError(message);
}
inline void require(bool ok, const std::string& message) {
    if (!ok) throw DataError(message);
}

enum class LogLevel { Debug, Info, Warn, Error };
void log_message(LogLevel level, std::string_view text);
void set_log_file(const fs::path& path);
// V1.3: on a fatal exception/signal, append a line (and a backtrace on POSIX) to the log; on Windows also write
// BobbinMill-crash-<time>.dmp into dump_dir (open it in Visual Studio with the matching BobbinMill.pdb).
void install_crash_handler(const fs::path& dump_dir);
std::string format(const char* fmt, ...)
#if defined(__GNUC__) || defined(__clang__)
    __attribute__((format(printf, 1, 2)))
#endif
    ;
#define BM_INFO(...) ::bm::log_message(::bm::LogLevel::Info, ::bm::format(__VA_ARGS__))
#define BM_WARN(...) ::bm::log_message(::bm::LogLevel::Warn, ::bm::format(__VA_ARGS__))
#define BM_ERROR(...) ::bm::log_message(::bm::LogLevel::Error, ::bm::format(__VA_ARGS__))
#define BM_DEBUG(...) ::bm::log_message(::bm::LogLevel::Debug, ::bm::format(__VA_ARGS__))

// Reads a whole file, refusing anything larger than max_bytes.
Bytes read_file(const fs::path& path, std::uint64_t max_bytes);
std::string read_text(const fs::path& path, std::uint64_t max_bytes);
// Write to a temporary sibling, flush to disk, then replace the target. Previous content survives failures.
void write_file_atomic(const fs::path& path, ByteSpan data);

// Little-endian readers that bounds-check against the span.
std::uint32_t le32(ByteSpan d, std::size_t offset);
std::uint64_t le64(ByteSpan d, std::size_t offset);
float lef32(ByteSpan d, std::size_t offset);

using Digest = std::array<std::uint8_t, 32>;
Digest sha256(ByteSpan data);
std::string to_hex(const Digest& d);
bool is_hex_digest(std::string_view s);

struct ProcessMemory {
    std::uint64_t private_bytes = 0;   // committed private memory (Windows PrivateUsage; Linux VmData+VmStk approx)
    std::uint64_t working_set = 0;     // resident set
    std::uint64_t peak_working_set = 0;
    std::uint64_t system_available = 0;
    std::uint64_t system_total = 0;
};
ProcessMemory query_process_memory();

class Stopwatch {
public:
    Stopwatch() : start_(std::chrono::steady_clock::now()) {}
    double seconds() const {
        return std::chrono::duration<double>(std::chrono::steady_clock::now() - start_).count();
    }
    double ms() const { return seconds() * 1000.0; }
    void reset() { start_ = std::chrono::steady_clock::now(); }
private:
    std::chrono::steady_clock::time_point start_;
};

}  // namespace bm
