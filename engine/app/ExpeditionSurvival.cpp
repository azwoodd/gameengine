#include "app/Expedition.hpp"
#include "forge/gameplay/MapView.hpp"
#include "forge/gameplay/RestSurface.hpp"
#include "forge/gameplay/WaterPatch.hpp"
#include "gameplay/Game.hpp"
#include <SDL3/SDL.h>
#include <algorithm>
#include <fstream>

namespace bm {
namespace play=forge::play;
namespace item=play::item;
using play::Do;
using play::Order;
using play::TargetKind;

int Expedition::artFor(play::ItemId id) const {
    if (id==Shovel) return 21;
    if (id>=Axe && id<=Chisel) return int(id-Axe)+16;
    switch (id) {
    case item::StoneAxe: return 16;
    case item::Bow: return 29;
    case item::Arrow: return 30;
    case item::StoneKnife: case item::Flake: return 20;
    case item::Berries: return 3;
    case item::Root: return 24;
    case item::RoastRoot: return 25;
    case item::Meat: return 26;
    case item::RoastMeat: return 27;
    case item::Nail: return 28;
    case item::RawWater: case item::CleanWater: case item::Vessel: case item::Bucket: case item::LargeBucket: return 6;
    case item::Bandage: return 4;
    case item::Stick: case item::Bark: case item::Firewood: case item::Torch: return 2;
    case item::Fibre: case item::Cord: case item::Rope: return 7;
    default: return 0;
    }
}

void Expedition::refreshPack() {
    const auto& state=session->state();
    inventory.refresh(state.pack);
    hasGear=!state.issued.empty() || count(item::Rope) || count(Pick);
    // A tool goes to its own quick slot when it first comes to hand. After that it stays where the player puts it.
    for (int i=0;i<9;++i) {
        const auto id=i<8?play::ItemId(Axe+i):item::Rope;
        if (!count(id)) racked.erase(id);
        else if (racked.insert(id).second) inventory.put(i,id);
    }
    // The bow has no place of its own among them. With none free it takes the rake's, which stays on the tool wheel.
    if (!count(item::Bow)) racked.erase(item::Bow);
    else if (racked.insert(item::Bow).second &&
             std::none_of(inventory.slots().begin(),inventory.slots().end(),[](auto id){return id==item::Bow;})) inventory.put(6,item::Bow);
    // A torch, pulley block, fertiliser or dyed cloth, once made, goes to the first free quick slot, once, like the tools.
    for (auto made:{item::Torch,item::Block,item::Fertiliser,item::RedCloth,item::OchreCloth,item::CharcoalCloth,item::BarkCloth,item::GreenCloth}) {
        if (!count(made)) { racked.erase(made); continue; }
        if (!racked.insert(made).second) continue;
        if (std::any_of(inventory.slots().begin(),inventory.slots().end(),[&](auto id){return id==made;})) continue;
        for (int i=0;i<10;++i) if (!play::find_item(inventory.at(i))) { inventory.put(i,made); break; }
    }
    auto has=state.pack;
    for (auto& [id,l]:state.logs) if (l.where==play::Where::Pack) has[PackedLog|id]=1;
    bag.sync(has);
    std::erase_if(chests,[&](auto& c){return !state.camps.contains(c.first);});
    for (auto& [id,slots]:chests) slots.sync(state.camps.at(id).stock);
    for (int i=0;i<10;++i) {
        const auto id=inventory.at(i);
        const auto* def=play::find_item(id);
        belt[i]=!def?tools[10]:id==Shovel?tools[9]:id>=Axe && id<=Chisel?tools[id-Axe]:Slot{id,artFor(id),def->name,"Use"};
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
    if (rackPage && book) return out;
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
    if (book && rackPage) {
        std::vector<std::pair<std::string,Order>> list;
        for (auto& t:tools) if (t.id) {
            Order loan{session->state().issued.contains(t.id)?Do::ReturnTool:Do::Collect};
            loan.item=t.id;
            list.emplace_back(t.name,loan);
        }
        return list;
    }
    if (view.rope.tied) return {{"Untie",Order{Do::Untie}}};
    if (view.shoulder) return {{"Put down",putDown(view.shoulder)}};
    if (focus && focus->kind==TargetKind::Log) {
        auto it=session->state().logs.find(uint32_t(focus->id));
        if (it==session->state().logs.end()) return {};
        auto& l=it->second;
        std::vector<std::pair<std::string,Order>> list;
        auto add=[&](const char* label,Do what) {
            auto& o=list.emplace_back(label,Order{what}).second;
            o.target=l.id;
        };
        if (l.branches_cm3) add("Limb",Do::Limb);
        else {
            add("Lift",Do::Shoulder);
            if (l.timber.length_mm<=session->rules().pack.max_length_mm) {
                if (l.timber.shape==play::Shape::QuarterRound) add("Pack",Do::PackLog);
                add("Firewood",Do::Split);
            }
        }
        if (count(item::Rope)) {
            list.emplace_back("Tie rope",tieAt(l,false));
            if (l.timber.shape==play::Shape::Sawn) list.emplace_back("Lash stack",tieAt(l,true));
        }
        return list;
    }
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

const play::Slots& Expedition::slotsOf(int side) const {
    static const play::Slots none;
    if (!side) return bag;
    const auto it=chests.find(chestId);
    return it==chests.end()?none:it->second;
}

void Expedition::openStock() {
    chestSide=false;
    lifted={};
    clickedCell=-1;
    stockTop[0]=stockTop[1]=row=0;
    packX=chestId?-260.f:0.f;
    packY=195;
    if (chestId) chests[chestId].sync(session->state().camps.at(chestId).stock);
}

int Expedition::stockFirst(int side) const {
    const int wide=int(play::Slots::columns),lines=int(slotsOf(side).size())/wide;
    const int top=std::min(stockTop[side],std::max(0,lines-5));
    if (side!=int(chestSide)) return top*wide;
    const int line=std::clamp(row/wide,0,lines-1);
    return std::clamp(top,std::max(0,line-4),line)*wide;
}

std::optional<std::pair<int,int>> Expedition::stockCell() const {
    const int side=chestId && packX>0;
    const float x=packX-(chestId?(side?10.f:-530.f):-260.f)-22,y=packY-145-84;
    if (x<0 || y<0 || x>=480 || y>=400 || std::fmod(x,80.f)>=76 || std::fmod(y,80.f)>=76) return {};
    return std::pair{side,stockFirst(side)+int(x/80)+6*int(y/80)};
}

int Expedition::beltCell() const {
    const float x=packX+4.5f*83+39,y=packY-(hudTall-111);
    if (x<0 || y<0 || y>84 || x>=9*83 || std::fmod(x,83.f)>=78) return -1;
    return int(x/83);
}

void Expedition::transfer(int side,size_t from,int64_t count,int to) {
    const auto s=slotsOf(side).at(from);
    if (!chestId || !s.count || count<=0) return;
    if (s.item>=PackedLog) {notify("Timber is laid down, not stored in a chest"); return;}
    Order o{side?Do::Retrieve:Do::Store};
    o.site.id=chestId;
    o.item=s.item;
    o.count=int(std::min<int64_t>({count,s.count,1000}));
    auto& chest=chests[chestId];
    (side?chest:bag).next_from(from);
    if (to>=0) (side?bag:chest).next_to(size_t(to));
    orders.push_back(o);
}

void Expedition::useStack(size_t cell,bool drop) {
    const auto s=bag.at(cell);
    if (!s.count) return;
    if (s.item>=PackedLog) orders.push_back(putDown(uint32_t(s.item-PackedLog)));
    else {
        Order o{drop?Do::Drop:Do::Use};
        o.item=s.item;
        bag.next_from(cell);
        orders.push_back(o);
    }
    book=false;
}

// Which thing lies where, and what is on the quick bar. Losing this file costs nothing but the tidying.
void Expedition::keepPlaces() {
    if (placesFile.empty()) return;
    auto cells=[](const play::Slots& s) {
        auto out=TripJson::array();
        for (auto& c:s.cells()) out.push_back({c.item,c.count});
        return out;
    };
    TripJson all{{"version",1},{"belt",inventory.slots()},{"pack",cells(bag)},{"chests",TripJson::object()},{"creative",creative},
                 {"ladder_raised",ladder.raised}};
    for (auto& [id,s]:chests) all["chests"][std::to_string(id)]=cells(s);
    auto text=all.dump();
    if (text==placesKept) return;
    std::error_code err;
    const auto temp=fs::path(placesFile).replace_extension(".tmp");
    {
        std::ofstream f(temp,std::ios::binary|std::ios::trunc);
        f<<text;
        if (!f.good()) return;
    }
    fs::rename(temp,placesFile,err);
    if (!err) placesKept=std::move(text);
}

void Expedition::recallPlaces() {
    std::error_code err;
    if (placesFile.empty() || !fs::exists(placesFile,err)) return;
    try {
        const auto data=read_file(placesFile,2000000);
        const auto all=TripJson::parse(data.begin(),data.end());
        require(all.at("version")==1,"arrangement version");
        auto cells=[](const TripJson& v) {
            std::vector<play::Stack> out;
            for (auto& c:v) out.push_back({c.at(0).get<play::ItemId>(),c.at(1).get<int64_t>()});
            return out;
        };
        bag.restore(cells(all.at("pack")));
        for (auto& [id,v]:all.at("chests").items()) chests[uint32_t(std::stoul(id))].restore(cells(v));
        creative=all.value("creative",false);
        autoRefill|=creative;
        ladder.raised=all.value("ladder_raised",false);  // the work deck's rope ladder stays wound up or let down
        ladder.wound=ladder.raised?1.f:0.f;
        const auto& quick=all.at("belt");
        for (int i=0;i<9;++i) inventory.put(i,play::kEmptyHands);
        for (int i=0;i<9;++i) if (const auto id=quick.at(i).get<play::ItemId>();id!=play::kEmptyHands) inventory.put(i,id);
        refreshPack();
    } catch (const std::exception& e) {
        BM_WARN("the arrangement of the pack could not be read: %s",e.what());
    }
}

void Expedition::stockPointer(float dx,float dy,int button,bool whole) {
    packX=std::clamp(packX+dx,-720.f,720.f);
    packY=std::clamp(packY+dy,126.f,hudTall-18);
    if (lifted.side>=0) {
        lifted.moved|=std::hypot(packX-lifted.x,packY-lifted.y)>9;
        return;
    }
    if (!button) return;
    if (const int slot=beltCell();slot>=0) {
        const auto id=inventory.at(slot);
        if (id==play::kEmptyHands) return;
        if (button==SDL_BUTTON_LEFT) lifted={2,size_t(slot),1,false,false,packX,packY};
        else inventory.put(slot,play::kEmptyHands),refreshPack();
        return;
    }
    const int side=chestId && packX>0;
    const float x=packX-(chestId?(side?10.f:-530.f):-260.f);
    const float y=packY-145;
    if (button==SDL_BUTTON_LEFT && x>=465 && x<=513 && y<36) {
        menuKey(SDL_SCANCODE_ESCAPE);
        return;
    }
    if (button==SDL_BUTTON_LEFT && y>=546 && y<=589 && x>=24 && x<496) {
        if (chestId) chestSide=bool(side);
        constexpr int keys[]={SDL_SCANCODE_E,SDL_SCANCODE_R,SDL_SCANCODE_T};
        if (const int i=int((x-24)/160);x-24-160*i<152) menuKey(keys[i]);
        return;
    }
    const auto at=stockCell();
    if (!at) return;
    const int first=stockFirst(side);
    stockTop[int(chestSide)]=stockFirst(int(chestSide))/6;
    stockTop[side]=first/6;
    chestSide=bool(side);
    row=at->second;
    const auto n=slotsOf(side).at(size_t(row)).count;
    if (!n) return;
    if (button==SDL_BUTTON_LEFT && whole) {
        if (chestId) transfer(side,size_t(row),n);
        else useStack(size_t(row),false);
    } else if (button==SDL_BUTTON_MIDDLE) transfer(side,size_t(row),(n+1)/2);
    else lifted={side,size_t(row),button==SDL_BUTTON_RIGHT?(n+1)/2:n,button==SDL_BUTTON_RIGHT,false,packX,packY};
}

void Expedition::stockWheel(int way) {
    if (lifted.side>=0 && lifted.side<2) {
        lifted.count=std::clamp<int64_t>(lifted.count+way,1,slotsOf(lifted.side).at(lifted.from).count);
        lifted.moved=true;
        return;
    }
    const int side=chestId && packX>0,lines=int(slotsOf(side).size())/6;
    if (lines>5) {
        stockTop[side]=std::clamp(stockFirst(side)/6-way,0,lines-5);
        if (side==int(chestSide)) row=std::clamp(row,stockTop[side]*6,stockTop[side]*6+29);
    } else menuKey(way>0?SDL_SCANCODE_LEFT:SDL_SCANCODE_RIGHT);
}

void Expedition::stockRelease() {
    const auto h=lifted;
    lifted={};
    if (h.side<0) return;
    const auto what=h.side==2?inventory.at(int(h.from)):slotsOf(h.side).at(h.from).item;
    if (!h.moved) {
        if (h.side==2) return;
        const int cell=h.side*1000+int(h.from);
        const bool twice=clickedCell==cell && now-clickedAt<22;
        clickedCell=twice?-1:cell;
        clickedAt=now;
        if (h.half) chestId?transfer(h.side,h.from,1):useStack(h.from,false);
        else if (twice) chestId?transfer(h.side,h.from,h.count):useStack(h.from,false);
        return;
    }
    if (const int slot=beltCell();slot>=0) {
        if (h.side!=1 && what<PackedLog && inventory.put(slot,what)) refreshPack();
        return;
    }
    if (h.side==2) {   // pulled off the bar
        inventory.put(int(h.from),play::kEmptyHands);
            refreshPack();
        return;
    }
    if (const auto to=stockCell()) {
        if (to->first!=h.side) transfer(h.side,h.from,h.count,to->second);
        else if ((h.side?chests[chestId]:bag).move(h.from,size_t(to->second),h.count)) row=to->second;
        return;
    }
    const float reach=chestId?530.f:260.f;
    if (h.side==0 && (std::abs(packX)>reach || packY>750)) {
        if (what>=PackedLog) { orders.push_back(putDown(uint32_t(what-PackedLog))); book=false; return; }
        Order o{Do::Drop};
        o.item=what;
        o.count=int(std::min<int64_t>(h.count,1000));
        bag.next_from(h.from);
        orders.push_back(o);
    }
}

void Expedition::menuKey(int key) {
    if (rackPage && nearKit && key==SDL_SCANCODE_F) {
        collectKit();
        book=rackPage=false;
        return;
    }
    if (rackPage && nearKit && key==SDL_SCANCODE_R) {
        for (auto t:tools) if (t.id && session->state().issued.contains(t.id) && count(t.id)) {
            Order o{Do::ReturnTool};
            o.item=t.id;
            if (session->preview(o).ok()) orders.push_back(o);
        }
        return;
    }
    if (chestId) {
        if (key==SDL_SCANCODE_ESCAPE || key==SDL_SCANCODE_F || key==SDL_SCANCODE_I) {
            chestId=0; book=false; return;
        }
        if (key==SDL_SCANCODE_A || key==SDL_SCANCODE_D) {
            chestSide=key==SDL_SCANCODE_D;
            row=0;
        }
    }
    if (chestId || (!cookbook && !rackPage)) {
        const int n=int(slotsOf(chestSide).size());
        row=std::clamp(row,0,n-1);
        if (key==SDL_SCANCODE_DOWN || key==SDL_SCANCODE_S) row=std::min(n-1,row+6);
        if (key==SDL_SCANCODE_UP || key==SDL_SCANCODE_W) row=std::max(0,row-6);
        if (key==SDL_SCANCODE_RIGHT || (key==SDL_SCANCODE_D && !chestId)) row=(row+1)%n;
        if (key==SDL_SCANCODE_LEFT || (key==SDL_SCANCODE_A && !chestId)) row=(row+n-1)%n;
        if (key==SDL_SCANCODE_T) (chestSide?chests[chestId]:bag).tidy();
        const bool one=key==SDL_SCANCODE_E || key==SDL_SCANCODE_RETURN;
        if (chestId) {
            const auto has=slotsOf(chestSide).at(size_t(row)).count;
            if (one || key==SDL_SCANCODE_R || key==SDL_SCANCODE_H) transfer(chestSide,size_t(row),one?1:key==SDL_SCANCODE_R?has:(has+1)/2);
            return;
        }
        if (one || key==SDL_SCANCODE_R) { useStack(size_t(row),!one); return; }
    }
    if ((rackPage && key==SDL_SCANCODE_G) || key==SDL_SCANCODE_ESCAPE || (key==SDL_SCANCODE_Q && cookbook) || (key==SDL_SCANCODE_I && !cookbook)) {
        book=false;
        return;
    }
    if (key==SDL_SCANCODE_I || key==SDL_SCANCODE_Q) {
        rackPage=false;
        cookbook=key==SDL_SCANCODE_Q;
        if (cookbook) openMat();
        else openStock();
        return;
    }
    auto tray=ingredients();
    auto context=contextActions();
    int size=cookbook?int(tray.size()+context.size()):0;
    const bool next=key==SDL_SCANCODE_DOWN || key==SDL_SCANCODE_S;
    const bool prev=key==SDL_SCANCODE_UP || key==SDL_SCANCODE_W;
    if (size) row=(std::clamp(row,0,size-1)+size+int(next)-int(prev))%size;
    if (!cookbook) return;
    craftNote.clear();
    if (rackPage && key!=SDL_SCANCODE_E && key!=SDL_SCANCODE_F) return;
    if (key==SDL_SCANCODE_B) recipeBook=!recipeBook;
    if (recipeBook && key==SDL_SCANCODE_Z) {
        auto& recipe=*recipeList()[page].recipe;
        mat={}; cell=0;
        for (auto part:recipe.in) {
            part.count=std::min(part.count,count(part.item));
            if (part.count) mat[cell++]=part;
        }
        cell%=9;
    }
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
            if (!rackPage || nearKit) orders.push_back(cmd);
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
    if (what==Do::Position) badges|=1u<<4;
    constexpr Do deeds[]={Do::Limb,Do::Saw,Do::Mill,Do::Lash,Do::Place,Do::Secure,Do::Raise,Do::Harvest,Do::Dress,Do::Befriend,Do::TameHorse};
    for (unsigned i=0;i<std::size(deeds);++i) if (what==deeds[i]) badges|=1u<<i;
    if (what==Do::Rest && day>=2) goals|=32;
}

bool Expedition::wolfNearby() const {
    for (const auto& a:fauna.animals())
        if (const auto n=play::species(a.kind).nature;a.health && (n==play::Nature::Hunter || n==play::Nature::Bear) && !session->state().companions.contains(a.key) &&
            length(a.p-forge::DVec3{feet.x,feet.y,feet.z})<14.) return true;
    return false;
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
    rockHint.clear();
    if (auto* rock=facingRock()) {
        auto name=play::find_item(play::mineral(rock->centre()))->name;
        rockHint=selection.held==Pick?format("Hold LMB   Mine %s     %d / 4",name,rock->strikes):
            format("%s    /    %s",name,count(Pick)?"4   Equip pickaxe":"F   Take a pickaxe at the rack");
    }
    places=session->nearby(30,256);
    auto near=session->nearby(session->rules().reach_m,96);
    // A mill or X selection can become the bottom of a newly released stack.
    // Keep focus on that stack even when another piece is closer.
    const auto& logs=session->state().logs;
    if (targetId && targetId<=UINT32_MAX)
        if (auto it=logs.find(uint32_t(targetId));it!=logs.end()) targetId=session->top_board(it->second);
    // nearby reports one patch of water. On steep banks the first radial
    // sample may be behind a stone even when the adjacent shallows are clear.
    for (auto& t:near) if (t.kind==K::Water && t.name!="Pool" && !t.preview.ok()) {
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
    // What the player looks at comes first, then whatever is nearest. X still steps through the rest,
    // and its choice stands until the view moves on to something else.
    uint64_t looked=0;
    if (gaze.x!=0 || gaze.y!=0 || gaze.z!=0) {
        const forge::DVec3 from{eye.x,eye.y,eye.z},to=from+forge::DVec3{gaze.x,gaze.y,gaze.z}*9.;
        const auto& made=session->state();
        double first=1e9;
        for (auto& t:near) {
            auto a=t.at,b=t.at;
            double wide=t.kind==K::Place || t.kind==K::Pile?.16:.0;
            const play::Timber* timber=nullptr;
            if (auto l=made.logs.find(uint32_t(t.id));t.kind==K::Log && l!=made.logs.end())
                a=metres(l->second.a),b=metres(l->second.b),timber=&l->second.timber;
            else if (auto m=made.members.find(uint32_t(t.id));t.kind==K::Member && m!=made.members.end())
                a=metres(m->second.a),b=metres(m->second.b),timber=&m->second.timber;
            if (timber) wide=timber->a_mm*.0005+.05;
            if (wide<=0) continue;
            double v;
            const double rank=aimRank(from,to,a,b,wide,v);
            if (rank>=0 && rank<first) first=rank,looked=t.id;
        }
        if (looked && looked<=UINT32_MAX)
            if (auto it=logs.find(uint32_t(looked));it!=logs.end()) looked=session->top_board(it->second);
    }
    if (looked && looked!=lookedAt) targetId=0;
    if (looked) lookedAt=looked;
    auto best=near.end();
    double score=1e9;
    for (auto it=near.begin();it!=near.end();++it) {
        const bool wood=it->kind==K::Log || it->kind==K::Member;
        const bool working=selection.held==Axe || selection.held==item::StoneAxe || selection.held==Saw ||
            selection.held==Hammer || selection.held==Chisel || selection.held==item::Rope;
        const double d=it->distance-(working && wood?4.:0.)-(it->kind==K::Fire?.55:0)+(it->preview.deny==play::Deny::Blocked || it->preview.deny==play::Deny::TooFar?5:0);
        if (d<score) best=it,score=d;
        if (targetId ? it->id==targetId : looked && it->id==looked) {best=it; break;}
    }
    // A tracked resource within reach takes priority over a tree or tool prompt.
    if (track && !targetId && !view.shoulder && !view.rope.tied) {
        auto match=std::find_if(near.begin(),near.end(),[&](const auto& t){
            return t.kind==K::Place && t.item==trails[track].item && t.preview.ok();
        });
        if (match!=near.end()) best=match;
    }
    if (targetId && (best==near.end() || best->id!=targetId)) targetId=0;
    if (cycle && best!=near.end()) {
        if (++best==near.end()) best=near.begin();
        targetId=best->id;
    }
    focus.reset();
    hint.clear();
    if (best==near.end()) {targetId=0;return;}
    auto& t=*best;
    if (t.kind==K::Log && session->state().logs.contains(uint32_t(t.id))) {
        auto& timber=session->state().logs.at(uint32_t(t.id)).timber;
        if (timber.shape==play::Shape::Sawn && timber.b_mm==100) t.name="Beam";
    }
    if (t.kind==K::Place) {
        t.order.count=t.count;
        while (t.order.count>1 && session->preview(t.order).deny==play::Deny::PackFull) --t.order.count;
        hint=format("E   Gather %s   x%d",t.name.c_str(),t.order.count);
    } else if (t.kind==K::Water) {
        t.order.what=Do::Fill;
        t.order.count=session->rules().pack.vessel_units;
        hint="E   Fill vessel     J   Drink untreated  (-1.5 health)";
        if (t.name=="Pool") {
            const int portions=play::portions_in(play::scoop_patch(session->state().surface_water,t.at,1000));
            hint=format("Pool %.2f L    ",portions*.25)+hint;
        }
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
    } else if (t.kind==K::Pile) hint=format("E   Pick up %s   x%d",t.name.c_str(),t.count);
    else if (t.kind!=K::Log && t.kind!=K::Member) hint=std::string("E   ")+play::do_name(t.order.what);
    if (near.size()>1) hint+="    X   Next";
    focus=t;
}

// The rope keeps the bucket at most 2.4 m behind. Each tick it is dragged, a yank faster than a careful walk, or
// a steep slope under it, builds the chance it goes over; a fuller bucket goes over sooner. Over, it spills.
bool Expedition::towStep(unsigned& press) {
    auto it=session->state().buckets.find(tow.id);
    if (it==session->state().buckets.end() || it->second.held || selection.held!=play::item::Rope ||
        !count(play::item::Rope) || fauna.mounted) {
        towCommit();
        tow={};
        return false;
    }
    const auto& v=it->second;
    const bool large=session->state().large_buckets.contains(v.id);
    const forge::DVec3 me{feet.x,feet.y,feet.z};
    const int64_t steps=std::clamp<int64_t>(now-tow.tick,0,30);
    tow.tick=now;
    for (int64_t i=0;i<steps;++i) {
        constexpr double dt=1/60.,rope=2.4;
        auto d=tow.at-me;
        d.y=0;
        const double dist=forge::length(d);
        double speed=0;
        if (dist>rope) {
            const auto next=play::rest_surface(terrain,session->state(),
                {me.x+d.x*rope/dist,me.y+1.05,me.z+d.z*rope/dist},large?.076:.060).at;
            speed=play::flat_length(next-tow.at)/dt;
            tow.at=next;
            if (tow.tip<.05f) tow.yaw=float(std::atan2(d.x,d.z));  // mouth towards the puller when it goes
        }
        const auto gx=play::on_ground(terrain,tow.at.x+.3,tow.at.z),gz=play::on_ground(terrain,tow.at.x,tow.at.z+.3);
        const double ground=terrain.ground(tow.at.x,tow.at.z);
        const double slope=tow.at.y>ground+.045?0.:std::hypot(gx.y-ground,gz.y-ground)/.3;
        const int left=v.units-tow.spilled;
        if (tow.tip<1) {
            const double fill=double(left)/session->state().bucket_units(v.id);
            tow.risk=std::max(0.,tow.risk+dt*(std::max(0.,speed-1.7)*(1.2+fill+(large?.3:0))+std::max(0.,slope-.4)*2.5-.3));
            if (tow.risk>1 || tow.tip>0) tow.tip=std::min(1.f,tow.tip+float(dt*4.5));
            if (tow.tip>=1) notify("The bucket tipped over");
        }
        if (tow.tip>.5f && left>0) {
            tow.spill+=dt*12;  // about 3 litres a second
            while (tow.spill>=1 && v.units-tow.spilled>0) ++tow.spilled,tow.spill-=1;
        }
    }
    timberHint=format("%s bucket on the rope   %.2f L%s    E   Untie",large?"Large":"Medium",(v.units-tow.spilled)*.25,
                      tow.tip>=1?"   tipped over":"");
    campHint.clear();
    campHelp.clear();
    if (press&play::kInteract) {
        press&=~play::kInteract;
        if (tow.tip>=1) tippedBuckets[tow.id]=tow.yaw;
        towCommit();
        tow={};
        notify("Untied");
        return true;
    }
    if (now-tow.saved>600) towCommit();  // keep the record near, every ten seconds
    return true;
}

void Expedition::towCommit() {
    const auto it=session->state().buckets.find(tow.id);
    if (it==session->state().buckets.end()) return;
    if (play::flat_length(tow.at-play::metres(it->second.at))<.05 && !tow.spilled) return;
    Order o{};
    o.what=Do::DragBucket;
    o.target=tow.id;
    o.at=tow.at;
    o.count=tow.spilled;
    orders.push_back(o);
    tow.spilled=0;
    tow.saved=now;
}

bool Expedition::bucketKeys(unsigned& press,unsigned down) {
    if (tow.id && towStep(press)) return true;
    if (book || mapOpen || build || campMode || fauna.mounted || view.shoulder || view.rope.tied || status.collapsed || selection.open) return false;
    const play::WaterBucket* bucket=nullptr;
    double best=1.65;
    for (auto& [_,v]:session->state().buckets) {
        if (v.held) { bucket=&v; break; }
        const auto d=play::metres(v.at)-forge::DVec3{feet.x,feet.y,feet.z};
        const auto dist=forge::length(d);
        if (dist<best && (dist<1. || d.x*gaze.x+d.z*gaze.z>0)) bucket=&v,best=dist;
    }
    if (bucket && !bucket->held && selection.held==play::item::Rope && count(play::item::Rope) && !tow.id) {
        // A rope in hand ties to the handle of a bucket standing nearby, to drag it along (Aaron, 16 December).
        timberHint="Bucket   E   Tie the rope to its handle";
        if (press&play::kInteract) {
            press&=~play::kInteract;
            tow={};
            tow.id=bucket->id;
            tow.at=play::metres(bucket->at);
            tow.tick=tow.saved=now;
            if (const auto t=tippedBuckets.find(tow.id);t!=tippedBuckets.end()) tow.tip=1,tow.yaw=t->second;
            notify("Tied to the handle. Walk to drag it, E to untie");
        }
        return true;
    }
    if (!bucket || (!bucket->held && selection.held!=Hands)) return false;
    const auto& v=*bucket;
    const auto dir=Quat::yaw(camera_yaw()).rotate({0,0,-.85f});
    auto at=play::on_ground(terrain,feet.x+dir.x,feet.z+dir.z);
    const auto target=v.held?douseTarget():0;
    uint32_t receiver=0;
    double gap=.32;
    if (v.held && !target) for (const auto& [id,other]:session->state().buckets) {
        if (other.held || tippedBuckets.contains(id)) continue;
        const auto pos=play::metres(other.at);
        const auto distance=play::flat_length(pos-at);
        if (distance<gap && std::abs(pos.y-feet.y)<1.1) receiver=id,gap=distance;
    }
    const bool large=session->state().large_buckets.contains(v.id);
    timberHint=format("%s bucket   %.2f / %d L    E   %s",large?"Large":"Medium",v.units*.25,
                      session->state().bucket_units(v.id)/4,v.held?"Set down":"Pick up");
    const auto* vessel=play::find_item(large?item::LargeBucket:item::Bucket);
    if (vessel) timberHint+=format("    %.2f kg",.001*vessel->mass_g+.25*v.units);
    campHint.clear();
    campHelp.clear();
    if (v.held) {
        const int portions=play::portions_in(play::scoop_patch(session->state().surface_water,at,1000));
        campHint=portions?format("LMB   Scoop %.2f L available    RMB   Pour",portions*.25):
                          "Hold LMB   Scoop    Hold RMB   Pour";
        if (!portions && terrain.open_basin(at.x,at.z)) {
            std::vector<play::WaterTransfer> draw;
            const int available=play::draw_source(terrain,session->state(),at,1000,draw);
            if (!available) campHint="Too shallow to scoop    RMB   Pour";
            else campHint=format("LMB   Scoop untreated water    %.2f%s L in reach    RMB   Pour",
                                 available*.25,available==1000?"+":"");
        }
        if (receiver) campHint+=format(" into bucket (%.2f L free)",
            (session->state().bucket_units(receiver)-session->state().buckets.at(receiver).units)*.25);
        if (target) campHint+=format(" on fire (%d L)",play::douse_units(session->state().blazes.at(target).on)/4);
    }
    if (view.job.request) return true;
    Order o{};
    o.target=v.id;
    if (press&play::kInteract) {
        press&=~play::kInteract;
        o.what=v.held?Do::SetBucket:Do::LiftBucket;
        bucketDip=bucketPour=0;
        if (!v.held) tippedBuckets.erase(v.id);  // picked up, it stands again
        o.at=at;
    } else if (v.held && now>=bucketNext && (down&(play::kUse|easeKey))) {
        bucketNext=now+8;
        if (down&easeKey) {
            o.what=receiver?Do::Decant:Do::PourBucket;
            o.other=receiver?receiver:target;
            o.at=at;
        } else {
            o.what=Do::DipBucket;
            o.at=at;
        }
        auto check=session->preview(o);
        if (!check.ok()) {notify(check.text);bucketNext=now+24;return true;}
        if (o.what==Do::DipBucket) {
            if (bucketDip<=now) bucketStart=now;
            bucketDip=now+15;
            bucketPour=0;
        }
    } else return true;
    orders.push_back(o);
    return true;
}

uint32_t Expedition::douseTarget() const {
    if (build || book || campMode || view.shoulder || view.rope.tied || fauna.mounted || view.job.request) return 0;
    uint32_t id=0;
    double best=3.6;
    for (const auto& [key,b]:session->state().blazes) {
        auto p=session->blaze_point(b);
        if (!p) continue;
        if (b.on==play::BurnOn::Tree) *p=play::metres(b.at)+forge::DVec3{0,1,0};
        const auto d=*p-forge::DVec3{feet.x,feet.y+1,feet.z};
        const double dist=forge::length(d);
        if (dist>3.6) continue;
        const double facingDot=(d.x*gaze.x+d.y*gaze.y+d.z*gaze.z)/std::max(.01,dist);
        if (facingDot<.45 && dist>1.45) continue;
        const auto score=dist*.4+1.-facingDot;
        if (score<best) best=score,id=key;
    }
    return id;
}

void Expedition::survivalKeys(unsigned press,bool use,Game& game) {
    if (press&Track) track=(track+1)%int(std::size(trails)),guide();
    if (press&Cancel) orders.push_back({Do::Cancel});
    else if ((press&play::kCraft) && selection.held==Hoe && !book && !build && !view.shoulder && !view.rope.tied) {
        auto p=feet+DVec3(Quat::yaw(facing).rotate({0,0,-1.28f}));
        if (!game.character().grounded() || length(p-bench)<1.1 || std::hypot(p.x,p.z)<1.5)
            return notify("Leave the landing and the rack clear");
        if (snowDepth(p.x,p.z)>.02) return notify("Rake the snow away before planting");
        Order o{Do::Plant};
        o.at={p.x,p.y,p.z};
        orders.push_back(o);
    }
    else if (press&Rest) {
        if (wolfNearby()) return notify("Wolf nearby   /   Move to safety before resting");
        Order o{Do::Rest};
        o.count=sleepHours();
        orders.push_back(o);
    } else if (press&Ring) {
        Order o{Do::BuildFire};
        o.at=fireSite();
        orders.push_back(o);
    } else if (use && selection.held==item::Fertiliser && !book && !build) {
        // Ash fertiliser (Aaron, 16 December: something like bone meal): the nearest young sapling in reach grows
        // on three days; else the nearest picked bush or root grows back now.
        Order o{Do::Fertilise};
        o.count=0;  // the sapling's place plus one when one is found; an order counts one by default
        const forge::DVec3 here{feet.x,feet.y,feet.z};
        double best=2.6;
        const auto& planted=session->state().planted;
        for (size_t i=0;i<planted.size();++i) if (planted[i].growth(session->tick())<1) {
            const auto at=metres(planted[i].at);
            if (const double d=std::hypot(at.x-here.x,at.z-here.z);d<best) best=d,o.count=int32_t(i+1);
        }
        if (!o.count) if (const auto plant=session->regrowing(here,2.6)) o.target=plant->first;
        if (!o.count && !o.target) return notify("Hold it to a young sapling, or a bush or root that has been picked");
        orders.push_back(o);
    } else if (use && selection.held==item::Torch && !book && !build) {
        // Lit from a burning fire, held close (Aaron, 15 December). Alight, it sets what is in front burning: the
        // tree, piece, log or camp in reach, else the ground (16 December). It dips to it and back.
        if (torchLit>=0) {
            const auto aim=fireAim();
            torchDip=now;
            torchDipLow=aim.on==play::BurnOn::Ground || aim.at.y<feet.y+.6;
            const auto problem=session->ignite_problem(aim.on,aim.what,aim.at);
            if (!problem.empty()) return notify(problem);
            if (session->ignite(aim.on,aim.what,aim.at)) notify(aim.on==play::BurnOn::Ground?"The ground has caught":"It has caught");
            return;
        }
        bool fire=false;
        const forge::DVec3 here{feet.x,feet.y,feet.z};
        for (const auto& [_,f]:session->state().fires)
            fire|=f.lit && forge::length(metres(f.at)-here)<1.9;
        for (const auto& [_,b]:session->state().blazes)  // or from anything on fire
            if (const auto p=session->blaze_point(b); p && session->blaze_heat(b)>.3) fire|=forge::length(*p-here)<3.;
        if (!fire) return notify("Hold the torch to a lit fire to light it");
        torchLit=now;
        notify("Torch lit");
    } else if (press&(Eat|Quench) || (use && selection.held>=100 && selection.held<Axe)) {
        Order o{Do::Use};
        o.item=press&Eat?(count(item::RoastMeat)?item::RoastMeat:count(item::RoastRoot)?item::RoastRoot:item::Berries):
               press&Quench?play::ItemId(item::CleanWater):selection.held;
        if (o.item==item::RawWater) notify("I   Use untreated water in pack  /  Costs 1.5 health");
        else orders.push_back(o);
    } else if ((press&play::kInteract) && focus && !build) {
        if (focus->kind!=TargetKind::Log && focus->kind!=TargetKind::Member) orders.push_back(focus->order);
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
        if (d<best) best=d,found=p;
    };
    if (want==4) {
        for (const auto& a:fauna.animals()) if (play::species(a.kind).nature==play::Nature::Grazer && a.health) offer(a.p);
    } else if (want==5) {
        for (const auto& [id,c]:session->state().camps)
            if (play::generated_site(id) && c.plan.kind==play::CampKind::Chest) offer(metres(c.plan.at));
    } else if (want==6) {
        for (const auto& [key,c]:session->state().dead) if (!c.taken) offer(metres(c.at));
    } else if (want==item::RawWater) {
        for (auto p:waterSources) if (play::flat_length(p-from)<best && basin(p.x,p.z).depth>.015 &&
            terrain.open_basin(p.x,p.z)) offer(p);
        if (biome!="Ice" && std::max(std::abs(from.x),std::abs(from.z))>boundary-200)
            for(int i=-32;i<=32;++i) for(int j=-32;j<=32;++j) {
                forge::DVec3 p{from.x+8*i,0,from.z+8*j};
                if (nature.field(p.x,p.z)[3]>=91 && basin(p.x,p.z).depth>.015) offer(p);
            }
    } else if (want==item::Iron || want==2) {
        for (const auto& [_,cl]:clusters) for (const auto& b:cl.rocks) {
            auto ore=play::mineral(b.centre());
            if (ore==want || (want==2 && ore!=item::Stone)) offer(metres(b.centre()));
        }
    } else if (want==3) {
        for (const auto& [_,c]:session->state().camps) offer(metres(c.plan.at));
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
        return forageHabitat(a.x,a.z);
    },session->rules().forage};
    for (const auto& [key,c]:clusters) if (!forage.contains(key) && std::hypot(c.center.x-feet.x,c.center.z-feet.z)<260) {
        forge::Tile t;
        if (forge::tile_from_key(key,t)) forage.emplace(key,play::tile_nodes(t,config,ground));
    }

    if (difficulty=="Surveying" && terrain.ready(feet.x,feet.z,100)) {
        auto available=[&](auto what) {return bool(findSource(what,here));};
        suppliesFound=int(nearestWater<boundary)+int(available(item::Berries)||available(item::Root))+
            int(available(item::Stick))+int(available(item::Stone))+int(!terrain.trunks(feet.x,feet.z,100).empty());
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
