#include "script/ScriptHost.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>

extern "C" {
#include "lauxlib.h"
#include "lua.h"
#include "lualib.h"
}

namespace bm {
namespace fs = std::filesystem;

struct ScriptHost::Script {
    struct Interaction {
        std::string placement;
        double radius;
        int function;
    };
    lua_State* L = nullptr;
    std::string name;
    ScriptWorld* world = nullptr;
    const std::function<void(const std::string&)>* log = nullptr;
    std::vector<Interaction> interactions;
    std::size_t memory = 0;
    int budget = 0;
    bool off = false;
    ~Script() {
        if (L) lua_close(L);
    }
};

namespace {

using Script = ScriptHost::Script;
constexpr int kStep = 1000;

void* allocate(void* user, void* ptr, size_t old_size, size_t new_size) {
    auto& s = *static_cast<Script*>(user);
    const size_t before = ptr ? old_size : 0;
    if (new_size == 0) {
        s.memory -= before;
        std::free(ptr);
        return nullptr;
    }
    if (s.memory - before + new_size > ScriptHost::kMemoryPerScript) return nullptr;
    void* out = std::realloc(ptr, new_size);
    if (out) s.memory += new_size - before;
    return out;
}

Script& self(lua_State* L) { return **static_cast<Script**>(lua_getextraspace(L)); }

void over_budget(lua_State* L, lua_Debug*) {
    auto& s = self(L);
    if ((s.budget -= kStep) > 0) return;
    lua_sethook(L, over_budget, LUA_MASKCOUNT, 1);  // keeps raising, so pcall inside the script cannot swallow it
    luaL_error(L, "instruction budget exceeded");
}

int api_log(lua_State* L) {
    std::string line;
    for (int i = 1; i <= lua_gettop(L); ++i) {
        size_t n = 0;
        const char* text = luaL_tolstring(L, i, &n);
        if (i > 1) line += ' ';
        line.append(text, std::min<size_t>(n, 400));
        lua_pop(L, 1);
    }
    auto& s = self(L);
    (*s.log)("[" + s.name + "] " + line.substr(0, 1000));
    return 0;
}

int api_find(lua_State* L) {
    const auto id = self(L).world->find(luaL_checkstring(L, 1));
    if (id.empty()) lua_pushnil(L);
    else lua_pushstring(L, id.c_str());
    return 1;
}

int api_position(lua_State* L) {
    std::array<double, 3> p{};
    if (!self(L).world->position(luaL_checkstring(L, 1), p)) {
        lua_pushnil(L);
        return 1;
    }
    for (double v : p) lua_pushnumber(L, v);
    return 3;
}

int api_set_window_picture(lua_State* L) {
    const char* placement = luaL_checkstring(L, 1);
    const char* picture = luaL_optstring(L, 2, "");
    lua_pushboolean(L, self(L).world->set_window_picture(placement, picture));
    return 1;
}

int api_on_interact(lua_State* L) {
    const char* placement = luaL_checkstring(L, 1);
    const double radius = luaL_checknumber(L, 2);
    luaL_checktype(L, 3, LUA_TFUNCTION);
    auto& s = self(L);
    luaL_argcheck(L, radius > 0 && radius <= 100, 2, "radius must be 0..100 m");
    luaL_argcheck(L, s.interactions.size() < 256, 1, "too many interactions");
    lua_pushvalue(L, 3);
    s.interactions.push_back({placement, radius, luaL_ref(L, LUA_REGISTRYINDEX)});
    return 0;
}

// Runs the function on top of the stack with its arguments, under a fresh budget.
bool call(Script& s, int arguments, std::vector<std::string>& errors) {
    s.budget = ScriptHost::kInstructionsPerCall;
    lua_sethook(s.L, over_budget, LUA_MASKCOUNT, kStep);
    if (lua_pcall(s.L, arguments, 0, 0) == LUA_OK) return true;
    const char* what = lua_tostring(s.L, -1);
    const std::string message = s.name + " switched off: " + (what ? what : "error");
    lua_pop(s.L, 1);
    s.off = true;
    errors.push_back(message);
    (*s.log)(message);
    return false;
}

int open_sandbox(lua_State* L) {
    const luaL_Reg libs[] = {{LUA_GNAME, luaopen_base}, {LUA_TABLIBNAME, luaopen_table},
                             {LUA_STRLIBNAME, luaopen_string}, {LUA_MATHLIBNAME, luaopen_math}};
    for (const auto& lib : libs) {
        luaL_requiref(L, lib.name, lib.func, 1);
        lua_pop(L, 1);
    }
    for (const char* gone : {"dofile", "loadfile", "load", "collectgarbage"}) {
        lua_pushnil(L);
        lua_setglobal(L, gone);
    }
    lua_getglobal(L, "string");
    lua_pushnil(L);
    lua_setfield(L, -2, "dump");
    lua_pop(L, 1);
    lua_pushcfunction(L, api_log);
    lua_setglobal(L, "log");
    lua_pushcfunction(L, api_log);
    lua_setglobal(L, "print");
    const luaL_Reg api[] = {{"find", api_find}, {"position", api_position},
                            {"set_window_picture", api_set_window_picture}, {"on_interact", api_on_interact},
                            {nullptr, nullptr}};
    luaL_newlib(L, api);
    lua_setglobal(L, "world");
    return 0;
}

bool has_function(Script& s, const char* name) {
    if (lua_getglobal(s.L, name) == LUA_TFUNCTION) return true;
    lua_pop(s.L, 1);
    return false;
}

}  // namespace

ScriptHost::ScriptHost(ScriptWorld& world, std::function<void(const std::string&)> log)
    : world_(world), log_(std::move(log)) {}
ScriptHost::~ScriptHost() = default;

std::size_t ScriptHost::load(const fs::path& folder) {
    scripts_.clear();
    errors_.clear();
    hour_ = -1;
    std::error_code ec;
    std::vector<fs::path> files;
    if (fs::is_directory(folder, ec))
        for (const auto& e : fs::directory_iterator(folder, ec))
            if (e.is_regular_file(ec) && e.path().extension() == ".lua") files.push_back(e.path());
    std::sort(files.begin(), files.end());
    if (files.size() > 64) files.resize(64);
    for (const auto& file : files) {
        auto s = std::make_unique<Script>();
        const auto u8 = file.filename().u8string();
        s->name.assign(reinterpret_cast<const char*>(u8.data()), u8.size());
        s->world = &world_;
        s->log = &log_;
        auto fail = [&](const std::string& why) {
            errors_.push_back(s->name + " not loaded: " + why);
            log_(errors_.back());
        };
        if (fs::file_size(file, ec) > (256u << 10)) {
            fail("over 256 KB");
            continue;
        }
        std::ifstream in(file, std::ios::binary);
        std::ostringstream text;
        text << in.rdbuf();
        const std::string source = text.str();
        s->L = lua_newstate(allocate, s.get());
        if (!s->L) {
            fail("no memory");
            continue;
        }
        *static_cast<Script**>(lua_getextraspace(s->L)) = s.get();
        lua_pushcfunction(s->L, open_sandbox);
        if (lua_pcall(s->L, 0, 0, 0) != LUA_OK ||
            luaL_loadbufferx(s->L, source.data(), source.size(), ("@" + s->name).c_str(), "t") != LUA_OK) {
            const char* what = lua_tostring(s->L, -1);
            fail(what ? what : "error");
            continue;
        }
        if (call(*s, 0, errors_) && has_function(*s, "on_load")) call(*s, 0, errors_);
        scripts_.push_back(std::move(s));
    }
    return running();
}

std::size_t ScriptHost::running() const {
    return std::size_t(std::count_if(scripts_.begin(), scripts_.end(), [](const auto& s) { return !s->off; }));
}

void ScriptHost::update(double dt, double hour) {
    const int whole = int(std::floor(hour));
    const bool new_hour = whole != hour_;
    hour_ = whole;
    for (auto& s : scripts_) {
        if (!s->off && new_hour && has_function(*s, "on_hour")) {
            lua_pushinteger(s->L, whole);
            call(*s, 1, errors_);
        }
        if (!s->off && has_function(*s, "on_update")) {
            lua_pushnumber(s->L, dt);
            call(*s, 1, errors_);
        }
    }
}

void ScriptHost::interact(const std::array<double, 3>& player) {
    Script* nearest = nullptr;
    int function = 0;
    double best = 0;
    for (auto& s : scripts_) {
        if (s->off) continue;
        for (const auto& i : s->interactions) {
            std::array<double, 3> p{};
            if (!world_.position(i.placement, p)) continue;
            const double d = std::hypot(p[0] - player[0], p[1] - player[1], p[2] - player[2]);
            if (d <= i.radius && (!nearest || d < best)) {
                nearest = s.get();
                function = i.function;
                best = d;
            }
        }
    }
    if (!nearest) return;
    lua_rawgeti(nearest->L, LUA_REGISTRYINDEX, function);
    call(*nearest, 0, errors_);
}

}  // namespace bm
