#include "world/WindowPictures.hpp"

#include <algorithm>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <nlohmann/json.hpp>

#define STB_IMAGE_STATIC
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#include "stb_image.h"

namespace bm {
namespace fs = std::filesystem;
namespace {

constexpr std::uintmax_t kMaxFile = 24u << 20;
constexpr int kMaxSide = 4096;
constexpr std::size_t kMaxPictures = 128;

std::vector<unsigned char> read_file(const fs::path& file) {
    const auto size = fs::file_size(file);
    if (size == 0 || size > kMaxFile) throw std::runtime_error("picture must be under 24 MB");
    std::vector<unsigned char> bytes(static_cast<std::size_t>(size));
    std::ifstream in(file, std::ios::binary);
    if (!in.read(reinterpret_cast<char*>(bytes.data()), std::streamsize(bytes.size())))
        throw std::runtime_error("cannot read the picture");
    return bytes;
}

std::string utf8(const fs::path& p) {
    const auto u = p.u8string();
    return {reinterpret_cast<const char*>(u.data()), u.size()};
}

bool image_file(const fs::path& p) {
    auto e = utf8(p.extension());
    std::transform(e.begin(), e.end(), e.begin(), [](char c) { return char(std::tolower(static_cast<unsigned char>(c))); });
    return e == ".png" || e == ".jpg" || e == ".jpeg";
}

}  // namespace

void WindowPictures::open(const fs::path& world_root, const fs::path& builtin_dir) {
    folder_ = world_root / "windows";
    builtin_ = builtin_dir;
    choices_.clear();
    std::error_code ec;
    if (fs::is_regular_file(folder_ / "choices.json", ec) && fs::file_size(folder_ / "choices.json", ec) < (4u << 20)) {
        try {
            std::ifstream in(folder_ / "choices.json", std::ios::binary);
            const auto doc = nlohmann::json::parse(in);
            if (doc.at("version") == 1)
                for (const auto& [placement, slots] : doc.at("windows").items())
                    for (const auto& [slot, picture] : slots.items())
                        choices_[placement][std::uint32_t(std::stoul(slot))] = picture.get<std::string>();
        } catch (const std::exception&) {
            choices_.clear();  // a damaged file shows the published pictures; the next choice rewrites it
        }
    }
    rescan();
}

void WindowPictures::rescan() {
    files_.clear();
    std::error_code ec;
    for (const auto& dir : {builtin_, folder_ / "pictures"}) {
        if (!fs::is_directory(dir, ec)) continue;
        for (const auto& entry : fs::directory_iterator(dir, ec))
            if (entry.is_regular_file(ec) && image_file(entry.path()) &&
                (files_.size() < kMaxPictures || files_.count(utf8(entry.path().stem()))))
                files_[utf8(entry.path().stem())] = entry.path();
    }
    ++version_;
}

std::vector<std::string> WindowPictures::names() const {
    std::vector<std::string> out;
    for (const auto& [name, path] : files_) out.push_back(name);
    return out;
}

std::string WindowPictures::chosen(const std::string& placement, std::uint32_t slot) const {
    const auto p = choices_.find(placement);
    if (p == choices_.end()) return {};
    const auto s = p->second.find(slot);
    return s == p->second.end() ? std::string() : s->second;
}

void WindowPictures::choose(const std::string& placement, std::uint32_t slot, const std::string& picture) {
    if (!picture.empty() && !has(picture)) throw std::runtime_error("no window picture called " + picture);
    if (chosen(placement, slot) == picture) return;
    if (picture.empty()) {
        choices_[placement].erase(slot);
        if (choices_[placement].empty()) choices_.erase(placement);
    } else {
        choices_[placement][slot] = picture;
    }
    ++version_;
    save();
}

bool WindowPictures::show(const std::string& placement, std::uint32_t slot, const std::string& picture) {
    if (!picture.empty() && !has(picture)) return false;
    if (picture.empty()) {
        if (live_.count(placement)) live_[placement].erase(slot);
    } else if (live_[placement][slot] == picture) {
        return true;
    } else {
        live_[placement][slot] = picture;
    }
    ++version_;
    return true;
}

std::map<std::string, std::map<std::uint32_t, std::string>> WindowPictures::shown() const {
    auto out = choices_;
    for (const auto& [placement, slots] : live_)
        for (const auto& [slot, picture] : slots) out[placement][slot] = picture;
    return out;
}

void WindowPictures::save() const {
    nlohmann::json windows = nlohmann::json::object();
    for (const auto& [placement, slots] : choices_)
        for (const auto& [slot, picture] : slots) windows[placement][std::to_string(slot)] = picture;
    fs::create_directories(folder_);
    const auto tmp = folder_ / "choices.json.tmp";
    {
        std::ofstream out(tmp, std::ios::binary);
        out << nlohmann::json{{"version", 1}, {"windows", windows}}.dump(1);
        if (!out) throw std::runtime_error("cannot save window choices");
    }
    fs::rename(tmp, folder_ / "choices.json");
}

std::string WindowPictures::add(const fs::path& file) {
    if (!image_file(file)) throw std::runtime_error("choose a PNG or JPEG picture");
    const auto bytes = read_file(file);
    int w = 0, h = 0, n = 0;
    if (!stbi_info_from_memory(bytes.data(), int(bytes.size()), &w, &h, &n) || w < 16 || h < 16 || w > kMaxSide ||
        h > kMaxSide)
        throw std::runtime_error("not a picture between 16 and 4096 pixels");
    std::string stem;
    for (char c : utf8(file.stem()))
        if (std::isalnum(static_cast<unsigned char>(c)) || c == ' ' || c == '_' || c == '-') stem += c;
    if (stem.size() > 48) stem.resize(48);
    if (stem.empty()) stem = "picture";
    const auto dir = folder_ / "pictures";
    fs::create_directories(dir);
    auto ext = utf8(file.extension());
    std::string name = stem;
    for (int i = 2; has(name); ++i) {
        std::error_code ec;
        if (fs::file_size(files_.at(name), ec) == bytes.size() && read_file(files_.at(name)) == bytes) return name;
        name = stem + " " + std::to_string(i);
    }
    const auto target = dir / fs::path(std::u8string(reinterpret_cast<const char8_t*>(name.data()), name.size()) +
                                       std::u8string(reinterpret_cast<const char8_t*>(ext.data()), ext.size()));
    std::ofstream out(target, std::ios::binary);
    if (!out.write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size())))
        throw std::runtime_error("cannot copy the picture into the world");
    out.close();
    rescan();
    return name;
}

DdsImage WindowPictures::load(const std::string& name) const {
    const auto it = files_.find(name);
    if (it == files_.end()) throw std::runtime_error("no window picture called " + name);
    const auto bytes = read_file(it->second);
    int w = 0, h = 0, n = 0;
    if (!stbi_info_from_memory(bytes.data(), int(bytes.size()), &w, &h, &n) || w > kMaxSide || h > kMaxSide)
        throw std::runtime_error("unreadable picture " + name);
    unsigned char* pixels = stbi_load_from_memory(bytes.data(), int(bytes.size()), &w, &h, &n, 4);
    if (!pixels) throw std::runtime_error("unreadable picture " + name);
    std::vector<unsigned char> level(pixels, pixels + std::size_t(w) * std::size_t(h) * 4);
    stbi_image_free(pixels);

    DdsImage out;
    out.format = DxgiFormat::R8G8B8A8_UNORM_SRGB;
    out.width = std::uint32_t(w);
    out.height = std::uint32_t(h);
    for (;;) {
        const std::size_t offset = out.data.size();
        out.data.resize(offset + level.size());
        std::memcpy(out.data.data() + offset, level.data(), level.size());
        out.mips.push_back({std::uint32_t(w), std::uint32_t(h), offset, level.size(), std::size_t(w) * 4});
        if (w == 1 && h == 1) break;
        const int nw = std::max(1, w / 2), nh = std::max(1, h / 2);
        std::vector<unsigned char> next(std::size_t(nw) * std::size_t(nh) * 4);
        for (int y = 0; y < nh; ++y)
            for (int x = 0; x < nw; ++x)
                for (int c = 0; c < 4; ++c) {
                    auto at = [&](int sx, int sy) {
                        return int(level[(std::size_t(std::min(sy, h - 1)) * w + std::min(sx, w - 1)) * 4 + c]);
                    };
                    next[(std::size_t(y) * nw + x) * 4 + c] = static_cast<unsigned char>(
                        (at(2 * x, 2 * y) + at(2 * x + 1, 2 * y) + at(2 * x, 2 * y + 1) + at(2 * x + 1, 2 * y + 1) + 2) / 4);
                }
        level.swap(next);
        w = nw;
        h = nh;
    }
    return out;
}

}  // namespace bm
