#pragma once
#include <array>
#include <filesystem>
#include <map>
#include <string>
#include <vector>

namespace bm {
class FieldAudio {
    struct Voice {
        const std::vector<float>* pcm=nullptr;
        size_t at=0;
        float gain=0;
    };
    std::array<Voice,12> voices{};
    size_t next=0;
    std::map<std::string,std::vector<float>> clips;
public:
    size_t load(const std::filesystem::path& dir);
    bool play(std::string name,float gain);
    float sample();
};
}
