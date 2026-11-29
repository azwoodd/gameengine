// Headless reader for the v1 fixture subset. No graphics device is created.
#include <windows.h>
#include <bcrypt.h>
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using Bytes = std::vector<unsigned char>;
void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}
std::uint64_t le(const Bytes& data, size_t offset, unsigned count) {
    std::uint64_t result = 0;
    for (unsigned i = 0; i < count; ++i)
        result |= std::uint64_t(data.at(offset + i)) << (8 * i);
    return result;
}
int main(int argc, char** argv) {
    try {
        check(argc == 2, "Usage: bobbin FILE.mesh");
        std::ifstream file(argv[1], std::ios::binary | std::ios::ate);
        auto length = file.tellg();
        check(length >= 76 && length <= (8 << 20) + 64, "file size");
        Bytes d(static_cast<size_t>(length));
        file.seekg(0);
        check(bool(file.read(reinterpret_cast<char*>(d.data()), d.size())), "read error");
        check(le(d,0,4) == 0x4b50574f && le(d,4,4) == 1 && le(d,8,4) == 64 &&
              le(d,12,4) == 0 && le(d,16,8) == 64 && le(d,24,8) == d.size()-64,"OWPK header");
        std::array<unsigned char,32> digest{};
        check(BCryptHash(BCRYPT_SHA256_ALG_HANDLE,nullptr,0,d.data()+64,
                         static_cast<ULONG>(d.size()-64),digest.data(),32) == 0,"SHA-256");
        check(std::equal(digest.begin(),digest.end(),d.begin()+32),"payload digest");
        auto points = le(d,68,4), indices = le(d,72,4);
        check(le(d,64,4) == 0x314f4547 && points && points <= 65536 &&
              indices && indices <= 65536 && indices % 3 == 0 &&
              76+points*12+indices*4 == d.size(),"GEO1 layout");
        for (size_t i=76; i<76+points*12; i+=4)
            check(std::isfinite(std::bit_cast<float>(static_cast<uint32_t>(le(d,i,4)))),"vertex");
        for (size_t i=76+points*12; i<d.size(); i+=4)
            check(le(d,i,4)<points,"index");
        std::cout << "{\"vertices\":" << points << ",\"indices\":" << indices << "}\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
