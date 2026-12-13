#include "app/Expedition.hpp"
#include "forge/gameplay/MapView.hpp"
#include "gameplay/Game.hpp"
#include <SDL3/SDL.h>
#include <algorithm>

namespace bm {
namespace play=forge::play;
namespace item=play::item;
using play::Do;
using play::Order;
using play::TargetKind;

int Expedition::artFor(play::ItemId id) const {
    if (id>=Axe && id<=Chisel) return int(id-Axe)+16;
    switch (id) {
    case item::StoneAxe: return 16;
    case item::StoneKnife: case item::Flake: return 20;
    case item::Berries: case item::Root: case item::RoastRoot: return 3;
    case item::RawWater: case item::CleanWater: case item::Vessel: return 6;
    case item::Bandage: return 4;
    case item::Stick: case item::Bark: case item::Firewood: return 2;
    case item::Fibre: case item::Cord: case item::Rope: return 7;
    default: return 0;
    }
}

void Expedition::refreshPack() {
    const auto& state=session->state();
    inventory.refresh(state.pack);
    hasGear=state.issued.size()==8;
    for (int i=0;i<8;++i) if (count(Axe+i)) inventory.put(i,Axe+i);
    for (int i=0;i<10;++i) {
        const auto id=inventory.at(i);
        const auto* def=play::find_item(id);
        belt[i]=!def?tools[9]:id>=Axe && id<=Chisel?tools[id-Axe]:Slot{id,artFor(id),def->name,"Use"};
    }
}

std::vector<play::RecipeView> Expedition::recipeList() const {
    auto list=session->crafting();
    std::stable_sort(list.begin(),list.end(),[](const auto& a,const auto& b){return a.recipe->group<b.recipe->group;});
    return list;
}

Order Expedition::cookOrder(const play::Recipe& recipe) const {
    Order o{recipe.station==play::Station::Hands?Do::Craft:Do::Cook};
    o.recipe=recipe.id;
    if (o.what==Do::Cook) {
        double best=1e9;
        for (auto& [id,f]:session->state().fires) {
            const double d=forge::length(metres(f.at)-forge::DVec3{feet.x,feet.y,feet.z});
            if (d<best) best=d,o.target=id;
        }
    }
    return o;
}

void Expedition::menuKey(int key) {
    const auto& pack=session->state().pack;
    int size=cookbook?int(play::recipes().size()):int(pack.size());
    if (key==SDL_SCANCODE_ESCAPE || (key==SDL_SCANCODE_Q && cookbook) || (key==SDL_SCANCODE_I && !cookbook)) {
        book=false;
        return;
    }
    if (key==SDL_SCANCODE_I || key==SDL_SCANCODE_Q) {
        cookbook=key==SDL_SCANCODE_Q;
        row=0;
        return;
    }
    if (!size) return;
    row=std::clamp(row,0,size-1);
    if (key==SDL_SCANCODE_UP || key==SDL_SCANCODE_W) row=(row+size-1)%size;
    if (key==SDL_SCANCODE_DOWN || key==SDL_SCANCODE_S) row=(row+1)%size;
    if (key==SDL_SCANCODE_HOME) row=0;
    if (cookbook && (key==SDL_SCANCODE_RIGHT || key==SDL_SCANCODE_LEFT)) {
        auto list=recipeList();
        const auto group=list[row].recipe->group;
        do row=(row+size+(key==SDL_SCANCODE_RIGHT?1:-1))%size;
        while (list[row].recipe->group==group);
    }
    if (key==SDL_SCANCODE_E || key==SDL_SCANCODE_RETURN || (!cookbook && key==SDL_SCANCODE_R)) {
        Order o;
        if (cookbook) o=cookOrder(*recipeList()[row].recipe);
        else {
            o.what=key==SDL_SCANCODE_R?Do::Drop:Do::Use;
            o.item=std::next(pack.begin(),row)->first;
        }
        orders.push_back(o);
        book=false;
    }
}

void Expedition::markGoals(Do what,const std::vector<play::Stack>& delta,int64_t day) {
    for (const auto& s:delta) if (s.count>0) {
        if (what==Do::Craft && s.item==item::Flake) goals|=1;
        if (what==Do::Craft && s.item==item::Cord) goals|=2;
        if (what==Do::TakeFood && s.item==item::CleanWater) goals|=8;
        if (what==Do::TakeFood && s.item==item::RoastRoot) goals|=16;
    }
    if (what==Do::Light) goals|=4;
    if (what==Do::Rest && day>=2) goals|=32;
}

int Expedition::sleepHours() const {
    return std::min(session->rules().rest_hours_max,24-(status.clock.hour+17)%24);
}

forge::DVec3 Expedition::fireSite() const {
    auto forward=Quat::yaw(float(-bearing*forge::kPi/180)).rotate({0,0,-1.48f});
    return play::on_ground(terrain,feet.x+forward.x,feet.z+forward.z);
}

void Expedition::scan(bool cycle) {
    using K=TargetKind;
    places=session->nearby(30,256);
    auto near=session->nearby(session->rules().reach_m);
    auto best=near.end();
    double score=1e9;
    for (auto it=near.begin();it!=near.end();++it) {
        const double d=it->distance-(it->kind==K::Fire?.55:0)+(it->preview.deny==play::Deny::Blocked || it->preview.deny==play::Deny::TooFar?5:0);
        if (d<score) best=it,score=d;
        if (targetId && it->id==targetId) {best=it; break;}
    }
    if (cycle && best!=near.end()) {
        if (++best==near.end()) best=near.begin();
        targetId=best->id;
    }
    focus.reset();
    hint.clear();
    if (best==near.end()) {targetId=0;return;}
    auto& t=*best;
    if (t.kind==K::Place) {
        t.order.count=t.count;
        if (session->preview(t.order).deny==play::Deny::PackFull) t.order.count=1;
        hint=format("E   Gather %s   x%d",t.name.c_str(),t.order.count);
    } else if (t.kind==K::Water) {
        t.order.what=Do::Fill;
        t.order.count=session->rules().pack.vessel_units;
        hint="E   Fill vessel     J   Drink untreated  (-1.5 health)";
    } else if (t.kind==K::Fire) {
        const auto& f=session->state().fires.at(uint32_t(t.id));
        hint="E   "+std::string(play::do_name(t.order.what));
        if (t.order.what==Do::FeedFire) hint+="  /  "+std::string(play::find_item(t.order.item)->name);
        if (f.lit) hint+=format("    %.1f h fuel",play::hours_left(f,session->rules().fire));
        for (auto& food:f.cooking) if (food.recipe && !cooked(food)) {
            auto* r=play::find_recipe(food.recipe);
            hint+=format("    %s %d%%",r->name,100*food.done/r->ticks);
            break;
        }
    } else hint=std::string("E   ")+play::do_name(t.order.what);
    if (near.size()>1) hint+="    X   Next";
    focus=t;
}

void Expedition::survivalKeys(unsigned press,bool use,Game& game) {
    if (press&Track) track=(track+1)%int(std::size(trails)),guide();
    if (press&(Cycle|Drink|Fuel|play::kInteract)) scan(bool(press&Cycle));
    if (press&Cancel) orders.push_back({Do::Cancel});
    else if (press&Rest) {
        Order o{Do::Rest};
        o.count=sleepHours();
        orders.push_back(o);
    } else if (press&Ring) {
        Order o{Do::BuildFire};
        o.at=fireSite();
        orders.push_back(o);
    } else if (press&(Eat|Quench) || (use && selection.held>=100 && selection.held<Axe)) {
        Order o{Do::Use};
        o.item=press&Eat?(count(item::RoastRoot)?item::RoastRoot:item::Berries):
               press&Quench?play::ItemId(item::CleanWater):selection.held;
        if (o.item==item::RawWater) notify("I   Use untreated water in pack  /  Costs 1.5 health");
        else orders.push_back(o);
    } else if ((press&play::kInteract) && focus && !build) {
        collect=false;
        orders.push_back(focus->order);
    } else if (press&Drink) {
        if (focus && focus->kind==TargetKind::Water) {
            auto o=focus->order;
            o.what=Do::Drink;
            orders.push_back(o);
        } else notify("Stand at the water's edge   /   N   Track water");
    } else if (press&Fuel) {
        if (focus && focus->kind==TargetKind::Fire) {
            Order o{Do::FeedFire};
            o.target=focus->id;
            o.item=count(item::Firewood)?item::Firewood:count(item::Stick)?item::Stick:item::Bark;
            o.count=8;
            orders.push_back(o);
        } else notify("Move closer to the fire");
    }
}

std::optional<forge::DVec3> Expedition::findSource(play::ItemId want,forge::DVec3 from) const {
    std::optional<forge::DVec3> found;
    double best=1e9;
    auto offer=[&](forge::DVec3 p) {
        double d=play::flat_length(p-from);
        if (d<best && play::flat_length(p)<boundary-1) best=d,found=p;
    };
    if (want==item::RawWater) {
        for (auto p:waterSources) offer(p);
    } else if (want==1) {
        for (const auto& [_,fire]:session->state().fires) offer(metres(fire.at));
    } else for (const auto& [_,nodes]:forage) for (const auto& n:nodes) {
        const auto& rule=session->rules().forage.of(n.kind);
        if (want!=rule.item) continue;
        auto& picked=session->state().picked;
        auto it=picked.find(n.key);
        if (play::available(n,rule,it==picked.end()?nullptr:&it->second,session->tick())) offer(frame.to_local(n.root));
    }
    return found;
}

void Expedition::guide() {
    const auto here=forge::DVec3{feet.x,feet.y,feet.z};
    play::ForageConfig config{cfg.world_seed,1,[&](auto p){
        auto a=local(p);
        return terrain.habitat(a.x,a.z);
    },session->rules().forage};
    for (const auto& [key,c]:clusters) if (!forage.contains(key) && std::hypot(c.center.x-feet.x,c.center.z-feet.z)<260) {
        forge::Tile t;
        if (forge::tile_from_key(key,t)) forage.emplace(key,play::tile_nodes(t,config,ground));
    }

    const auto& fires=session->state().fires;
    play::ItemId want=0;
    auto need=[&](play::ItemId i,int n) {
        want=i;
        return format("E   Gather %s   %d / %d",play::find_item(i)->name,int(count(i)),n);
    };
    bool boiling=false,roasting=false,lit=false;
    for (const auto& [_,f]:fires) {
        lit|=f.lit;
        for (const auto& meal:f.cooking) {
            boiling|=meal.recipe==20;
            roasting|=meal.recipe==21;
        }
    }
    if (!(goals&1)) objective=count(item::Stone)?"Q   Materials   /   Knock off flakes":need(item::Stone,1);
    else if (!(goals&2)) objective=count(item::Fibre)>=2?"Q   Materials   /   Twist cord":need(item::Fibre,2);
    else if (!count(item::FireDrill) && !(goals&4)) objective=count(item::Stick)>=2?"Q   Fire   /   Fire drill":need(item::Stick,2);
    else if (!count(item::Vessel) && !(goals&8)) objective=count(item::Bark)>=2?"Q   Tools   /   Bark vessel":need(item::Bark,2);
    else if (!count(item::RawWater) && !(goals&8) && !boiling) want=item::RawWater,objective="E   Fill your vessel at the water";
    else if (!count(item::Root) && !(goals&16) && !roasting) objective=need(item::Root,1);
    else if (!lit && (goals&28)!=28 && !count(item::Tinder)) objective=count(item::Fibre)?"Q   Fire   /   Tease out tinder":need(item::Fibre,1);
    else if (fires.empty() && count(item::Stone)<8) objective=need(item::Stone,8);
    else if (fires.empty() && count(item::Stick)<6) objective=need(item::Stick,6);
    else if (fires.empty()) objective="H   Lay a fire ring on dry, level ground";
    else if (!lit && (goals&28)!=28) want=1,objective="E   Light fire   /   L   Add fuel";
    else if (!(goals&8)) want=1,objective=boiling?"E   Take boiled water when ready":"Q   Food   /   Boil water by the fire";
    else if (!(goals&16)) want=1,objective=roasting?"E   Take the roast when ready":"Q   Food   /   Roast root by the fire";
    else if (!(goals&32) && status.clock.day>1 && view.warmth<.3) objective=format("Woke cold   /   L   Refuel    Z   Rest %d h",sleepHours());
    else if (!(goals&32)) objective=format("U   Eat    Y   Drink    L   Fuel    Z   Rest %d h",sleepHours());
    else objective="First night complete   /   N   Track supplies";
    if (track) want=trails[track].item;
    destination=want?findSource(want,here):std::nullopt;
    task.clear();
    if (want) {
        for (auto& t:trails) if (want==t.item) task=t.name;
        if (destination) {
            auto p=*destination;
            const double aimAt=play::bearing_to(feet.x,feet.z,p.x,p.z);
            const double turnBy=play::bearing_offset(aimAt,bearing);
            task+=format("   %.0f m   /   %03d   %s",play::flat_length(p-here),int(std::round(aimAt))%360,
                         std::abs(turnBy)<9?"ahead":turnBy<0?"left":"right");
        } else task+="   /   None found nearby";
    }
}
} // namespace bm
