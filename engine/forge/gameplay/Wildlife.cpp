#include "forge/gameplay/Wildlife.hpp"

#include <algorithm>

#include "forge/geo/Hash.hpp"
#include "forge/gameplay/Field.hpp"

namespace forge::play {

namespace {
constexpr double kDt = 1 / 60.0;
double draw(const Animal& a, uint64_t n) { return hash01(hash_combine(hash_combine(a.key, a.choices), n)); }
double wrap(double a) { return std::remainder(a, 2 * kPi); }
double yaw_to(const DVec3& d) { return std::atan2(-d.x, -d.z); }
DVec3 heading(double yaw) { return {-std::sin(yaw), 0, -std::cos(yaw)}; }
bool hunter(const Species& s) { return s.nature==Nature::Hunter || s.nature==Nature::Bear; }
bool grazer(const Species& s) { return s.nature==Nature::Grazer || s.nature==Nature::Boar || s.nature==Nature::Small; }
// No two of a kind are equally bold. Its whole life it stays as it is.
double temper(const Animal& a,uint64_t which) { return hash01(mix64(a.key^which)); }
constexpr uint64_t kBold=0x424f4c44, kWary=0x57415259, kSlow=0x534c4f57, kCall=0x43414c4c;
double nerve(const Animal& a) { return species(a.kind).bold*(.6+.8*temper(a,kBold)); }
bool frightens(const Species& b,const Species& a) { return hunter(b) ? !hunter(a) : preys_on(b,a); }
// A person going faster than this is running, and is heard and feared as one. People break into a run at about
// 2 m/s; the jog is 3.1 m/s and the walk 1.4 (Character.hpp).
constexpr double kRunning=2.4;
}  // namespace

const char* mood_name(Mood m) {
    static const char* n[] = {"idle", "graze", "walk", "drink", "alert", "flee", "return", "stalk", "pursue", "feed"};
    return (size_t)m < std::size(n) ? n[(size_t)m] : "?";
}

double head_in(const FieldWorld& w, const AnimalRules& r, const DVec3& p, double yaw) {
    const DVec3 f = heading(yaw);
    DVec3 out;
    return w.push_out(p + f * (r.radius * .8) + DVec3{0, 1.3 * r.radius, 0}, p + f * (1.75 * r.radius) + DVec3{0, 1.9 * r.radius, 0},
                      .26 * r.radius, out) ? length(out) : 0;
}

bool can_stand(const FieldWorld& w, const AnimalRules& r, const DVec3& p, double boundary) {
    if (flat_length(p) > boundary || w.habitat(p.x, p.z).water >= kDryLimit) return false;
    const DVec3 n = ground_normal(w, p.x, p.z, .5);
    if (std::hypot(n.x, n.z) > r.step_up * n.y) return false;
    for (const Trunk& t : w.trunks(p.x, p.z, r.radius + 1.5))
        if (flat_length(t.foot - p) < t.radius + r.radius) return false;
    for (const Boulder& b : w.boulders(p.x, p.z, r.radius + 4))
        if (b.centre.y + b.radius > w.ground(p.x, p.z) + .25 && flat_length(b.centre - p) < b.radius + r.radius) return false;
    return true;
}

bool Wildlife::add(const FieldWorld& w, uint64_t key, AnimalKind kind, const DVec3& at) {
    remove(key);
    Animal a;
    a.key = key;
    a.kind = kind;
    a.health=species(kind).health;
    for (int i = 0; i < 40; ++i) {
        const double turn = 2 * kPi * hash01(hash_combine(key, 100 + (uint64_t)i)), out = i * .4;
        const DVec3 p = on_ground(w, at.x + out * std::cos(turn), at.z + out * std::sin(turn));
        if (!can_stand(w, animal_rules(kind), p, boundary_)) continue;
        a.previous = a.p = a.home = a.goal = p;
        a.group=key;
        a.yaw = wrap(2 * kPi * hash01(hash_combine(key, 7)));
        a.previous_yaw=a.yaw;
        a.pace=.78+.45*hash01(hash_combine(key,0x5350454544));
        all_.push_back(a);
        return true;
    }
    return false;
}

void Wildlife::remove(uint64_t key) {
    std::erase_if(all_, [&](const Animal& a) { return a.key == key; });
}

void Wildlife::decide(const FieldWorld& w, Animal& a, int64_t tick) {
    const AnimalRules& r = animal_rules(a.kind);
    ++a.choices;
    const double pick = draw(a, 0), hold = draw(a, 1);
    if (flat_length(a.home - a.p) > r.home_m * .6) {
        a.mood = Mood::Return;
        a.goal = a.home;
        a.until = tick + 60 * 60;
        return;
    }
    if (pick < .45) {
        a.mood = grazer(species(a.kind)) || a.kind == AnimalKind::Horse ? Mood::Graze : Mood::Idle;
        a.until = tick + 240 + (int64_t)(600 * hold);
    } else if (pick < .6) {
        a.mood = Mood::Idle;
        a.until = tick + 120 + (int64_t)(300 * hold);
    } else {
        a.mood = Mood::Walk;
        a.until = tick + 60 * 25;
        for (uint64_t i = 0; i < 8; ++i) {
            const double turn = 2 * kPi * draw(a, 10 + i), out = r.home_m * (.15 + .4 * draw(a, 30 + i));
            // A herd drifts with whoever leads it, close but not on top of each other.
            const auto lead = a.flank ? std::find_if(all_.begin(), all_.end(), [&](const Animal& b) {
                return b.group == a.group && !b.flank && b.health && b.key != a.key && flat_length(b.p - a.p) < r.home_m; }) : all_.end();
            const bool along = lead != all_.end() && draw(a, 50 + i) < .7;
            const DVec3 from = along ? lead->p : a.home;
            const double reach = along ? 1.6 + 5 * draw(a, 30 + i) : out;
            a.goal = on_ground(w, from.x + reach * std::cos(turn), from.z + reach * std::sin(turn));
            if (can_stand(w, r, a.goal, boundary_)) return;
        }
        a.mood = Mood::Idle;
        a.until = tick + 120;
    }
}

void Wildlife::move(const FieldWorld& w, Animal& a, int64_t, const Disturbance& d) {
    const AnimalRules& r = animal_rules(a.kind);
    const bool fleeing = a.mood == Mood::Flee, going = fleeing || a.mood == Mood::Walk || a.mood == Mood::Return;
    double want = 0, best = a.yaw;
    if (going) {
        want = fleeing ? r.run : r.walk;
        // Look along a fan of headings and take the clearest one that still goes the right way.
        const DVec3 to = fleeing ? a.p - a.threat : a.goal - a.p;
        const double ideal = length(flattened(to)) > 1e-6 ? yaw_to(to) : a.yaw;
        const double look = fleeing ? 4.0 : 1.6;
        double score = -1e9;
        for (int i = -8; i <= 8; ++i) {
            const double yaw = ideal + i * kPi / 8;
            double clear = 0;
            for (double s : {.35, .7, 1.0}) {
                const DVec3 at = on_ground(w, a.p.x + heading(yaw).x * look * s, a.p.z + heading(yaw).z * look * s);
                if (!can_stand(w, r, at, boundary_)) break;
                bool hot = false;
                for (const DVec3& f : d.fires) hot |= flat_length(f - at) < r.fire_m && flat_length(f - at) < flat_length(f - a.p);
                if (hot) break;
                clear = s;
            }
            const double value = 3 * clear - std::abs(i) * .22 - .12 * std::abs(wrap(yaw - a.yaw));
            if (clear > 0 && value > score) score = value, best = yaw;
        }
        if (score < -1e8) want = 0;
    } else if (a.mood == Mood::Alert) {
        best = yaw_to(a.threat - a.p);
    }
    const double turn = wrap(best - a.yaw);
    a.yaw = wrap(a.yaw + std::clamp(turn, -r.turn * kDt, r.turn * kDt));
    if (std::abs(turn) > .9) want *= .25;
    a.speed += std::clamp(want - a.speed, -8 * kDt, 5 * kDt);
    if (a.speed < .01) return;
    const DVec3 next = on_ground(w, a.p.x + heading(a.yaw).x * a.speed * kDt, a.p.z + heading(a.yaw).z * a.speed * kDt);
    if (can_stand(w, r, next, boundary_)) a.p = next;
    else a.speed = 0;  // keep the mood: a cornered animal stays afraid and tries another way
}

void Wildlife::step(const FieldWorld& w, int64_t tick, const Disturbance& d) {
    std::vector<size_t> scared;
    for (size_t i = 0; i < all_.size(); ++i) {
        Animal& a = all_[i];
        const AnimalRules& r = animal_rules(a.kind);
        const double away = flat_length(a.p - d.person);
        const double seen = r.sight * (d.crouched ? .35 : d.speed > .2 ? 1 : .55);
        const double heard = d.blow ? r.hearing : d.speed > kRunning ? r.hearing * .6 : 0;
        const bool hidden = w.blocked(a.p + DVec3{0, 1, 0}, d.person + DVec3{0, 1.4, 0});
        const bool noticed = away < r.near_m * .5 || away < heard || (away < seen && !hidden);
        const bool bolt = away < r.near_m * (d.crouched ? .5 : 1) || away < heard || (noticed && away < seen * .5 && d.speed > .2);
        if (bolt) {
            if (a.mood != Mood::Flee) scared.push_back(i);
            a.mood = Mood::Flee;
            a.threat = d.person;
            a.alarmed = tick;
        } else if (a.mood == Mood::Flee) {
            if (away >= r.safe_m) a.mood = Mood::Alert, a.until = tick + 180;
            else if (noticed || away < seen) a.threat = d.person;
        } else if (noticed && tick - a.alarmed > r.calm_ticks) {
            a.mood = Mood::Alert;
            a.threat = d.person;
            a.alarmed = tick;
            a.until = tick + 240;
        } else if (tick >= a.until || ((a.mood == Mood::Walk || a.mood == Mood::Return) && flat_length(a.goal - a.p) < 1)) {
            if (a.mood == Mood::Alert && tick - a.alarmed < r.calm_ticks && away < r.safe_m) a.until = tick + 120;
            else decide(w, a, tick);
        }
    }
    // One bolting deer sets off the others near it.
    for (size_t i : scared)
        for (Animal& b : all_)
            if (b.kind == all_[i].kind && b.mood != Mood::Flee && flat_length(b.p - all_[i].p) < 20)
                b.mood = Mood::Flee, b.threat = d.person, b.alarmed = tick;
    for (Animal& a : all_) move(w, a, tick, d);
}

void Wildlife::ride(DVec3 at,double yaw,double speed) {
    for (auto& a:all_) if (a.key==mounted) {
        a.previous=a.p=a.goal=a.home=at;
        a.until=0;
        a.previous_yaw=a.yaw=yaw;
        a.speed=speed;
        a.stride+=speed/60.;
        a.mood=speed>.1?Mood::Walk:Mood::Idle;
    }
}

void Wildlife::populate(const FieldWorld& w,const FieldState& saved,uint64_t seed,DVec3 player,DVec3 look,double radius) {
    radius=std::clamp(radius,48.,120.);
    std::erase_if(all_,[&](const Animal& a) {
        const bool far=flat_length(a.p-player)>radius+18 && flat_length(a.home-player)>radius+12;
        if (far && saved.horses.contains(a.key)) horse_rest_[a.key]=a.p;
        return saved.dead.contains(a.key) || far;
    });
    for (auto key:saved.companions) {
        if (std::any_of(all_.begin(),all_.end(),[&](auto& a){return a.key==key;})) continue;
        const bool horse=saved.horses.contains(key);
        const bool wait=saved.waiting.contains(key);
        const auto at=wait?metres(saved.waiting.at(key)):
            horse && horse_rest_.contains(key)?horse_rest_.at(key):player-look*4.;
        if (flat_length(at-player)>radius || !w.ready(at.x,at.z,5)) continue;
        if (all_.size()>=capacity) {
            auto it=std::find_if(all_.rbegin(),all_.rend(),[&](auto& a){return !saved.companions.contains(a.key);});
            if (it==all_.rend()) break;
            remove(it->key);
        }
        add(w,key,saved.companion(key),at);
    }
    struct Range { uint64_t key; DVec3 home; AnimalKind kind; };
    std::vector<Range> ranges;
    const int cx=int(std::floor(player.x/84)), cz=int(std::floor(player.z/84));
    for (int x=cx-2;x<=cx+2;++x) for (int z=cz-2;z<=cz+2;++z) {
        const uint64_t cell=hash_combine(seed,(uint64_t(uint32_t(x))<<32)|uint32_t(z));
        for (int i=0;i<(natives.empty()?range_pack?3:2:5);++i) {
            const auto key=hash_combine(cell,0x57494c44+i);
            // Leave gaps between territories without changing surviving animal IDs.
            if (mix64(key^0x474150ULL)%10 < (i==2?5:i>2?4:3)) continue;
            if (i==2) {
                std::optional<AnimalKind> kind=mix64(key)%3?AnimalKind::Horse:AnimalKind::Bear;
                DVec3 home{x*84.+40.,0,z*84.+66.};
                const auto d=flat_length(home-player);
                if (d>30 && d<radius-5 && (d>=96 || dot(look,home-player)<.32*d)) {
                    if (!natives.empty()) kind=resident(w,key,home,{species(*kind).nature});
                    if (kind && (*kind!=AnimalKind::Horse || range_pack)) ranges.push_back({key,home,*kind});
                }
                continue;
            }
            if (!natives.empty()) {
                DVec3 home{x*84.+(i?61.:23.)+12*(hash01(key)-.5),0,z*84.+29.+26.*hash01(mix64(key))};
                if (i>2) home={x*84.+84.*hash01(key),0,z*84.+84.*hash01(mix64(key))};
                const double d=flat_length(home-player);
                if (d>radius-5 || d<(i>2?18:24) || (d<96 && dot(look,home-player)>.32*d)) continue;
                const auto kind=i==0?resident(w,key,home,{Nature::Grazer,Nature::Boar}):i==3?resident(w,key,home,{Nature::Small}):
                    i==4?resident(w,key,home,{Nature::Small,Nature::Forager}):resident(w,key,home,{(x+z)%2==0?Nature::Hunter:Nature::Forager});
                if (kind && (!hunter(species(*kind)) || flat_length(home)>=43)) ranges.push_back({key,home,*kind});
                continue;
            }
            const auto kind=i==0?AnimalKind::Deer:(x+z)%2==0?AnimalKind::Wolf:AnimalKind::Fox;
            const DVec3 home{x*84.+(i?61.:23.)+12*(hash01(key)-.5),0,z*84.+29.+26.*hash01(mix64(key))};
            const double d=flat_length(home-player);
            if (d>radius-5 || d<24 || (kind==AnimalKind::Wolf && flat_length(home)<43)) continue;
            if (d<96 && dot(look,home-player)>.32*d) continue;
            ranges.push_back({key,home,kind});
        }
    }
    std::sort(ranges.begin(),ranges.end(),[&](const auto& a,const auto& b) {
        return flat_length(a.home-player)<flat_length(b.home-player);
    });
    for (const auto& r:ranges) {
        const auto& kin=species(r.kind);
        const int n=r.kind==AnimalKind::Deer?r.key%3==0?2:1:kin.group_low+int(mix64(r.key^0x5041434bULL)%unsigned(kin.group_high-kin.group_low+1));
        const double apart=std::clamp(kin.rules.radius/.38,.35,1.6);
        for (int j=0;j<n && all_.size()<capacity;++j) {
            const auto key=hash_combine(r.key,10+j);
            if (saved.dead.contains(key) || saved.companions.contains(key) || std::any_of(all_.begin(),all_.end(),[&](auto& a){return a.key==key;})) continue;
            const double angle=hash01(r.key)*2*kPi+j*2.4;
            const auto p=r.home+heading(angle)*(j?(2.1+2.2*hash01(key))*apart:0.);
            auto h=w.habitat(p.x,p.z);
            if (h.rock>.55 || h.beach>.5 || h.water>=kDryLimit || !w.ready(p.x,p.z,4)) continue;
            if (!add(w,key,r.kind,p)) continue;
            auto& a=all_.back();
            if (flat_length(a.p-player)<20 || flat_length(a.p-p)>5 || w.sheltered(a.p) ||
                std::any_of(saved.camps.begin(),saved.camps.end(),[&](auto& c){return in_camp(c.second.plan,a.p,.8);})) {
                all_.pop_back();
                continue;
            }
            a.group=r.key;
            a.flank=j==0?0:(j%2?1:-1);
            a.hunger=.48+.23*hash01(key);
        }
    }
}

// Which of the natives has its range at `home`: by how common each is and how the ground suits it. Same key, same answer.
std::optional<AnimalKind> Wildlife::resident(const FieldWorld& w,uint64_t key,DVec3 home,std::initializer_list<Nature> natures) const {
    if (!w.ready(home.x,home.z,4)) return {};
    const double wood=w.habitat(home.x,home.z).wood,height=w.ground(home.x,home.z);
    std::optional<bool> wet;
    std::vector<std::pair<double,AnimalKind>> fit;
    double total=0;
    for (auto k:natives) {
        const auto& s=species(k);
        if (std::find(natures.begin(),natures.end(),s.nature)==natures.end() || height<s.low_m || height>s.high_m) continue;
        if (s.by_water && !wet) {
            wet=false;
            for (int i=0;i<16;++i) {
                const auto p=home+heading(i*kPi/4)*(i<8?14.:30.);
                *wet=*wet || w.habitat(p.x,p.z).water>=kWaterEdge;
            }
        }
        if (s.by_water && !*wet) continue;
        fit.push_back({s.common*std::clamp(1+s.wood*(2.2*wood-1.1),.04,2.2),k});
        total+=fit.back().first;
    }
    double at=hash01(mix64(key^0x4b494e44ULL))*total;
    for (auto& [share,k]:fit) if ((at-=share)<=0) {
        const auto& s=species(k);
        const bool about=s.active==Active::Always || (s.active==Active::Day)==(daylight>.5);
        if (about || mix64(key^0x57414b45ULL)%7==0) return k;  // the rest are asleep out of sight
        return {};
    }
    return {};
}

bool Wildlife::feed(Field& field,uint64_t key,DVec3 from) {
    for (const auto& a:all_) if (a.key==key && tameable(species(a.kind)) && a.health &&
        length(from-a.p)<=3.) return field.befriend(key,a.p,a.kind);
    return false;
}

bool Wildlife::hit(Field& field,uint64_t key,ItemId tool,int64_t tick,std::optional<DVec3> from) {
    if (field.state().companions.contains(key)) return false;
    const bool axe=tool==item::Axe || tool==item::StoneAxe;
    if ((!axe && tool!=item::Knife && tool!=item::StoneKnife) || !count_of(field.state().pack,tool)) return false;
    return wound(field,key,axe?72:52,tick,from);
}

bool Wildlife::shot(Field& field,uint64_t key,int damage,int64_t tick,DVec3 from) {
    return damage>0 && !field.state().companions.contains(key) && wound(field,key,damage,tick,from);
}

bool Wildlife::wound(Field& field,uint64_t key,int damage,int64_t tick,std::optional<DVec3> from) {
    for (auto& a:all_) if (a.key==key && a.health>0) {
        const auto& s=species(a.kind);
        if (s.nature==Nature::Horse) return false;
        if (a.health<=damage) {
            if (!field.record_kill(key,a.kind,a.p)) return false;
            a.health=0;
            // The faint-hearted of a pack break off for a while when one goes down beside them.
            for (auto& b:all_) if (b.key!=key && b.group==a.group && hunter(s) && flat_length(b.p-a.p)<18 && nerve(b)<.82)
                b.shaken=tick+420,b.threat=a.p;
        } else {
            a.health-=damage;
            a.bite=tick+48;
            a.stagger=tick+18;
            a.speed=0;
            a.alarmed=a.startled=tick;
            const auto danger=from.value_or(a.p+heading(a.yaw));
            if (hunter(s)) {
                a.hunger=1.;
                // Badly hurt, most would rather live.
                if (a.health<.36*s.health && nerve(a)<1.25) a.shaken=tick+900,a.threat=danger;
            } else if (s.bite && nerve(a)>.12) a.angry=tick+420;
            else a.until=tick,a.threat=danger;
        }
        return true;
    }
    return false;
}

// Expedition updates decisions and movement at 10 Hz, interpolating the poses.
int Wildlife::advance(const FieldWorld& w,Field& field,int64_t tick,const Disturbance& d,bool protected_player) {
    const auto& saved=field.state();
    std::erase_if(all_,[&](auto& a){return saved.dead.contains(a.key);});
    auto safe=[&](DVec3 p) {
        if (flat_length(p)<26) return true;
        for (auto f:d.fires) if (flat_length(f-p)<7) return true;
        for (auto& [_,c]:saved.camps) if (sheltered_by(c,p)) return true;
        return false;
    };
    auto visible=[&](DVec3 a,DVec3 b){return !w.blocked(a+DVec3{0,.65,0},b+DVec3{0,.65,0});};
    struct Hunt { uint64_t prey=0; DVec3 p; double distance=26; bool player=false; };
    std::map<uint64_t,Hunt> hunts;
    auto cornered=[&](const Animal& a) { return a.mood==Mood::Flee && a.blocked>0; };
    // An animal that would sooner be left alone: most black bears, a wolf that has just been hurt.
    auto wary=[&](const Animal& a) { return hunter(species(a.kind)) && (tick<a.shaken || nerve(a)<.5); };
    for (auto& a:all_) if (const auto& kin=species(a.kind);!saved.companions.contains(a.key) && a.health && !hunter(kin)) {
        const double dist=length(a.p-d.person);
        if (kin.bite && !protected_player && !safe(d.person) && dist<kin.rules.near_m && visible(a.p,d.person)) {
            const bool close=dist<kin.rules.near_m*.62;
            if (nerve(a)>.5 && tick-a.warned>1500) a.warned=tick;
            if ((close && nerve(a)>.5 && tick-a.warned>70) || (cornered(a) && dist<2.2)) a.angry=std::max(a.angry,tick+200);
        }
        if (tick<a.angry && !protected_player && !safe(d.person) && dist<24) hunts[a.key]={0,d.person,dist,true};
        else if (kin.hunts && a.hunger>.6 && tick>=a.rest) {
            Hunt h{0,{},kin.rules.sight*.95};
            for (auto& b:all_) if (b.health && preys_on(kin,species(b.kind)))
                if (const double gap=length(a.p-b.p);gap<h.distance && !safe(b.p) && visible(a.p,b.p)) h={b.key,b.p,gap,false};
            if (h.prey) hunts[a.key]=h;
        }
    }
    for (auto& a:all_) if (const auto& kin=species(a.kind);hunter(kin) && !saved.companions.contains(a.key)) {
        // Each hunter must see its own target. Nearby pack activity raises
        // attention but does not reveal hidden targets or share a bite range.
        auto& h=hunts[a.key];
        const bool chasing=a.mood==Mood::Pursue;
        const double bold=temper(a,kBold);
        // A packmate's chase is noticed, not known at once: sooner from nearby, sooner by some than by others.
        double call=30;
        for (const auto& b:all_) if (a.group && b.key!=a.key && b.group==a.group && b.mood==Mood::Pursue && b.health)
            call=std::min(call,flat_length(b.p-a.p));
        if (call>=30) a.cue=0;
        else if (!a.cue) a.cue=tick+int64_t(call*2.4+36*temper(a,kCall));
        const bool alerted=call<30 && tick>=a.cue;
        h.distance=chasing?36.:17.+8*bold;
        const double dist=length(a.p-d.person);
        if (wary(a)) {
            if (!protected_player && !safe(d.person) && (dist<2.4 || (dist<4 && cornered(a))) && visible(a.p,d.person)) a.angry=tick+90;
            if (tick<a.angry && dist<12) h={0,d.person,dist,true};
            continue;
        }
        if (tick<a.rest && dist>5) continue;
        if (!protected_player && !safe(d.person) && (dist<4 || dist<h.distance) && (dist<5 || chasing || alerted || (a.hunger>.38 && dist<10+9*bold) || a.hunger>.76) && visible(a.p,d.person))
            h={0,d.person,dist,true};
        for (auto& b:all_) if (b.health && preys_on(kin,species(b.kind))) {
            const double range=length(a.p-b.p);
            if (a.hunger>.38 && !(h.player && h.distance<5) && range<h.distance && !safe(b.p) && visible(a.p,b.p)) h={b.key,b.p,range,false};
        }
    }
    int damage=0;
    for (auto& a:all_) {
        if (!a.health || a.key==mounted) continue;
        a.previous=a.p;
        a.previous_yaw=a.yaw;
        a.previous_stride=a.stride;
        if (tick<a.stagger) { a.speed=0; continue; }
        const bool companion=saved.companions.contains(a.key);
        const auto& kin=species(a.kind);
        const auto& r=kin.rules;
        // It does not swing its head through what stands beside it. Held there for long, it goes round the other way.
        auto turn_by=[&](double by) {
            const double now_in=head_in(w,r,a.p,a.yaw);
            for (double d:{by,by*.4,a.blocked>=3?-by:0.}) {
                const double in=head_in(w,r,a.p,a.yaw+d);
                if (in>.01 && in>=now_in && d!=0) continue;
                a.yaw=wrap(a.yaw+d);
                return;
            }
        };
        const bool bear=kin.nature==Nature::Bear, horse=kin.nature==Nature::Horse;
        const bool wolf=hunter(kin), deer=grazer(kin);
        const bool wide=kin.nature==Nature::Grazer || kin.nature==Nature::Boar;
        const double hurt=1-double(a.health)/kin.health;
        if (hurt>0 && tick%600==0) ++a.health;
        const bool chaser=wolf || hunts.contains(a.key);
        const bool shy=(!wolf || (wary(a) && !companion)) && tick>=a.angry;
        if (saved.waiting.contains(a.key)) {
            a.goal=a.p; a.speed=0;
            // A tied horse drops its head to graze between spells of standing.
            a.mood=horse && hash01(hash_combine(a.key,uint64_t(tick/720)))<.45?Mood::Graze:Mood::Idle;
            continue;
        }
        a.hunger=std::min(1.,a.hunger+.00032+.00008*a.speed);
        const auto dist=flat_length(a.p-d.person);
        a.quarry=0;
        if (shy) {
            double fear=(d.blow?18.:d.crouched?2.35:d.speed>kRunning?15.:d.speed>.35?7.:3.)*kin.shy*(wolf?1.:.85+.3*temper(a,kWary));
            if (tick<a.shaken) fear=24;
            double nearest=10.;
            if (horse) fear=!companion && d.speed>kRunning?10.:0.;
            // Something struck the ground beside it. It runs from that, not knowing where it came from.
            if (!companion) for (const auto& p:d.strikes) if (const double gap=flat_length(a.p-p);gap<7.5 && gap<nearest)
                a.threat=p,a.alarmed=a.startled=tick,nearest=gap;
            if (dist<fear) a.threat=d.person,a.alarmed=a.startled=a.put_up=tick,nearest=dist;
            double call=24;
            const Animal* caller=nullptr;
            for (const auto& b:all_) if (b.health && b.key!=a.key) {
                const auto gap=flat_length(a.p-b.p);
                // One that creeps is seen late, and later still by an animal with its head down.
                const bool creeping=b.mood!=Mood::Pursue && !saved.companions.contains(b.key);
                const double sees=creeping && !horse?(.2+.65*temper(a,kWary))*(a.mood==Mood::Graze || a.mood==Mood::Feed?.7:1.):1.;
                if (gap<nearest*sees && frightens(species(b.kind),kin) && !(wolf && companion)) a.threat=b.p,a.alarmed=a.startled=tick,nearest=gap;
                if (gap<call && b.kind==a.kind && b.mood==Mood::Flee && tick-b.startled<120) call=gap,caller=&b;
            }
            // Flight spreads through a herd as a ripple. Only an animal that saw the danger itself passes it on.
            if (!caller || horse || wolf) { if (!wolf) a.cue=0; }
            else if (!a.cue) a.cue=tick+6+int64_t(call*1.6+30*temper(a,kSlow));
            else if (tick>=a.cue && tick-a.alarmed>120) a.threat=caller->threat,a.alarmed=tick;
        }
        const Carcass* food=nullptr;
        uint64_t foodKey=0;
        if ((wolf || kin.hunts) && a.hunger>.46) {
            double best=18.;
            for (auto& [key,v]:saved.dead) {
                if (v.taken || v.kind==a.kind || field.tick()-v.tick<900) continue;
                const auto p=metres(v.at);
                const double gap=length(a.p-p);
                if (gap<best && !safe(p)) food=&v,foodKey=key,best=gap;
            }
        }
        Hunt hunt=chaser?hunts[a.key]:Hunt{};
        if (companion) hunt={};
        // Defend the handler before hunting. Keep pursuit within calling distance.
        if (wolf) for (auto& b:all_) {
            if (!b.health || b.key==a.key || species(b.kind).nature==Nature::Horse) continue;
            const bool ally=saved.companions.contains(b.key);
            const bool prey=preys_on(kin,species(b.kind)) && tick>=b.angry;
            const double gap=length(b.p-a.p);
            if (companion) {
                if (ally || dist>21 || (prey?gap>12 || hunt.player:
                    (!hunter(species(b.kind)) && tick>=b.angry) || length(b.p-d.person)>13)) continue;
                if (gap+(prey?14:0)>=hunt.distance) continue;
            } else if (!ally || gap>5 || gap>hunt.distance+1. || safe(b.p)) continue;
            if (visible(a.p,b.p)) hunt={b.key,b.p,gap+(prey?14:0),false};
        }
        // One short approach per offer. Meat is debited only by the feed transaction.
        const bool offering=kin.nature==Nature::Hunter && !companion && d.offer==a.key &&
            d.crouched && !d.blow && d.speed<.45 && !protected_player && dist<7 &&
            saved.companions.size()<2 && count_of(saved.pack,item::Meat) &&
            !safe(d.person) && visible(a.p,d.person);
        if (offering && (!a.offer_until || tick>=a.offer_until+900)) a.offer_until=tick+540;
        const bool curious=offering && tick<a.offer_until;
        // Something that will stand up for itself turns to face you first.
        if (shy && kin.bite && tick-a.warned<70 && dist<r.near_m && !cornered(a) && nerve(a)>.5) {
            a.speed=0;
            a.mood=Mood::Alert;
            a.until=tick;
            turn_by(std::clamp(wrap(yaw_to(d.person-a.p)-a.yaw),-.35,.35));
            continue;
        }
        // Too slow to run, and armoured: it stops and turns its back.
        if (shy && kin.nature==Nature::Small && !kin.hops && tick-a.alarmed<180) {
            a.speed=0;
            a.mood=Mood::Alert;
            a.until=tick+120;
            turn_by(std::clamp(wrap(yaw_to(a.p-a.threat)-a.yaw),-.18,.18));
            continue;
        }
        if (!curious && chaser && !companion && (hunt.player || hunt.prey) && hunt.distance>5 &&
            a.mood!=Mood::Pursue && a.mood!=Mood::Stalk) {
            if (a.mood!=Mood::Alert) {
                a.mood=Mood::Alert;
                a.until=tick+12+int(73*hash01(mix64(a.key)));
            }
            if (tick<a.until) {
                a.speed=0;
                turn_by(std::clamp(wrap(yaw_to(hunt.p-a.p)-a.yaw),-.35,.35));
                continue;
            }
        }
        const double depth=horse && water_depth?water_depth(a.p.x,a.p.z):0.;
        if (horse && led==a.key && dist>10) led=0;
        const bool leading=horse && companion && led==a.key;
        // It comes the way the rope draws it: round a tree the rope goes round, not through it.
        double drawn=0;
        for (size_t i=1;leading && i<d.lead.size();++i) drawn+=length(d.lead[i]-d.lead[i-1]);
        const bool round=leading && d.lead.size()>2;
        const double behind=round?std::max(dist,drawn-.6):dist;
        if (horse && depth>.04 && (!leading || (water_depth && water_depth(d.person.x,d.person.z)>.6))) {
            // Rescan at most once per second. Prefer nearby, walkable dry land.
            if (tick>=a.shore_check || flat_length(a.shore-a.p)<.5) {
                a.shore_check=tick+60;
                a.shore=a.p+heading(a.yaw)*5.;
                double best=1e6;
                for (double radius:{1.5,3.,6.,12.,24.,48.}) {
                    for (int i=0;i<16;++i) {
                        const auto dir=heading(a.yaw+i*kPi/8);
                        const auto q=a.p+dir*radius;
                        if (flat_length(q)>boundary_ || !w.ready(q.x,q.z,1)) continue;
                        const double wet=water_depth(q.x,q.z);
                        const double score=wet*80+radius-dot(dir,heading(a.yaw));
                        if (score>=best || (wet<.1 && !can_stand(w,r,q,boundary_))) continue;
                        best=score;
                        a.shore=q;
                    }
                    if (best<radius+2) break;
                }
            }
            a.goal=a.shore;
            a.home=a.goal;
            a.mood=Mood::Walk;
            a.until=tick+180;
        } else if (curious) {
            a.goal=d.person;
            a.mood=dist>2.25?Mood::Walk:Mood::Alert;
            a.until=tick;
        } else if (leading) {
            a.home=a.p;
            a.goal=d.person;
            if (round) {  // towards where the rope leaves the first thing it bears on, keeping clear of that thing
                const auto in=flattened(d.lead[1]-d.lead[0]),out=flattened(d.lead[2]-d.lead[1]);
                const double size=length(in)*length(out);
                const auto aside=size>1e-6 && in.z*out.x-in.x*out.z>0?DVec3{-in.z,0,in.x}:DVec3{in.z,0,-in.x};
                a.goal=flattened(d.lead[1])+(length(in)>1e-3?aside*(.75/length(in)):DVec3{});
                a.goal.y=a.p.y;
            }
            a.mood=behind<1.95?Mood::Idle:Mood::Walk;
            a.until=tick+30;
        } else if (companion && !horse && !hunt.prey) {
            a.home=d.person;
            a.goal=d.person;
            a.mood=dist<(horse?2.35:1.65)?Mood::Idle:dist>7?Mood::Pursue:Mood::Walk;
        } else if (const bool clear=kin.hops && tick-a.put_up<540;
                   shy && !(companion && !horse) && tick-a.alarmed<(wide?510:clear?540:270)*(1+hurt) &&
                   flat_length(a.p-a.threat)<(wide?42:clear?70:kin.hops?32:24)) {
            // A hare sits tight, then once flushed runs well clear before it stops to look back. Run only 32 m it was
            // put up again and again, "hopping around like crazy" (Aaron, 15 December; measured 8 to 9 flights in two
            // minutes ahead of a walker: field_animal_flight_and_chase_measured). From a fox it still makes the short
            // dash to cover it always did, so a fox's spring still sometimes takes one.
            // Commit to a break in the pack instead of pivoting around one moving wolf.
            if (a.mood!=Mood::Flee) a.escapeSteps=0,a.bolted=tick;
            if (!a.escapeSteps || tick>=a.until || a.blocked || flat_length(a.goal-a.p)<2) {
                double best=-1e9;
                const double away=yaw_to(a.p-a.threat);
                a.goal=a.p;
                for (int i=0;i<12;++i) {
                    const auto dir=heading(away+i*kPi/6);
                    double score=dot(dir,heading(a.yaw))*.85;
                    DVec3 end=a.p;
                    for (double range:{2.,5.,9.,16.}) {
                        if (range>9 && !clear) break;  // running from a person, a hare looks further down its line
                        const auto q=a.p+dir*range;
                        if (flat_length(q)>boundary_ || w.habitat(q.x,q.z).water>=kDryLimit) break;
                        const auto p=on_ground(w,q.x,q.z);
                        if (std::abs(p.y-end.y)>r.step_up*(range-flat_length(end-a.p)) || !visible(end,p)) break;
                        double gap=flat_length(p-a.threat);
                        for (const auto& b:all_) if (b.health && b.key!=a.key && frightens(species(b.kind),kin))
                            gap=std::min(gap,flat_length(p-b.p));
                        score+=1.+.42*gap-(gap<2.5?8.:0.)+kin.wood*(w.habitat(q.x,q.z).wood-.4);  // to cover, or away from it
                        for (unsigned j=0;j<std::min(5u,a.escapeSteps);++j)
                            score-=std::max(0.,4.-flat_length(p-a.escapeTrail[j]));
                        end=p;
                    }
                    if (end.x==a.p.x && end.z==a.p.z) continue;
                    if (score>best) best=score,a.goal=end;
                }
                if (!a.blocked || !a.escapeSteps) a.escapeTrail[a.escapeSteps++%5]=a.p;
                a.until=tick+36;
            }
            a.mood=Mood::Flee;
        } else if (a.mood==Mood::Feed && tick<a.until && !(wolf && hunt.player && dist<5)) {
            a.speed=0;
            continue;
        } else if (!companion && food && !saved.companions.contains(hunt.prey) && !(hunt.player && dist<6)) {
            a.goal=metres(food->at);
            a.mood=Mood::Walk;
            if (length(a.p-a.goal)<1.25 && visible(a.p,a.goal) && field.scavenge(foodKey,a.p)) {
                a.hunger=.05; a.mood=Mood::Feed; a.until=tick+300;
            }
        } else if (chaser && (hunt.player || hunt.prey) && (companion || dist<5 || tick<a.angry || flat_length(a.p-a.home)<(bear?65:105+45*a.pace)) && !saved.dead.contains(hunt.prey)) {
            a.quarry=hunt.prey;
            const auto to=flattened(hunt.p-a.p);
            const auto gap=length(to);
            // A pack runs its prey down. A fox or a cat creeps, then springs.
            const bool springs=!wolf && hunt.prey;
            const bool creeps=!companion && a.mood!=Mood::Pursue && hunt.distance>(springs?3.1:16.);
            if (springs && !creeps && a.mood!=Mood::Pursue) a.speed=std::max(a.speed,5.2);
            a.mood=creeps?Mood::Stalk:Mood::Pursue;
            if (!springs) a.threat=hunt.p,a.alarmed=tick;  // or a fox would take fright at its own rabbit
            a.goal=hunt.p+DVec3{-to.z,0,to.x}*(a.flank*std::clamp((gap-2)*.06,0.,.34));
            a.until=tick;
            if (gap<1.42 && std::abs(a.p.y-hunt.p.y)<1.25 && visible(a.p,hunt.p)) {
                a.goal=a.p;
                if (tick>=a.bite && hunt.player && !damage && tick>=next_bite_) {
                    damage=kin.bite;
                    a.angry=std::min(a.angry,tick+20);   // a boar or a moose strikes and goes
                    field.injure(damage);
                    next_bite_=tick+65;
                    a.bite=tick+120;
                    a.struck=tick;
                    biter=a.kind;
                    biter_at=a.p;
                } else if (!hunt.player && tick>=a.bite) {
                    for (auto& b:all_) if (b.key==hunt.prey && b.health && length(b.p-a.p)<1.55) {
                        const int harm=bear?68:companion?52:wolf?36:30;
                        if (b.health>harm) b.health-=harm;
                        else if (saved.companions.contains(b.key)?field.lose_wolf(b.key,b.p):field.record_kill(b.key,b.kind,b.p)) b.health=0;
                        a.bite=tick+75;
                        a.struck=tick;
                    }
                }
            }
        } else if (chaser && !companion && tick>=a.rest && a.mood==Mood::Pursue && tick-a.alarmed<240 &&
                   !safe(a.threat) && !protected_player && flat_length(a.p-a.threat)>1.5 &&
                   flat_length(a.p-a.home)<150) {
            a.goal=a.threat;
        } else if (deer && a.hunger>.59 && tick>=a.fed && field.graze(a.p)) {
            a.hunger=.1; a.mood=Mood::Feed; a.until=tick+240;
        } else {
            if (a.mood==Mood::Flee || a.mood==Mood::Pursue || a.mood==Mood::Stalk || a.mood==Mood::Alert) {
                a.home=a.p;
                a.mood=Mood::Idle;
                a.until=tick+60+int(draw(a,54)*90);
            }
            if (a.hunger>.59 && tick>=a.fed) a.fed=tick+120;
            if (tick>=a.until || ((a.mood==Mood::Walk || a.mood==Mood::Return) && flat_length(a.goal-a.p)<.95)) {
                // A resident reaching home needs a new decision, not a U-turn past its goal.
                decide(w,a,tick);
                if (deer && a.hunger>.59) {
                    double best=20;
                    for (auto& [_,pos]:saved.crops) if (double gap=length(metres(pos)-a.p);gap<best)
                        a.goal=metres(pos),a.mood=Mood::Walk,best=gap;
                }
            }
        }
        const auto to=flattened(a.goal-a.p);
        const bool fast=a.mood==Mood::Pursue || a.mood==Mood::Flee;
        const bool move=fast || a.mood==Mood::Walk || a.mood==Mood::Return || a.mood==Mood::Stalk;
        // A chase costs breath. Out of it, a hunter lets its quarry go and lies up before it tries again.
        const double lasts=bear?24:wolf?42:wide || horse?48:30;
        a.wind=std::clamp(a.wind+(fast && a.speed>.55*r.run?-.1/lasts:.1/45.),0.,1.);
        if (chaser && !companion && a.wind<.04 && (hunt.player || hunt.prey) && hunt.distance>6) {
            a.rest=tick+900+int(600*temper(a,kBold));
            a.hunger=std::min(a.hunger,.7);
        }
        const double able=(1-.4*hurt)*(companion || horse?1.:.72+.28*std::min(1.,a.wind*4));
        // Its gaits: a walk about its range, a trot to somewhere further off, a run in flight or chase, and a sprint
        // only for the first seconds of a bolt, or while what frightened it is close, and only with breath left and
        // no worse than grazed: a badly hurt animal has lost its burst.
        const bool travel=(a.mood==Mood::Walk || a.mood==Mood::Return) && length(to)>18 && !leading;
        const bool bolting=a.mood==Mood::Flee && a.wind>.3 && hurt<.3 && (tick-a.bolted<30 || flat_length(a.p-a.threat)<r.near_m);
        // Flight is paced to the danger (Aaron, 15 December: hares and deer ran from a walker at four times its pace the
        // whole way, measured 8.3 and 7.5 m/s). Flat out while it is close, coming fast, or a predator, or once hurt;
        // otherwise a lope that keeps the distance, between its trot and its run.
        const bool pressed=flat_length(a.p-a.threat)<2*r.near_m || d.speed>3.2 || hurt>0 || tick-a.put_up>=540;
        const double flight=a.mood==Mood::Flee && !pressed?r.trot+(r.run-r.trot)*.4:r.run;
        const double cruise=(bolting?r.sprint:fast?flight:travel?r.trot:r.walk)*a.pace*able;
        double speed=move?std::min(length(to)*3.,cruise):0.;
        if ((kin.nature==Nature::Hunter || bear) && a.mood==Mood::Pursue && length(to)>1.4) {
            // A chase is run down at a lope and closed flat out over the last metres, while the breath lasts. A
            // companion catching up lopes.
            // At a person it lopes and closes at a run: a wolf held up by a river "flew at" Aaron, measured at 11.4 m/s
            // over the last metres. Flat out is kept for prey that runs. Still faster than a sprinting person.
            const bool closing=length(to)<14 && a.wind>.3 && tick>=a.bite && (!companion || hunt.prey);
            const double lope=hunt.player?.8*r.run:r.run,burst=hunt.player?r.run:r.sprint;
            speed=std::min(length(to)*4.,(closing?burst:lope)*(.82+.18*a.pace)*able);
        }
        if (leading && depth<=.04) speed=std::min(std::max(0.,behind-1.95)*1.35,(behind>2.9?3.55:1.8)*a.pace);
        if (depth>.12) speed=std::min(speed,depth>.95?.95:1.55);
        if (!move) a.speed=0;
        if (speed>0) {
            const double turn=wrap(yaw_to(to)-a.yaw);
            // At speed a turn is as tight as its feet can hold: the faster, the wider the curve.
            const double rate=std::min(r.turn,r.grip/std::max(a.speed,1.))*.1;
            turn_by(std::clamp(turn,-rate,rate));
            if (std::abs(turn)>1.) speed*=.2;
        }
        a.speed+=std::clamp(speed-a.speed,-1.9*r.accel*.1,r.accel*.1);
        if (depth>.12) a.speed=std::min(a.speed,depth>.95?.95:1.55);
        if (a.speed<.01) continue;
        bool moved=false;
        const auto trunks=w.trunks(a.p.x,a.p.z,3.5);
        const double side=a.key%2?1.:-1.;
        for (double delta:{0.,side*.47,-side*.47,side*1.15,-side*1.15,side*2.8}) {
            if (delta*side>2 && a.blocked<3) continue;  // nowhere to go for a while: a step back
            const auto dir=heading(a.yaw+delta),q=a.p+dir*(a.speed*(delta*side>2?.05:.1));
            if (flat_length(q)>boundary_ || ((!horse || !water_depth) && w.habitat(q.x,q.z).water>=kDryLimit) ||
                (chaser && !companion && safe(q) && !safe(a.p))) continue;
            auto p=on_ground(w,q.x,q.z);
            if (horse && water_depth) p.y+=std::max(0.,water_depth(q.x,q.z)-.98);
            // The rise it takes in one step: half a metre, or as steep a grade over a longer step at speed.
            if (std::abs(p.y-a.p.y)>std::max(.5,.6*flat_length(q-a.p)) || !visible(a.p,p+dir*r.radius)) continue;
            bool occupied=false;
            const DVec3 chest{0,std::min(.58,r.radius+.2),0};
            auto blockedBy=[&](DVec3 start,DVec3 end,double radius) {
                double u,v;
                return segment_gap(a.p+chest,p+chest+dir*(r.radius*.64),start,end,u,v)<radius+r.radius;
            };
            for (const auto& t:trunks)
                if (blockedBy(t.foot,t.foot+DVec3{0,t.height,0},t.radius)) { occupied=true; break; }
            for (auto& [_,m]:saved.members)
                if (blockedBy(metres(m.a),metres(m.b),half_thickness(m.timber))) { occupied=true; break; }
            for (auto& [_,c]:saved.camps) occupied|=in_camp(c.plan,p,r.radius);
            for (auto& b:all_) if (b.key!=a.key && b.health && flat_length(p-b.p)<std::min(.77,r.radius+species(b.kind).rules.radius) &&
                flat_length(p-b.p)<flat_length(a.p-b.p)) occupied=true;
            if (occupied) continue;
            // Nose first: it may draw its head out of something, but not push it further in.
            if (const double in=head_in(w,r,p,a.yaw);in>.01 && in>head_in(w,r,a.p,a.yaw)) continue;
            a.p=p;
            // Sidestep obstacles without repeatedly snapping the rig by a quarter turn.
            a.blocked=0;
            a.stride+=a.speed*.1*steps_per_metre(kin,a.speed);
            moved=true;
            break;
        }
        if (!moved) {
            a.speed=0;
            if (++a.blocked>=4 && !fast && !companion) {
                a.mood=Mood::Idle;
                a.until=tick+90+int(draw(a,71)*180);
                a.blocked=0;
            }
        }
    }
    return damage;
}

}  // namespace forge::play
