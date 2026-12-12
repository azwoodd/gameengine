#include "app/Expedition.hpp"
#include "../forge/TreeFixture.hpp"
#include <sqlite3.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <stdexcept>

using bm::CampStore;
using bm::TripJson;
using bm::require;
using namespace forge;
using namespace forge::play;
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
namespace fs = std::filesystem;
namespace {
constexpr auto kWorld = "synthetic-test-camp-v1";
std::atomic<int> mode{0};
std::atomic<bool> arrived{false};
enum Fault { Normal, BeforeCommit, BlockCommit, RefuseCommit };
using History=std::vector<TripJson>;

template<class Test> void until(Test done) {
    const auto limit=Clock::now()+8s;
    while (!done()) {
        require(Clock::now()<limit,"timeout");
        std::this_thread::sleep_for(1ms);
    }
}
double elapsed(Clock::time_point t) {
    return std::chrono::duration<double,std::milli>(Clock::now()-t).count();
}
int commit(void*) {
    int fault=mode.load();
    if (fault==BeforeCommit) std::_Exit(77);
    if (fault==BlockCommit) {
        arrived=true;
        auto until=Clock::now()+8s;
        while (mode==BlockCommit && Clock::now()<until) std::this_thread::sleep_for(1ms);
        if (mode==BlockCommit) return 1;
    }
    return fault==RefuseCommit;
}
int extension(sqlite3* db, char**, const sqlite3_api_routines*) {
    sqlite3_commit_hook(db,commit,nullptr);
    return SQLITE_OK;
}

struct Fixture {
    std::vector<eco::TreeSite> sites;
    History ops;
    Rules rules;
    Fixture() {
        rules.inventory_slots=65536;
        const auto area=treefx::pilot_area();
        const auto cfg=treefx::stand_config();
        SyntheticHeight ground(treefx::kWorldSeed);
        for (unsigned i=0;i<eco::kStrataPerTile && sites.size()<14;++i) {
            auto tree=eco::make_site(eco::make_candidate(area.corner_tile,i,cfg),ground);
            if (tree.species!=eco::Species::Oak || cut_stem(tree.dims,rules.timber).total_cm3<1000000) continue;
            bool clear=true;
            for (auto& s:sites) if (length(tree.anchor.ecef-s.anchor.ecef)<4) clear=false;
            if (clear) sites.push_back(tree);
        }
        require(sites.size()==14,"fixture stand");
        FixtureIds ids(1700000000000,60);
        TreeSim sim(rules,sites,ids);
        sim.set_commit([&](const TreeOp& op) {
            auto& c=sim.site(op.site)->cand.tuple;
            ops.push_back({{"tree",TripJson::binary(encode_op(op))},{"tile",c.tile_key},{"index",c.site_index}});
            return true;
        });
        int64_t t=0, spent=0;
        uint64_t ref=0;
        for (const auto& tree:sites) {
            auto axis=tree.anchor.orient.col(0);
            auto pose=[&](uint32_t,int64_t) {return Pose{tree.anchor.ecef-axis*.75,axis};};
            auto step=[&](std::vector<Command> commands) {
                std::vector<Event> events;
                sim.step(t,commands,pose,{},events);
            };
            for (int i=0;i<8;++i) {
                t+=30;
                step({{CmdKind::Swing,t,1,++ref}});
                t+=9;
                step({});
            }
            require(sim.state_of(tree.key())==TreeState::Falling,"fixture fall");
            t+=92;
            auto pos=sim.record(tree.key())->fall.pivot;
            step({{CmdKind::Settle,t,0,0,tree.key(),{t,pos,axis}}});
            ++t;
            step({{CmdKind::Gather,t,1,++ref,tree.key()}});
            require(sim.state_of(tree.key())==TreeState::Cleared,"fixture gather");
            int64_t total=0;
            for (auto& item:sim.actor(1).items) total+=item.piece.volume_cm3;
            int64_t volume=(total-spent)/50000*50000;
            require(volume>=800000,"fixture bill");
            spent+=volume;
            ops.push_back({{"mill",volume}});
            ops.push_back({{"shelter",{pos.x,pos.y,pos.z}},{"turn",2}});
        }
        require(ops.size()==168,"fixture length");
    }

    // Independent accounting on all recovered ops. Complete the uncommitted
    // suffix once and prove the same gather cannot pay a second time.
    void verify(const History& offered, const History& rows) {
        require(rows.size()<=offered.size(),"long prefix");
        FixtureIds ids(1700000000000,60);
        TreeSim sim(rules,sites,ids);
        int64_t processed=0;
        int shelters=0;
        for (size_t i=0;i<offered.size();++i) {
            const auto& op=i<rows.size()?rows[i]:offered[i];
            require(TripJson::to_cbor(op)==TripJson::to_cbor(offered[i]),"prefix bytes");
            if (op.contains("tree")) {
                auto& data=op.at("tree").get_binary();
                TreeOp tree;
                std::string error;
                require(decode_op(data.data(),data.size(),tree) && sim.apply(tree,error),"invalid tree sequence");
                if (tree.kind==OpKind::Gather) {
                    auto hash=sim.state_hash();
                    require(!sim.apply(tree,error) && hash==sim.state_hash(),"duplicate gather accepted");
                }
            } else if (op.contains("mill")) {
                int64_t total=0;
                for (auto& item:sim.actor(1).items) total+=item.piece.volume_cm3;
                require(op.at("mill")==((total-processed)/50000*50000),"mill credit");
                processed+=op.at("mill").get<int64_t>();
            } else require(++shelters*800000LL<=processed,"hut credit");
        }
    }
};

void drain(CampStore& db) {
    until([&]{return db.failed || !db.pending();});
    require(!db.failed,"writer failed");
}
void send(CampStore& db,const History& ops,int start,int end) {
    for (int k=start;k<end;++k) require(db.enqueue(ops.at(k)),"enqueue refused");
}
}

int main(int argc,char** argv) {
    try {
        require(argc==5,"camp_probe DIR MODE PREFIX COUNT");
        const fs::path dir=fs::canonical(argv[1]);
        const auto file=dir/"fixture.sqlite";
        const std::string action=argv[2];
        int first=std::stoi(argv[3]), count=std::stoi(argv[4]);
        const Fixture fx;
        require(first>=0 && first<=count && count<=int(fx.ops.size()),"bad range");
        require(sqlite3_auto_extension(reinterpret_cast<void(*)()>(extension))==SQLITE_OK,"test hook");
        bool read=action=="recover" || action=="wrong" || action=="planted";
        require(fs::exists(file)==read,"fixture state");
        History rows;
        auto db=std::make_unique<CampStore>();
        db->open(file,action=="wrong"?"other-world":kWorld,[&](const auto& row){rows.push_back(row);});
        if (read) {
            require(int(rows.size())>=first && int(rows.size())<=count,"durability bound");
            if (action=="planted") rows.at(1)=rows.at(0);
            Fixture test;
            test.verify(fx.ops,rows);
            std::cout<<TripJson{{"durable",rows.size()},{"expected_min",first},{"offered",count}}.dump()<<std::endl;
            return 0;
        }
        if (action=="bench") {
            bool refused=false;
            try {
                CampStore second;
                second.open(file,kWorld,[](auto&){});
            } catch (const std::exception&) {refused=true;}
            require(refused,"second writer admitted");
            std::vector<double> samples, deltas;
            for (int k=0;k<156;k+=12) {
                auto start=Clock::now();
                for (int j=k;j<k+12;++j) {
                    auto t=Clock::now();
                    send(*db,fx.ops,j,j+1);
                    samples.push_back(elapsed(t)*1000);
                }
                drain(*db);
                deltas.push_back(elapsed(start));
            }
            send(*db,fx.ops,156,168);
            auto start=Clock::now();
            db.reset();
            double shutdown=elapsed(start);
            std::sort(samples.begin(),samples.end());
            std::sort(deltas.begin(),deltas.end());
            std::cout<<TripJson{{"exclusive",true},{"n",samples.size()},{"p50_us",samples[77]},
                {"p95_us",samples[148]},{"max_us",samples.back()},{"batch_ms_median",deltas[6]},
                {"batch_ms_max",deltas.back()},{"shutdown_ms",shutdown}}.dump()<<std::endl;
            return 0;
        }
        for (int i=0;i<first;i+=12) {
            send(*db,fx.ops,i,std::min(i+12,first));
            drain(*db);
        }
        if (action=="blocked") {
            mode=BlockCommit;
            send(*db,fx.ops,0,16);
            until([]{return arrived.load();});
            send(*db,fx.ops,16,128);
            require(!db->enqueue(fx.ops[128]),"capacity exceeded");
            mode=Normal;
            drain(*db);
            return 0;
        }
        if (action=="error") mode=RefuseCommit;
        if (action=="commit") mode=BeforeCommit;
        if (action=="queued") mode=BlockCommit;
        send(*db,fx.ops,first,count);
        if (action=="error") {
            until([&]{return db->failed.load();});
            require(db->pending() && !db->enqueue(fx.ops[0]),"failed writer acknowledged");
            return 0;
        }
        if (action=="queued") {
            require(db->pending(),"no outstanding op");
            std::_Exit(77);
        }
        if (action=="durable" || action=="commit") {
            drain(*db);
            require(action=="durable","commit hook skipped");
            std::_Exit(77);
        }
        require(action=="shutdown","unknown case");
        return 0;
    } catch (const std::exception& e) {
        std::cerr<<"REFUSED "<<e.what()<<std::endl;
        return 2;
    }
}
