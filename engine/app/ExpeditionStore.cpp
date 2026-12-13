#include "app/Expedition.hpp"
#include "forge/geo/Geodesy.hpp"
#include <sqlite3.h>
#include <algorithm>
#include <cstring>

namespace bm {
namespace {
struct LandingGrid final : forge::HeightSource {
    forge::LocalFrame frame;
    std::vector<std::int32_t> mm;
    std::int32_t height_mm(const forge::CubeInt& p) const override {
        const auto q = frame.to_local(forge::lattice_ecef(p,0));
        const double x = std::clamp(q.x/8+256,0.,512.), z = std::clamp(q.z/8+256,0.,512.);
        const int i = std::min(511,int(x)), j = std::min(511,int(z)), k = i+513*j;
        const double u = x-i, v = z-j;
        return int(std::lround((1-v)*((1-u)*mm[k]+u*mm[k+1])+v*((1-u)*mm[k+513]+u*mm[k+514])));
    }
};

void run(sqlite3* db, const char* sql) {
    if (sqlite3_exec(db,sql,nullptr,nullptr,nullptr) != SQLITE_OK) throw DataError(sqlite3_errmsg(db));
}
struct Stmt {
    sqlite3_stmt* s = nullptr;
    Stmt(sqlite3* db, const char* sql) {
        if (sqlite3_prepare_v2(db,sql,-1,&s,nullptr) != SQLITE_OK) throw DataError(sqlite3_errmsg(db));
    }
    ~Stmt() { sqlite3_finalize(s); }
    std::string text(int col) const {
        auto p = sqlite3_column_text(s,col);
        if (!p) throw DataError("Missing camp field");
        return {reinterpret_cast<const char*>(p),std::size_t(sqlite3_column_bytes(s,col))};
    }
};
std::string scalar(sqlite3* db, const char* sql) {
    Stmt st(db,sql);
    require(sqlite3_step(st.s)==SQLITE_ROW,"camp query");
    return st.text(0);
}
std::string next(const std::string& hash, const Bytes& data) {
    Bytes b(hash.begin(),hash.end());
    b.insert(b.end(),data.begin(),data.end());
    return to_hex(sha256(b));
}
} // namespace

WorldTerrain expedition_terrain(const TripJson& world, const fs::path& dir) {
    auto& spec = world.at("terrain");
    auto& pin = world.at("anchor");
    double lat = pin.at("lat_deg"), lon = pin.at("lon_deg");
    require(spec.at("major")==1 && spec.at("minor")==0 && std::abs(lat)<=90 && std::abs(lon)<=180 &&
            world.at("pin")==TripJson::array({lat,lon}),"unsupported expedition surface");
    auto p = fs::canonical(dir)/"ground.i32";
    require(fs::canonical(p)==p,"invalid expedition path");
    auto data = read_file(p,513*513*4);
    const auto hash = to_hex(sha256(data));
    require(data.size()==513*513*4 && spec.at("sha256")==hash,"expedition elevation mismatch");
    auto surface = std::make_unique<LandingGrid>();
    surface->frame = forge::LocalFrame::at_geodetic(forge::deg2rad(lat),forge::deg2rad(lon),0);
    surface->mm.resize(513*513);
    std::memcpy(surface->mm.data(),data.data(),data.size());
    for (int h : surface->mm) require(h>=-620000 && h<=9120000,"invalid expedition elevation");
    WorldTerrain out;
    out.base = std::move(surface);
    out.seed = 0x57414c4b53454544ull;
    out.template_digest = "earth-expedition:1:"+pin.dump()+":"+hash;
    out.pack_manifest_sha256 = hash;
    out.generators = {{"terrain.expedition",1,0},{"terrain.mesh",1,0}};
    out.notices = {"produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved",
        "The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30"};
    return out;
}

CampStore::~CampStore() {
    { std::lock_guard lock(mutex); stop = true; }
    cv.notify_one();
    if (thread.joinable()) thread.join();
    if (db) sqlite3_close(db);
}

void CampStore::open(const fs::path& file, const std::string& world, std::function<void(const TripJson&)> replay,
                     bool legacyRead,bool verifyOnly) {
    const bool fresh = !fs::exists(file);
    const bool readOnly=legacyRead || verifyOnly;
    require(!fresh || !readOnly,"Missing camp during verification");
    const int access=readOnly ? SQLITE_OPEN_READONLY : SQLITE_OPEN_READWRITE|SQLITE_OPEN_CREATE;
    require(sqlite3_open_v2(file.string().c_str(),&db,access|SQLITE_OPEN_NOFOLLOW,nullptr)==SQLITE_OK,
            "Cannot open camp");
    sqlite3_db_config(db,SQLITE_DBCONFIG_DEFENSIVE,1,nullptr);
    sqlite3_limit(db,SQLITE_LIMIT_LENGTH,262144);
    if (readOnly) run(db,"PRAGMA trusted_schema=OFF; PRAGMA query_only=ON; BEGIN");
    else run(db,"PRAGMA trusted_schema=OFF; PRAGMA locking_mode=EXCLUSIVE; PRAGMA synchronous=FULL; BEGIN EXCLUSIVE");
    const std::string identity=legacyRead?"camp-v1/trees-1/recipe-1/"+world:
        "camp-v2/trees-1/recipe-1/field-1/food-120-240/drain-250000-2000000/biome-1/"+world;
    chain = next(identity,{});
    if (fresh) {
        run(db,"CREATE TABLE camp(version INTEGER,identity TEXT,head INTEGER,hash TEXT);"
               "CREATE TABLE ops(seq INTEGER PRIMARY KEY,payload BLOB NOT NULL,hash TEXT NOT NULL)");
        run(db,("INSERT INTO camp VALUES(2,'"+chain+"',0,'"+chain+"')").c_str());
    }
    require(scalar(db,"PRAGMA quick_check")=="ok" &&
            scalar(db,"SELECT count(*) FROM sqlite_schema WHERE type<>'table' OR name NOT IN ('ops','camp')")=="0" &&
            scalar(db,"SELECT count(*) FROM camp")=="1" &&
            scalar(db,legacyRead?"SELECT identity FROM camp WHERE version=1":"SELECT identity FROM camp WHERE version=2")==chain,"camp version, identity or integrity mismatch");
    {
        Stmt q(db,"SELECT seq,payload,hash FROM ops ORDER BY seq");
        int rc;
        while ((rc=sqlite3_step(q.s))==SQLITE_ROW) {
            require(sqlite3_column_int64(q.s,0)==++seq && sqlite3_column_type(q.s,1)==SQLITE_BLOB,"camp sequence");
            auto ptr = static_cast<const std::uint8_t*>(sqlite3_column_blob(q.s,1));
            require(ptr && sqlite3_column_bytes(q.s,1)>0,"empty camp operation");
            Bytes op(ptr,ptr+sqlite3_column_bytes(q.s,1));
            chain = next(chain,op);
            require(chain==q.text(2),"corrupt camp operation");
            replay(TripJson::from_cbor(op));
        }
        require(rc==SQLITE_DONE && scalar(db,"SELECT head FROM camp")==std::to_string(seq) &&
                scalar(db,"SELECT hash FROM camp")==chain,"camp history truncated");
    }
    run(db,"COMMIT");
    if (!readOnly) thread = std::thread([this]{ writer(); });
}

bool CampStore::flush() {
    std::unique_lock lock(mutex);
    return cv.wait_for(lock,std::chrono::seconds(8),[&]{return failed || !pending();}) && !failed;
}

bool CampStore::enqueue(const TripJson& op) {
    std::lock_guard lock(mutex);
    if (!thread.joinable() || failed || queued>=128) return false;
    queue.push_back(TripJson::to_cbor(op));
    ++queued;
    cv.notify_one();
    return true;
}

void CampStore::writer() {
    try {
        for (;;) {
            std::deque<Bytes> batch;
            {
                std::unique_lock lock(mutex);
                cv.wait(lock,[&]{return stop || !queue.empty();});
                if (stop && queue.empty()) return;
                cv.wait_for(lock,std::chrono::milliseconds(65),[&]{return stop || queue.size()>=16;});
                batch.swap(queue);
            }
            run(db,"BEGIN IMMEDIATE");
            for (const auto& bytes : batch) {
                chain = next(chain,bytes);
                Stmt q(db,"INSERT INTO ops VALUES(?,?,?)");
                sqlite3_bind_int64(q.s,1,++seq);
                sqlite3_bind_blob(q.s,2,bytes.data(),int(bytes.size()),SQLITE_STATIC);
                sqlite3_bind_text(q.s,3,chain.c_str(),-1,SQLITE_STATIC);
                require(sqlite3_step(q.s)==SQLITE_DONE,"camp write");
            }
            run(db,("UPDATE camp SET head="+std::to_string(seq)+",hash='"+chain+"'; COMMIT").c_str());
            { std::lock_guard lock(mutex); queued -= int(batch.size()); }
            cv.notify_all();
        }
    } catch (const std::exception& e) {
        { std::lock_guard lock(mutex); failed = true; }
        cv.notify_all();
        BM_ERROR("camp writer stopped: %s",e.what());
        sqlite3_exec(db,"ROLLBACK",nullptr,nullptr,nullptr);
    }
}
} // namespace bm
