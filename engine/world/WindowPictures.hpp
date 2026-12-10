// V1.5: which picture each window shows is chosen in the engine, per window placement and material slot. Choices and
// added pictures live beside the world (<world>/windows/) and are applied while drawing; the published revision is
// never changed.
#pragma once
#include "assets/Payloads.hpp"
#include <filesystem>
#include <map>
#include <string>
#include <vector>

namespace bm {

class WindowPictures {
public:
    // Reads <world>/windows/choices.json and the two picture folders. A world's own picture wins over a built-in one.
    void open(const std::filesystem::path& world_root, const std::filesystem::path& builtin_dir);
    void rescan();
    std::vector<std::string> names() const;
    bool has(const std::string& name) const { return files_.count(name) > 0; }
    std::string chosen(const std::string& placement, std::uint32_t slot) const;
    // "" goes back to the published picture. Saved at once.
    void choose(const std::string& placement, std::uint32_t slot, const std::string& picture);
    // Shown while running only (gameplay scripts); never saved. "" removes it again.
    bool show(const std::string& placement, std::uint32_t slot, const std::string& picture);
    // Saved choices with the running ones on top: what is drawn.
    std::map<std::string, std::map<std::uint32_t, std::string>> shown() const;
    // Copy a PNG or JPEG into <world>/windows/pictures and return its name. Throws on anything else.
    std::string add(const std::filesystem::path& file);
    DdsImage load(const std::string& name) const;  // RGBA8 sRGB with mips
    const std::map<std::string, std::map<std::uint32_t, std::string>>& choices() const { return choices_; }
    std::uint64_t version() const { return version_; }  // bumps on every change

private:
    void save() const;
    std::filesystem::path folder_, builtin_;
    std::map<std::string, std::filesystem::path> files_;
    std::map<std::string, std::map<std::uint32_t, std::string>> choices_, live_;
    std::uint64_t version_ = 1;
};

}  // namespace bm
