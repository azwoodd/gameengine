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

std::vector<play::ItemId> Expedition::ingredients() const {
    std::vector<play::ItemId> out;
    for (const auto& [id,total]:session->state().pack) {
        bool used=false;
        for (const auto& r:play::recipes()) for (auto& part:r.in) used|=part.item==id;
        if (used) out.push_back(id);
    }
    return out;
}

// Hand recipes are shapeless. Matching the whole multiset prevents extras from
// disappearing. The mat reserves nothing. Only the Field order can spend stock.
const play::Recipe* Expedition::matchPattern() const {
    play::Stock input;
    for (auto s:mat) if (s.item) input[s.item]+=s.count;
    for (const auto& recipe:play::recipes()) {
        if (input.size()!=recipe.in.size()) continue;
        if (std::all_of(recipe.in.begin(),recipe.in.end(),[&](auto s){return play::count_of(input,s.item)==s.count;}))
            return &recipe;
    }
    return nullptr;
}

std::vector<std::pair<std::string,Order>> Expedition::contextActions() const {
    if (gatherSite) return {{"Take timber",Order{}}};
    if (!focus) return {};
    auto o=focus->order;
    if (focus->kind==TargetKind::Fire) {
        Order feed{Do::FeedFire};
        feed.item=count(item::Firewood)?item::Firewood:count(item::Stick)?item::Stick:item::Bark;
        feed.count=8;
        feed.target=focus->id;
        return {{o.what==Do::TakeFood?"Take food":o.what==Do::Light?"Light":"Feed one",o},{"Fuel x8",feed}};
    }
    if (focus->kind==TargetKind::Water) return {{"Fill",o}};
    if (focus->kind==TargetKind::Place) return {{"Gather",o}};
    return {};
}

void Expedition::aimMat(float dx,float dy) {
    const int n=int(ingredients().size()+contextActions().size());
    matX+=dx;
    matY+=dy;
    float r=std::hypot(matX,matY);
    if (r>90) matX*=90/r,matY*=90/r;
    if (r>24 && n) row=(int(std::round(n*std::atan2(matX,-matY)/(2*kPi)))+n)%n;
}

void Expedition::openMat() {
    matX=matY=0;
    mat={};
    row=cell=0;
    recipeBook=false;
    craftNote.clear();
    auto list=recipeList();
    for (int i=0;i<int(list.size());++i)
        if (objective.find(list[i].recipe->name)!=std::string::npos) page=i;
}

void Expedition::menuKey(int key) {
    const auto& pack=session->state().pack;
    if (key==SDL_SCANCODE_ESCAPE || (key==SDL_SCANCODE_Q && cookbook) || (key==SDL_SCANCODE_I && !cookbook)) {
        book=false;
        return;
    }
    if (key==SDL_SCANCODE_I || key==SDL_SCANCODE_Q) {
        cookbook=key==SDL_SCANCODE_Q;
        openMat();
        return;
    }
    auto tray=ingredients();
    auto context=contextActions();
    int size=cookbook?int(tray.size()+context.size()):int(pack.size());
    const bool next=key==SDL_SCANCODE_DOWN || key==SDL_SCANCODE_S;
    const bool prev=key==SDL_SCANCODE_UP || key==SDL_SCANCODE_W;
    if (size) row=(std::clamp(row,0,size-1)+size+int(next)-int(prev))%size;
    if (!cookbook) {
        if (size && (key==SDL_SCANCODE_E || key==SDL_SCANCODE_RETURN || key==SDL_SCANCODE_R)) {
            Order o{key==SDL_SCANCODE_R?Do::Drop:Do::Use};
            o.item=std::next(pack.begin(),row)->first;
            orders.push_back(o);
            book=false;
        }
        return;
    }
    craftNote.clear();
    if (key==SDL_SCANCODE_B) recipeBook=!recipeBook;
    if (key==SDL_SCANCODE_LEFT || key==SDL_SCANCODE_RIGHT) {
        recipeBook=true;
        const int n=int(play::recipes().size());
        page=(page+n+(key==SDL_SCANCODE_RIGHT?1:-1))%n;
    }
    if (key==SDL_SCANCODE_R || key==SDL_SCANCODE_BACKSPACE) {
        for (int i=1;i<=9;++i) if (mat[(cell+9-i)%9].item) {
            cell=(cell+9-i)%9;
            mat[cell]={};
            break;
        }
    }
    if (key==SDL_SCANCODE_X) mat={},cell=0;
    if (key==SDL_SCANCODE_A) cell=(cell+8)%9;
    if (key==SDL_SCANCODE_D) cell=(cell+1)%9;
    if ((key==SDL_SCANCODE_E || key==SDL_SCANCODE_F) && size) {
        if (row>=int(tray.size())) {
            auto cmd=context[row-tray.size()].second;
            if (cmd.what==Do::None && gatherSite) collect=true;
            else orders.push_back(cmd);
            book=false;
            return;
        }
        const auto id=tray[row];
        auto left=count(id);
        for (auto s:mat) if (s.item==id) left-=s.count;
        if (left<=0) {craftNote="None left in the pack"; return;}
        if (mat[cell].item && mat[cell].item!=id) {craftNote="Choose an empty square with A / D"; return;}
        mat[cell].item=id;
        mat[cell].count+=key==SDL_SCANCODE_F?left:1;
        cell=(cell+1)%9;
    }
    if (key==SDL_SCANCODE_RETURN || (recipeBook && key==SDL_SCANCODE_C)) {
        const auto* r=key==SDL_SCANCODE_C?recipeList()[page].recipe:matchPattern();
        if (!r) {craftNote="No match yet. B opens the recipe book."; return;}
        auto order=cookOrder(*r);
        auto check=session->preview(order);
        if (!check.ok()) {craftNote=check.text;return;}
        orders.push_back(order);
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
    // nearby reports one patch of water. On steep banks the first radial
    // sample may be behind a stone even when the adjacent shallows are clear.
    for (auto& t:near) if (t.kind==K::Water && !t.preview.ok()) {
        bool found=false;
        for (double d=.45;d<=2.1 && !found;d+=.3) for (int k=0;k<20;++k) {
            const double a=k*forge::kPi/10;
            const auto p=play::on_ground(terrain,feet.x+d*std::sin(a),feet.z+d*std::cos(a));
            if (terrain.habitat(p.x,p.z).water<play::kWaterEdge) continue;
            auto o=t.order;
            o.at=p;
            auto pre=session->preview(o);
            if (pre.deny==play::Deny::Blocked || pre.deny==play::Deny::TooFar) continue;
            t.at=p,t.distance=d,t.order=o,t.preview=pre;
            found=true;
            break;
        }
    }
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

    if (difficulty=="Surveying" && terrain.ready(0,0,100)) {
        auto available=[&](auto what) {return bool(findSource(what,{}));};
        suppliesFound=int(nearestWater<boundary)+int(available(item::Berries)||available(item::Root))+
            int(available(item::Stick))+int(available(item::Stone))+int(!terrain.trunks(0,0,100).empty());
        difficulty=suppliesFound<5 || biome=="Ice" || biome=="Desert"?"Extreme":
                   nearestWater>250 || sessionClimate.elevation_m>1400 || std::abs(latitude)>60?"Hard":"Gentle";
        if (biome=="Ice" || biome=="Desert") difficulty+="   /   Emergency kit";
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
