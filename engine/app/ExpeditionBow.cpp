// Bow and arrows in the game: what the hands do, where arrows go, and how both are drawn. The rules are in
// forge/gameplay/Archery.hpp and the saved part in Field. Nothing here knows a list of things that can be hit.
#include "app/Expedition.hpp"
#include "app/BowArt.hpp"
#include "app/FieldGlove.hpp"
#include "forge/gameplay/Species.hpp"
#include "forge/geo/Hash.hpp"
#include "gameplay/Game.hpp"
#include <cmath>

namespace bm {
namespace play = forge::play;
namespace item = forge::play::item;
using play::Struck;

namespace {
DVec3 here(forge::DVec3 p) { return {p.x,p.y,p.z}; }
forge::DVec3 there(DVec3 p) { return {p.x,p.y,p.z}; }
float ease(float t) { t=std::clamp(t,0.f,1.f); return t*t*(3-2*t); }
Quat about(Vec3 axis,float a) { return Quat::axis_angle(axis,a); }
// A space whose -Z is `way` and whose +Y is as near `up` as that allows.
Mat4 facing_to(Vec3 at,Vec3 way,Vec3 up) {
    const auto z=-normalize(way);
    auto y=up-z*dot(up,z);
    y=length(y)>1e-4f?normalize(y):normalize(cross(z,std::abs(z.x)<.8f?Vec3{1,0,0}:Vec3{0,1,0}));
    const auto x=cross(y,z);
    Mat4 m;
    const Vec3 rows[]={x,y,z,at};
    for (int i=0;i<4;++i) m.m[i][0]=rows[i].x,m.m[i][1]=rows[i].y,m.m[i][2]=rows[i].z;
    return m;
}
} // namespace

// What a step of an arrow meets first. Everything with a body answers by what it is made of. Beyond the bodies
// near the player the same trees, rocks and ground answer by their measures.
play::ArrowHit Expedition::arrowMeets(const forge::DVec3& a,const forge::DVec3& b) const {
    play::ArrowHit best;
    const auto way=b-a;
    const double len=forge::length(way);
    if (len<1e-6) return best;
    double first=1+1e-9;
    auto take=[&](double part,Struck what,forge::DVec3 normal) {
        part=std::max(0.,part);
        if (part>=first) return false;
        first=part;
        best={};
        best.what=what,best.at=a+way*part,best.normal=normal,best.part=part;
        return true;
    };
    auto soil=[&](const forge::DVec3& p) { return terrain.habitat(p.x,p.z).rock>.52?Struck::Stone:Struck::Soil; };
    RayHit hit;
    if (physics.raycast(here(a),Vec3(here(way)),hit,true)) {
        const auto at=there(hit.point);
        Struck what=Struck::Wood;  // logs, huts, frames, stumps, trees: most that stands here is wood
        switch (hit.user>>48) {
            case 0x5746: what=soil(at); break;
            case 0x534e: what=Struck::Soil; break;
            case 0x524f: what=Struck::Stone; break;
            case 0x4341: {
                double near=1e9;
                for (const auto& [_,c]:session->state().camps)
                    if (const double d=forge::length(metres(c.plan.at)-at);d<near) near=d,what=c.plan.kind==play::CampKind::Tent || c.plan.kind==play::CampKind::Tarp?Struck::Cloth:Struck::Wood;
                break;
            }
            default: break;
        }
        take(hit.distance/len,what,{hit.normal.x,hit.normal.y,hit.normal.z});
    }
    const auto mid=(a+b)*.5;
    for (const auto& t:terrain.trunks(mid.x,mid.z,len*.5+1.5)) {
        if (trunks.contains(t.key)) continue;
        double u,v;
        const auto top=t.foot+forge::DVec3{0,t.height,0};
        const double gap=play::segment_gap(a,b,t.foot,top,u,v),r=t.radius_at(v*t.height);
        if (gap>=r) continue;
        const double part=std::max(0.,u-std::sqrt(r*r-gap*gap)/len);
        auto out=a+way*part-(t.foot+forge::DVec3{0,v*t.height,0});
        out.y=0;
        take(part,Struck::Wood,forge::length(out)>1e-6?forge::normalize(out):way*(-1/len));
    }
    for (const auto& s:terrain.boulders(mid.x,mid.z,len*.5+1.5)) {
        if (std::hypot(s.centre.x-feet.x,s.centre.z-feet.z)<17) continue;  // those have a body
        double u,v;
        const double gap=play::segment_gap(a,b,s.centre,s.centre,u,v),r=s.radius*.8;
        if (gap<r) take(u-std::sqrt(r*r-gap*gap)/len,Struck::Stone,forge::normalize(a+way*u-s.centre));
    }
    if (const auto pool=basin(b.x,b.z);pool.depth>.04 && b.y<pool.surface && a.y>=pool.surface)
        take((a.y-pool.surface)/std::max(1e-9,a.y-b.y),Struck::Water,{0,1,0});
    if (b.y<groundY(b.x,b.z) && a.y>=groundY(a.x,a.z)-.05) {
        double low=0,high=1;
        for (int i=0;i<12;++i) {
            const double m=(low+high)*.5;
            const auto p=a+way*m;
            (p.y<groundY(p.x,p.z)?high:low)=m;
        }
        const auto p=a+way*high;
        take(high,soil(p),forge::normalize({groundY(p.x-.3,p.z)-groundY(p.x+.3,p.z),.6,groundY(p.x,p.z-.3)-groundY(p.x,p.z+.3)}));
    }
    // Every body that lives, limb by limb. One's own animals are never in the way.
    const double clock=double(now)/60.;
    for (const auto& q:fauna.animals()) {
        if (!q.health || session->state().companions.contains(q.key)) continue;
        const auto body=living.find(q.key);
        double u,v;
        if (body==living.end() || std::abs(body->second.clock-clock)>.4) {  // not drawn, so not posed
            const auto& kin=play::species(q.kind);
            // Its trunk, nose to tail, at the height it carries it: a bear is as long as it is high.
            const double high=std::max(.1,kin.leg_m>0?kin.leg_m*1.15:kin.rules.radius*1.6),r=std::max(.06,kin.rules.radius*.75);
            const double half=std::max(r,high*.9);
            const forge::DVec3 fore{-std::sin(q.yaw)*half,0,-std::cos(q.yaw)*half},centre=q.p+forge::DVec3{0,high,0};
            const double gap=play::segment_gap(a,b,centre-fore,centre+fore,u,v);
            if (gap<r && take(u-std::sqrt(r*r-gap*gap)/len,Struck::Flesh,way*(-1/len))) best.body=q.key;
            continue;
        }
        const auto& form=body->second;
        if (play::segment_gap(a,b,there(form.centre),there(form.centre),u,v)>form.reach) continue;
        double most=0;
        for (const auto& l:form.limbs) most=std::max(most,l.reach*std::max(l.ra,l.rb));
        for (size_t i=0;i<form.limbs.size();++i) {
            const auto& l=form.limbs[i];
            const double gap=play::segment_gap(a,b,there(l.a),there(l.b),u,v),r=l.ra+(l.rb-l.ra)*v;
            if (gap>=r || !take(u-std::sqrt(r*r-gap*gap)/len,Struck::Flesh,way*(-1/len))) continue;
            best.body=q.key;
            best.limb=int32_t(i);
            // The trunk of the body holds what it lives by. Head and neck are in front, legs thin and low.
            const auto off=there(l.mid-form.centre);
            const double ahead=-std::sin(q.yaw)*off.x-std::cos(q.yaw)*off.z,size=l.reach*std::max(l.ra,l.rb);
            best.vital=size>=most*.98?1.15:ahead>form.reach*.42?1.6:size<most*.4 && off.y<0?.45:1;
        }
    }
    return best;
}

// The bow in hand, the arrows in the air and those lying about. True when it uses the mouse this tick.
bool Expedition::archery(unsigned& press,unsigned down,Game& game) {
    auto& q=archer;
    auto& ch=game.character();
    q.was=q.now;
    q.raisedWas=q.raised;
    q.handWas=q.hand;
    if (q.strikes.size()>64) q.strikes.clear();  // the animals take them every few ticks, when there are any
    archerHint.clear();
    if (!q.begun) {  // what was in the air when the game was left is gone
        q.begun=true;
        const auto aloft=session->state().aloft;
        for (const auto& [id,n]:aloft) for (int64_t i=0;i<n;++i) session->lose_arrow(id);
    }
    const auto* bow=play::find_bow(selection.held);
    const bool hands=bow && !book && !mapOpen && !selection.open && !view.job.request && !view.shoulder && !view.rope.tied &&
        !build && !campMode && !status.collapsed && !fauna.mounted && !swimming && !noclip && !landAdmin && ch.posture()<1.2f;
    const double speed=ch.horizontal_speed();
    const auto& pack=session->state().pack;
    play::BowInput in;
    in.held=hands;
    in.pull=down&play::kUse;
    in.ease=down&easeKey;
    in.tired=status.energy.value<status.energy.max/12;
    if (bow) {
        play::ItemId next=bow->arrows.front();
        for (auto id:bow->arrows) if (play::count_of(pack,id)>0) { next=id; break; }
        const auto left=play::count_of(pack,next);
        const auto turn=play::step_bow(q.now,*bow,next,left,in,speed);
        q.spread=play::bow_spread(q.now,*bow,in.tired,speed);
        if (turn.start) q.sound=now;
        if (turn.cost && !turn.loose) session->exert(turn.cost);
        if (turn.empty) notify("No arrows    /    C   Craft some, or go and pick yours up");
        if (turn.loose) shoot(game,*bow,next,turn);
        if (hands) {
            if (q.now.phase==play::BowPhase::Draw || q.now.phase==play::BowPhase::Hold) archerHint="Release   Shoot    /    RMB   Let it down";
            else if (q.now.nocked()) archerHint="Hold LMB   Draw the bow";
            else if (!left) archerHint="No arrows left";
        }
    } else q.now={};
    const bool up=q.now.phase==play::BowPhase::Draw || q.now.phase==play::BowPhase::Hold ||
        (q.now.phase==play::BowPhase::Loose && q.now.ticks<14);
    q.raised+=std::clamp((up?1.f:0.f)-q.raised,-1.f/22,1.f/13);
    q.hand+=std::clamp((q.now.phase!=play::BowPhase::Idle?1.f:0.f)-q.hand,-1.f/16,1.f/9);
    // Drawn, the archer looks along the arrow: first person until the bow is down again, then the view it had. Shots
    // in quick succession stay in first person.
    if (up && !q.keepView) {
        if (!q.sighting) q.thirdBefore=!firstPerson;
        q.sighting=true;
        firstPerson=true;
    } else if (q.sighting && (q.raised<=0 || q.keepView)) {
        q.sighting=false;
        if (q.thirdBefore) firstPerson=false;
    }

    const play::ArrowWorld world{[this](const forge::DVec3& a,const forge::DVec3& b){return arrowMeets(a,b);}};
    std::vector<std::pair<play::Flight,play::Landing>> ends;
    for (auto& f:q.flights) {
        play::Landing out;
        const bool done=play::fly(f,world,{},weatherSeed^(f.id*0x9E3779B97F4A7C15ull),out);
        if (out.hit.what!=Struck::Nothing) {
            q.struckTick=now,q.struck=out.hit.what,q.struckAt=out.hit.at;
            q.strikes.push_back(out.hit.at);
        }
        if (done) ends.push_back({f,out});
    }
    std::erase_if(q.flights,[](const auto& f){return f.done;});
    for (const auto& [f,out]:ends) land(f,out);
    tendArrows(press,game,hands);
    return hands;
}

void Expedition::shoot(Game& game,const play::BowDef& bow,play::ItemId arrow,const play::BowTurn& turn) {
    auto& q=archer;
    auto& ch=game.character();
    const auto& rig=game.camera_rig();
    const auto* kind=play::find_arrow(arrow);
    if (!kind) return;
    const double worn=session->worn(bow.id);
    bool broke=false;
    if (!session->loose(bow.id,arrow,turn.draw,0,&broke)) { notify("Could not save that shot"); return; }
    const double yaw=rig.yaw(),pitch=rig.pitch();
    const forge::DVec3 look{-std::sin(yaw)*std::cos(pitch),std::sin(pitch),-std::cos(yaw)*std::cos(pitch)};
    const forge::DVec3 side{std::cos(yaw),0,-std::sin(yaw)};
    const auto eye=there(ch.position())+forge::DVec3{0,ch.eye_height(),0};
    // The arrow leaves beside the face and goes to whatever the middle of the view rests on. How far it drops on
    // the way is for the archer to judge.
    const auto from=eye+side*.05+forge::DVec3{0,-.09,0};
    auto lens=there(rig.position());
    lens=lens+look*std::max(0.,forge::dot(eye-lens,look)+.4);
    auto aim=lens+look*160.;
    for (int i=0;i<40;++i) {
        const auto a=lens+look*(i*4.),b=lens+look*(i*4.+4);
        if (const auto hit=arrowMeets(a,b);hit.what!=Struck::Nothing) { aim=hit.at; break; }
    }
    auto way=aim-from;
    if (forge::length(way)<2 || forge::dot(way,look)<=0) way=look;
    play::Flight f;
    f.id=++q.serial+(uint64_t(now)<<20);
    f.item=arrow;
    f.p=f.was=f.from=from;
    f.v=play::scatter(way,turn.spread_deg,weatherSeed^f.id)*play::arrow_speed(bow,*kind,turn.draw,worn);
    q.flights.push_back(f);
    q.loosed=now;
    q.looseDraw=turn.draw;
    ++q.shots;
    refreshPack();
    if (broke) notify("The bow broke");
}

void Expedition::land(const play::Flight& f,const play::Landing& out) {
    auto& q=archer;
    q.last={{"what",play::struck_name(out.hit.what)},{"speed",out.speed},{"depth",out.depth},{"broke",out.broke},
            {"metres",forge::length(f.p-f.from)},{"ticks",f.ticks},{"at",{f.p.x,f.p.y,f.p.z}},{"body",out.hit.body},{"vital",out.hit.vital}};
    if (out.broke || out.hit.what==Struck::Nothing || out.hit.what==Struck::Water) {
        session->lose_arrow(f.item);
        if (out.broke && forge::length(f.p-f.from)<40) notify("The arrow broke on stone");
        return;
    }
    if (out.hit.what!=Struck::Flesh) {
        if (!session->lodge(f.item,f.p,out.way)) session->lose_arrow(f.item);
        return;
    }
    const auto& all=fauna.animals();
    const auto it=std::find_if(all.begin(),all.end(),[&](const auto& a){return a.key==out.hit.body;});
    const int hurt=play::arrow_damage(*play::find_arrow(f.item),out.speed,out.hit.vital);
    q.last["hurt"]=hurt;
    if (it==all.end() || !hurt || !fauna.shot(*session,out.hit.body,hurt,now,f.from)) {
        if (!session->lodge(f.item,{f.p.x,groundY(f.p.x,f.p.z)+.006,f.p.z},{out.way.x,0,out.way.z+1e-6})) session->lose_arrow(f.item);
        return;
    }
    ++q.hits;
    q.hitTick=now;
    Archer::Stuck s;
    s.item=f.item;
    s.body=out.hit.body;
    s.limb=out.hit.limb;
    if (const auto body=living.find(s.body);body!=living.end() && s.limb>=0 && size_t(s.limb)<body->second.limbs.size()) {
        const auto& l=body->second.limbs[size_t(s.limb)];
        const auto third=cross(l.side,l.along);
        const auto p=Vec3(here(f.p)-l.mid),w=Vec3(here(out.way));
        s.at={dot(p,l.side),dot(p,l.along),dot(p,third)};
        s.way={dot(w,l.side),dot(w,l.along),dot(w,third)};
    }
    q.stuck.push_back(s);
    if (session->state().dead.contains(s.body)) notify(format("%s down at %.0f m    /    E   Gather meat and arrow",play::species(it->kind).name,forge::length(f.p-f.from)));
}

// Arrows in animals and in the world around: what held them may be gone, and they can be taken back.
void Expedition::tendArrows(unsigned& press,Game& game,bool archer_) {
    auto& q=archer;
    const auto& state=session->state();
    if (now%20==0) std::erase_if(q.stuck,[&](const Archer::Stuck& s) {
        if (const auto dead=state.dead.find(s.body);dead!=state.dead.end()) {  // it lies on its side with the arrow upward
            const double turn=double(forge::hash01(s.body^uint64_t(s.limb+7))*6.28);
            const auto at=metres(dead->second.at);
            const double high=std::max(.07,play::species(dead->second.kind).rules.radius*.45);
            if (!session->lodge(s.item,at+forge::DVec3{0,high,0},{std::sin(turn)*.45,-.86,std::cos(turn)*.45})) session->lose_arrow(s.item);
            return true;
        }
        for (const auto& a:fauna.animals()) if (a.key==s.body && a.health) return false;
        session->lose_arrow(s.item);  // it ran off with it
        return true;
    });
    const auto eye=there(game.camera_rig().position());
    const double yaw=game.camera_rig().yaw(),pitch=game.camera_rig().pitch();
    const forge::DVec3 look{-std::sin(yaw)*std::cos(pitch),std::sin(pitch),-std::cos(yaw)*std::cos(pitch)};
    const auto middle=there(feet)+forge::DVec3{0,.9,0};
    uint32_t near=0,loose=0;
    double best=.80;
    for (const auto& [id,s]:state.shafts) {
        const auto p=metres(s.at);
        const double d=forge::length(p-middle);
        if (d<2.4) {
            const auto to=p-eye;
            const double in=forge::dot(to,look)/std::max(1e-6,forge::length(to));
            if (in>best || (d<1.1 && !near)) best=std::max(in,best),near=id;
        }
        if (d>15 || loose || (now+id)%40 || !terrain.ready(p.x,p.z,1)) continue;
        // Something has to hold it. Whatever that was: solid things are asked as a whole, never one by one.
        if (p.y<=terrain.ground(p.x,p.z)+.05) continue;
        forge::DVec3 way;
        if (terrain.push_out(p,p,.06,way)) continue;
        bool held=false;
        for (const auto& [_,c]:state.dead) held|=!c.taken && forge::length(metres(c.at)-p)<1.5;
        if (!held) loose=id;
    }
    if (loose) {
        const auto& s=state.shafts.at(loose);
        const auto p=metres(s.at);
        forge::DVec3 flat{double(s.dx),0,double(s.dz)};
        if (forge::length(flat)<1) flat={1,0,0};
        session->drop_shaft(loose,{p.x,terrain.ground(p.x,p.z)+.006,p.z},flat);
    }
    q.near=near;
    if (!near || book || mapOpen || selection.open || view.job.request || view.shoulder || view.rope.tied || build || campMode ||
        status.collapsed || fauna.mounted || (!archer_ && focus)) return;
    archerHint="E   Take arrow"+std::string(archerHint.empty()?"":"    /    ")+archerHint;
    if (!(press&play::kInteract)) return;
    press&=~play::kInteract;
    const auto kind=state.shafts.at(near).item;
    if (session->gather(near)) { refreshPack(); notify(format("Arrow taken    /    %d",int(count(kind)))); }
    else notify("Your pack is full");
}

TripJson Expedition::archerReport() const {
    const auto& q=archer;
    auto out=TripJson{{"eyes",firstPerson},{"sighting",q.sighting},{"phase",int(q.now.phase)},{"draw",q.now.draw},{"raised",q.raised},{"spread",q.spread},{"shots",q.shots},{"hits",q.hits},
        {"air",q.flights.size()},{"stuck",q.stuck.size()},{"near",q.near},{"last",q.last},{"hint",archerHint},
        {"bow",count(item::Bow)},{"arrows",count(item::Arrow)},{"worn",session->worn(item::Bow)}};
    out["shafts"]=TripJson::array();
    for (const auto& [id,s]:session->state().shafts) out["shafts"].push_back({id,s.item,s.at.x,s.at.y,s.at.z,s.dx,s.dy,s.dz});
    // What an arrow could meet nearby: posed or not, and where its body is.
    out["targets"]=TripJson::array();
    const double clock=double(now)/60.;
    for (const auto& a:fauna.animals()) {
        if (!a.health || session->state().companions.contains(a.key) || play::flat_length(a.p-forge::DVec3{feet.x,feet.y,feet.z})>40) continue;
        const auto body=living.find(a.key);
        const bool posed=body!=living.end() && std::abs(body->second.clock-clock)<=.4;
        const auto c=posed?there(body->second.centre):a.p;
        out["targets"].push_back({{"kind",play::species(a.kind).id},{"key",a.key},{"at",{a.p.x,a.p.y,a.p.z}},{"posed",posed},
            {"limbs",posed?body->second.limbs.size():0},{"centre",{c.x,c.y,c.z}},{"reach",posed?body->second.reach:0.}});
    }
    return out;
}

// For checks: turn the view onto something an arrow can be sent at, with the drop allowed for.
bool Expedition::sightBow(Game& game,forge::DVec3 target) {
    auto& rig=game.camera_rig();
    const auto* bow=play::find_bow(selection.held);
    if (!bow) return false;
    const auto eye=there(game.character().position())+forge::DVec3{0,game.character().eye_height()-.09,0};
    const auto d=target-eye;
    const double flat=std::hypot(d.x,d.z),v=play::arrow_speed(*bow,*play::find_arrow(bow->arrows.front()),1),t=flat/(v*.97);
    rig.set_yaw(float(std::atan2(-d.x,-d.z)));
    rig.set_pitch(float(std::atan2(d.y+4.905*t*t,flat)));
    return true;
}

// Where bow, hands and arrow are this frame, in the space of a figure that stands at the origin and faces -Z.
// Whoever animates the archer can replace all of it: BowHold says what the hands are to reach, and `clip` and
// `progress` which movement this is and how far it has come.
Expedition::BowHold Expedition::bowHold(float alpha) const {
    const auto& q=archer;
    BowHold h;
    h.bow=play::find_bow(selection.held);
    if (!h.bow) return h;
    h.raised=ease(q.raisedWas+(q.raised-q.raisedWas)*alpha);
    h.hand=ease(q.handWas+(q.hand-q.handWas)*alpha);
    h.draw=float(q.was.draw+(q.now.draw-q.was.draw)*double(alpha));
    h.back=play::string_back(*h.bow,h.draw);
    const float since=(float(now-q.loosed)+alpha)/60;
    if (since<.7f) h.back+=-.026*std::max(.3,q.looseDraw)*std::exp(-since*8.5f)*std::cos(since*2*kPi*13);
    const float ticks=float(q.now.ticks)+alpha;
    using P=play::BowPhase;
    switch (q.now.phase) {
        case P::Nock: h.clip=h.bow->nock_clip; h.progress=std::clamp(ticks/h.bow->nock_ticks,0.f,1.f); break;
        case P::Draw: case P::Lower: h.clip=h.bow->draw_clip; h.progress=h.draw; break;
        case P::Hold: h.clip=h.bow->aim_clip; h.progress=1; break;
        case P::Loose: h.clip=h.bow->loose_clip; h.progress=std::clamp(ticks/16,0.f,1.f); break;
        default: h.clip=h.bow->hold_clip; break;
    }
    h.arrow=q.now.nocked() || (q.now.phase==P::Nock && h.progress>.46f);
    h.shake=float(q.now.strain);
    h.nocking=q.now.phase==P::Nock;
    return h;
}

void Expedition::drawBow(Renderer& r,const BowHold& h,const Mat4& at,bool shadow) {
    bowArt->bow(r,*h.bow,h.back,h.frame*at,shadow);
    if (h.arrow) bowArt->arrow(r,h.shaft*at,shadow);
}

// The two cameras sample the same gesture. Its contact targets are in
// figure or eye space respectively. BowHold owns all prop animation.
Mat4 Expedition::archerGesture(BowHold& h,Vec3 hip,Vec3 relaxed) const {
    const auto up=h.frame.transform_dir({0,1,0});
    const auto way=h.frame.transform_dir({0,0,-1});
    const Vec3 rest{0,float(h.bow->rest.y),float(h.back)};
    h.grip=h.frame.transform_point({});
    h.string=h.frame.transform_point(rest);
    h.shaft=facing_to(rest,{float(h.bow->rest.x),0,-rest.z},{0,1,0})*h.frame;
    float take=0;
    auto hand=h.string;
    if(h.nocking) {
        take=1-ease((h.progress-.46f)/.50f);
        const float lift=std::sin(kPi*take);
        hand=lerp(hand,hip,take)+Vec3{.135f,.155f,-.06f}*lift;
        if(h.arrow && take>0) {
            auto dir=lerp(h.shaft.transform_dir({0,0,-1}),Vec3{.16f,-.96f,-.23f},take);
            h.shaft=facing_to(hand,dir,up);
        }
    }
    if(archer.now.phase==play::BowPhase::Loose) {
        auto recover=ease(h.progress);
        hand=h.frame.transform_point({0,rest.y,float(h.bow->draw_m)})+
            Vec3{.075f,-.03f,.09f}*std::sin(kPi*recover);
        hand=lerp(hand,relaxed,recover);
    }
    h.reach=lerp(relaxed,hand,h.hand);
    auto forward=normalize(lerp(Vec3{.05f,-.96f,-.31f},way,h.hand*(1-take)));
    return facing_to(h.reach,forward,up);
}

void Expedition::poseArcher(std::vector<Mat4>& pose,const Vec3* bind,BowHold& h,float look,float time,
                            const PalmRig& palms,float speed,float crouch) const {
    const float up=h.raised, walk=std::clamp(speed/1.6f,0.f,1.f);
    const float plant=up*(1-walk)*(1-.64f*crouch);
    const float turn=up*(.50f+.49f*h.draw);
    auto pivot=[](Vec3 p,Quat q) { return Mat4::translation(-p)*Mat4::trs(p,q,1); };
    auto hip=pose[0].transform_point(bind[0]);
    // Open the stance only as the gait settles. Keep the original foot heights.
    for(int j:{11,14}) {
        float side=j==11?-1.f:1.f;
        Vec3 step=Vec3{.071f,0,.113f}*(side*plant);
        pose[j]=pose[j]*Mat4::translation(step*.22f);
        pose[j+1]=pose[j+1]*Mat4::translation(step*.74f);
        auto ankle=pose[j+2].transform_point(bind[j+2]);
        pose[j+2]=pose[j+2]*pivot(ankle,Quat::yaw(-side*.29f*plant))*Mat4::translation(step);
    }
    pose[0]=pose[0]*pivot(hip,Quat::yaw(-.38f*turn));
    const float tilt=look*up;
    auto spine=pivot(hip,Quat::yaw(-turn));
    auto chest=pivot(pose[2].transform_point(bind[2]),about({1,0,0},.56f*tilt));
    for(int j=1;j<=10;++j)
        pose[j]=pose[j]*(j==1?pivot(hip,Quat::yaw(-.66f*turn)):spine*chest);
    auto neck=pose[3].transform_point(bind[3]);
    for(int j:{3,4}) pose[j]=pose[j]*pivot(neck,Quat::yaw(.91f*turn)*about({1,0,0},.38f*tilt));
    const float breath=.004f*std::sin(time*1.7f)+h.shake*.009f*std::sin(time*31.f);
    const Vec3 low=hip+Vec3{-.231f+.08f*h.hand,.063f+breath,-.383f+.035f*walk*std::sin(time*8)};
    auto direction=normalize(lerp(Vec3{-.32f+.53f*h.hand,-.31f,-.9f},Vec3{0,std::sin(look),-std::cos(look)},up));
    const auto shoulder=pose[5].transform_point(bind[5]);
    // At full draw the string hand rests at the jaw by the corner of the mouth, the arrow just under the eye.
    auto high=neck+Vec3{.016f,.095f+breath,-.092f}+direction*(.50f+.20f*h.draw);
    auto contact=lerp(low,high,up);
    if(length(contact-shoulder)>.613f) contact=shoulder+normalize(contact-shoulder)*.613f;
    auto vertical=Vec3{0,std::cos(tilt),std::sin(tilt)};
    h.frame=facing_to(contact,direction,about(direction,.39f-.31f*up).rotate(vertical));
    auto freeHand=hip+Vec3{.325f,-.017f,-.135f+.06f*walk*std::sin(time*8)};
    auto right=archerGesture(h,pose[2].transform_point({.184f,1.62f,.183f}),freeHand);
    palms.reach(pose,bind,true,h.frame,{-.62f,-.87f,.25f});
    // Drawn, the string hand is in front of its shoulder, so a pole straight back lies nearly along the arm and the
    // elbow flips up or down with a few centimetres of anchor. Out to the side it stays level behind the arrow.
    palms.reach(pose,bind,false,right,lerp(Vec3{.69f,-.76f,.39f},Vec3{.85f,-.25f,.45f},up));
}

void Expedition::drawArcherView(Renderer& r,FieldGlove& glove,float yaw,float pitch,float speed,float time,float alpha) {
    auto h=bowHold(alpha);
    if(!h.bow) return;
    const float up=h.raised;
    const float sway=.004f*std::sin(time*2)+.012f*std::min(1.f,speed)*std::sin(time*9)*(1-.65f*up)
                     +h.shake*.006f*std::sin(time*31);
    const auto view=Mat4::trs({},Quat::yaw(yaw)*about({1,0,0},pitch),.43f);
    const auto high=normalize(Vec3{-.075f,.085f,-.66f});
    auto way=normalize(lerp(Vec3{.34f,-.16f,-.92f},high,up));
    auto grip=lerp(Vec3{-.285f,-.37f,-.56f},Vec3{.115f,-.185f,.05f}+high*float(h.bow->draw_m),up);
    grip.y+=sway;
    h.frame=facing_to(grip,way,about(way,-.42f+.58f*up).rotate({0,1,0}));
    const auto right=archerGesture(h,{.38f,-.58f,-.24f},{.44f,-.73f,-.20f});
    drawBow(r,h,view,false);
    glove.draw(r,h.frame*view,true,view.transform_point(lerp(Vec3{-.46f,-.56f,-.02f},Vec3{-.42f,-.40f,-.10f},up)),true);
    if(h.hand>.01f) glove.draw(r,right*view,true,view.transform_point(lerp(Vec3{.56f,-.60f,.18f},Vec3{.60f,-.30f,.46f},up)));
}

// Those in the air, those in animals and those at rest.
void Expedition::drawArrows(Renderer& r,const Camera& cam,float alpha) {
    if (!bowArt || !bowArt->ready()) return;
    auto one=[&](const play::ArrowDef* def,DVec3 point,Vec3 way) {
        if (!def) return;
        const Vec3 p(point-cam.position);
        if (length(p)>110 || !cam.frustum.sphere_visible(p,.9f)) return;
        way=normalize(way);
        bowArt->arrow(r,facing_to(p-way*float(def->length_m),way,{0,1,0}),true);
    };
    for (const auto& f:archer.flights)
        one(play::find_arrow(f.item),here(forge::play::lerp3(f.was,f.p,alpha)),{float(f.v.x),float(f.v.y),float(f.v.z)});
    for (const auto& s:archer.stuck) {
        const auto body=living.find(s.body);
        if (body==living.end() || s.limb<0 || size_t(s.limb)>=body->second.limbs.size()) continue;
        const auto& l=body->second.limbs[size_t(s.limb)];
        const auto third=cross(l.side,l.along);
        one(play::find_arrow(s.item),l.mid+DVec3(l.side*s.at.x+l.along*s.at.y+third*s.at.z),l.side*s.way.x+l.along*s.way.y+third*s.way.z);
    }
    for (const auto& [id,s]:session->state().shafts) one(play::find_arrow(s.item),here(metres(s.at)),{float(s.dx),float(s.dy),float(s.dz)});
}
} // namespace bm
