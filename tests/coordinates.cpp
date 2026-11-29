#include "../world/coordinates.hpp"
#include <fstream>
int main(int argc, char** argv) {
    if (argc != 2) return 1;
    std::ifstream in(argv[1]);
    bobbin::Position src{}, expected{};
    std::array<std::int32_t,2> cell{};
    unsigned rows = 0;
    while (in >> src[0] >> src[1] >> src[2] >> expected[0] >> expected[1] >> expected[2]
              >> cell[0] >> cell[1]) {
        auto p = bobbin::from_blender(src);
        if (p != expected || bobbin::to_blender(p) != src || bobbin::owner_cell(p,125) != cell)
            return 1;
        ++rows;
    }
    constexpr double v = 0.7071067811865476;
    try { bobbin::owner_cell({1e308,0,0},125); return 1; }
    catch (const std::out_of_range&) {}
    for (double x : {-125.,125.}) {
        for (double next : {std::nextafter(x,-INFINITY),x,std::nextafter(x,INFINITY)})
            if (bobbin::owner_cell({next,0,0},125)[0] != std::floor(next/125)) return 1;
    }
    if (bobbin::rotation_from_blender({0,0,v,v}) != std::array<double,4>{0,v,0,v}) return 1;
    return in.eof() && rows == 4 ? 0 : 1;
}
