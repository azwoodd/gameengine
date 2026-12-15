#include "TestHarness.hpp"
#include "forge/gameplay/InlandReach.hpp"
#include <cstdio>
#include <fstream>
#include <iomanip>

namespace {
using namespace forge::water;
Reach reservoir() {
    std::vector<Cell> grid(48*32);
    for (int z=0;z<32;++z) for (int x=0;x<48;++x) {
        auto& c=grid[z*48+x];
        c.bed=3;
        if (x>=1 && x<=18 && z>=2 && z<=29) c.bed=.5;
        if (x>=2 && x<=9 && z>=3 && z<=18) c.bed=.75;
        if (x>=21 && x<=46 && ((z>=6 && z<=9) || (z>=22 && z<=25))) c.bed=0;
        if (x<=18) c.h=std::max(0.,1.5-c.bed);
    }
    return Reach(48,32,.5,std::move(grid));
}
void gate(Reach& r,int row,double height) {
    for (int x:{19,20}) for (int z=row;z<row+4;++z) r.edit(x,z,height);
}
struct Volume { double north=0,south=0,other=0,total=0; };
Volume run(Reach& r,double seconds) {
    Volume v;
    double error=0;
    while (seconds>1e-10) {
        seconds-=r.step(std::min(.04,seconds));
        v={};
        int i=0;
        for (auto& c:r.cells()) {
            int z=i/48,x=i%48;
            ++i;
            double m3=c.h*.25;
            v.total+=m3;
            if (x>=21) (z>=6 && z<=9?v.north:z>=22 && z<=25?v.south:v.other)+=m3;
        }
        error=std::max(error,std::abs(v.total-118.));
    }
    std::printf("reach t=%.2f north=%.5f south=%.5f other=%.6f max error=%.3g m3\n",r.time(),v.north,v.south,v.other,error);
    CHECK(error<1e-8);
    return v;
}
}

FT_TEST(inland_reach_stepped_lake_and_edited_diversion) {
    auto r=reservoir();
    CHECK(!r.sample(-1,2) && !r.sample(48,0));
    auto still=r.cells();
    run(r,4);
    CHECK(still==r.cells() && !r.sample(19,6)->wet);
    gate(r,6,.5);
    auto first=run(r,3);
    CHECK(first.north>1 && !first.south && !first.other);
    auto control=r;
    auto high=r;
    gate(high,6,3.);
    gate(high,22,.5);
    // Preserving the depth in a raised wet cell can overtop even the banks.
    // Capture that displaced water instead of treating it as missing mass.
    auto spill=run(high,7);
    CHECK(spill.other>0 && spill.other<1 && spill.south>5);
    auto open=run(control,7);
    const auto before=r.sample(19,6).value();
    gate(r,6,1.8);
    gate(r,22,.5);
    CHECK(r.sample(19,6)->depth==before.depth && r.sample(19,6)->revision>before.revision);
    run(r,2);
    // The test fixture has fixed dimensions. Round-trip its independent state
    // through disk without touching the field journal or any game world.
    auto path=ft::scratch_dir("reach")/"checkpoint.txt";
    {
        std::ofstream out(path);
        out<<std::setprecision(17)<<r.time()<<' '<<r.revision()<<'\n';
        for (auto c:r.cells()) out<<c.bed<<' '<<c.h<<' '<<c.mx<<' '<<c.mz<<'\n';
        out.close();
        CHECK(out.good());
    }
    std::ifstream in(path);
    double time=0;
    uint64_t revision=0;
    in>>time>>revision;
    std::vector<Cell> cells(48*32);
    for (auto& c:cells) in>>c.bed>>c.h>>c.mx>>c.mz;
    CHECK(in.good());
    Reach resumed(48,32,.5,std::move(cells),time,revision);
    auto diverted=run(r,5);
    run(resumed,5);
    CHECK(r.cells()==resumed.cells() && r.time()==resumed.time() && r.revision()==resumed.revision());
    CHECK(open.north>diverted.north+5 && !open.south && diverted.south>5 && !diverted.other);
}

FT_TEST(inland_reach_closed_ridge_10000_steps) {
    Reach r(5,1,1,{{0,1},{0,0},{2,0},{0,.25},{0,0}});
    for (int i=0;i<10000;++i) r.step(.02);
    CHECK(!r.sample(2,0)->wet);
    CHECK(std::abs(r.sample(0,0)->depth-.5)<1e-9 && std::abs(r.sample(4,0)->depth-.125)<1e-9);
}
