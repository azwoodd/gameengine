#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include "forge/gameplay/LandingCabin.hpp"
#include <algorithm>

namespace bm {
namespace play=forge::play;
using play::Do;
using play::Order;
using play::Shape;
using play::Deny;
using play::Where;
using play::TargetKind;
using play::Grip;

// Where a rope goes round, at 5 cm steps and right at the end when it is close to one. A view carried past
// the piece still ties it: the spot slides back to the first place the hands can get to.
int Expedition::ropeSpot(const play::Log& l,double along) const {
    auto a=metres(l.a),b=metres(l.b);
    for (const auto& [i,m]:session->moving()) if (i==l.id) a=m.a,b=m.b;
    const forge::DVec3 body{feet.x,feet.y+1,feet.z};
    const double reach=session->rules().reach_m+.2;
    double near;
    play::point_gap(body,a,b,near);
    const double step=.05/std::max(.05,length(b-a));
    while (std::abs(along-near)>step && length(a+(b-a)*along-body)>reach) along+=along<near?step:-step;
    const int len=l.timber.length_mm;
    int mm=int(std::lround(along*len/50))*50;
    for (int end:{0,len}) if (std::abs(mm-end)<250 && length((end?b:a)-body)<=reach) mm=end;
    return std::clamp(mm,0,len);
}

// Where the player looks on the piece, or its nearer end when the view is elsewhere.
Order Expedition::tieAt(const play::Log& l,bool bundle) const {
    Order o{Do::Tie};
    o.target=l.id;
    auto p=forge::DVec3{feet.x,feet.y+1,feet.z};
    o.tip=length(metres(l.b)-p)<length(metres(l.a)-p);
    const double u=aimAlong(l);
    o.along[0]=u<0?(o.tip?l.timber.length_mm:0):ropeSpot(l,u);
    o.count=bundle?session->rules().bundle_limit:1;
    o.mm[0]=2300;
    return o;
}

Order Expedition::putDown(uint32_t id) const {
    Order o{Do::PutDown};
    o.target=id;
    o.at=fireSite();
    auto across=Quat::yaw(facing).rotate({1,0,0});
    o.dir={across.x,0,across.z};
    return o;
}

Order Expedition::dragEnd(const play::Log& l) const {
    Order o{Do::Drag};
    o.target=l.id;
    o.force=true;
    const forge::DVec3 p{feet.x,feet.y+.5,feet.z};
    o.tip=length(metres(l.b)-p)<length(metres(l.a)-p);
    return o;
}

// Where the player looks on a piece, 0 butt to 1 tip. Below zero when the view is not on it.
double Expedition::aimAlong(const play::Log& l) const {
    if (gaze.x==0 && gaze.y==0 && gaze.z==0) return -1;
    const forge::DVec3 from{eye.x,eye.y,eye.z},to=from+forge::DVec3{gaze.x,gaze.y,gaze.z}*14.;
    double along,u;
    const double gap=play::segment_gap(from,to,metres(l.a),metres(l.b),along,u);
    const double radius=std::max(l.timber.a_mm,l.timber.b_mm)*.0005;
    return gap<radius+.15 ? u : -1;
}

double Expedition::aimRank(const forge::DVec3& from,const forge::DVec3& to,const forge::DVec3& a,const forge::DVec3& b,double wide,double& along) {
    double u;
    if (play::segment_gap(from,to,a,b,u,along)>=wide) return -1;
    // Pieces sawn from one stem lie end to end. The one really hit beats a near miss.
    const auto seen=from+(to-from)*u,line=b-a;
    const double size=length(line);
    const double past=size>0?std::abs(dot(seen-(a+b)*.5,line)/size)-size*.5:0;
    return u*9.+(past>0?4.+past*8.:0.);
}

// Blocks and torches fixed up by hand. Aim at one in reach: F takes it down, or takes back the line of a
// load tied off there. Holding a block or a torch, aim at a tree, a fixed beam or a log on the ground: F fixes it.
uint32_t Expedition::aimFixture() const {
    if (gaze.x==0 && gaze.y==0 && gaze.z==0) return 0;
    // From the camera, which in third person is a few metres behind: only what is in the player's reach counts.
    const forge::DVec3 from{eye.x,eye.y,eye.z},to=from+forge::DVec3{gaze.x,gaze.y,gaze.z}*9.;
    const forge::DVec3 chest{feet.x,feet.y+1.35,feet.z};
    uint32_t found=0;
    double best=1e9;
    for (const auto& [id,f]:session->state().fixtures) {
        // A torch on the opposite face can be within the aim tolerance.
        // Use the player's side, even when the chase camera is outside.
        if (f.on.on==play::HitchOn::Camp) {
            const auto host=session->state().camps.find(uint32_t(f.on.id));
            const auto plate=play::metres(f.on.at);
            if (host==session->state().camps.end() ||
                forge::dot(chest-plate,play::wall_normal(host->second.plan,plate))<0) continue;
        }
        forge::DVec3 at;
        if (f.item==play::item::Torch) {
            const auto t=fixedTorch(f);
            if (!t) continue;
            const auto mid=t->plate+(t->head-t->plate)*.5;
            at={mid.x,mid.y,mid.z};
        } else if (const auto p=session->fixture_point(f)) at=*p;
        else continue;
        if (length(at-chest)>session->rules().reach_m+1.) continue;
        double u;
        const double gap=play::point_gap(at,from,to,u);
        if (gap>.26) continue;
        if (gap+u*.2<best) best=gap+u*.2,found=id;
    }
    return found;
}

std::optional<forge::play::HitchKnot> Expedition::mountAim() const {
    if (gaze.x==0 && gaze.y==0 && gaze.z==0) return {};
    const forge::DVec3 from{eye.x,eye.y,eye.z},to=from+forge::DVec3{gaze.x,gaze.y,gaze.z}*9.;
    const forge::DVec3 chest{feet.x,feet.y+1.35,feet.z};
    std::optional<play::HitchKnot> found;
    double first=1e9;
    auto offer=[&](play::HitchOn on,uint64_t id,forge::DVec3 a,forge::DVec3 b,double radius) {
        double u,v;
        if (play::segment_gap(from,to,a,b,u,v)>radius+.06 || u>=first) return;
        if (length(play::lerp3(a,b,v)-chest)>session->rules().reach_m+radius+.3) return;  // past the camera, in reach
        first=u;
        found=play::HitchKnot{on,id,int32_t(std::lround(v*length(b-a)*1000)),play::spot(from+(to-from)*u)};
    };
    for (const auto& t:terrain.trunks(feet.x,feet.z,4.))
        offer(play::HitchOn::Tree,t.key,t.foot,t.foot+forge::DVec3{0,std::min(t.height,6.),0},t.radius_at(1.5));
    const auto& s=session->state();
    for (const auto& [id,m]:s.members) if (!s.unsecured.contains(id))
        offer(play::HitchOn::Member,id,play::metres(m.a),play::metres(m.b),play::half_thickness(m.timber));
    for (const auto& [id,l]:s.logs) if (l.where==Where::Ground)
        offer(play::HitchOn::Log,id,play::metres(l.a),play::metres(l.b),l.timber.a_mm*.0005);
    // The wall of a cabin, nearer than any of those: the point just off its face (Aaron, 16 December).
    RayHit hit;
    const Vec3 ray{float(to.x-from.x),float(to.y-from.y),float(to.z-from.z)};
    const bool struck=physics.raycast(DVec3{from.x,from.y,from.z},ray,hit,false);
    if (struck && hit.user==treeTag && std::abs(hit.normal.y)<.55) {
        // Use the front of the tapered bark collider, not the point of
        // closest approach to its centre line. Store the contact in the knot.
        const forge::DVec3 face{hit.point.x,hit.point.y,hit.point.z};
        if (length(face-chest)<=session->rules().reach_m+.3) {
            for (const auto& tree:terrain.trunks(feet.x,feet.z,4.)) {
                const auto body=trunks.find(tree.key);
                if (body==trunks.end() || body->second!=hit.body) continue;
                const double h=face.y-tree.foot.y;
                if (h<.05 || h>std::min(tree.height,6.)) continue;
                if (!found || hit.distance/9.<first || (found->on==play::HitchOn::Tree && found->id==tree.key))
                    return play::HitchKnot{play::HitchOn::Tree,tree.key,int32_t(std::lround(h*1000)),play::spot(face)};
            }
        }
    }
    if (struck && (hit.user>>48)==0x4341 && hit.distance/9.<first) {
        const forge::DVec3 p{hit.point.x+hit.normal.x*.03,hit.point.y+hit.normal.y*.03,hit.point.z+hit.normal.z*.03};
        if (length(p-chest)<=session->rules().reach_m+.3 && std::abs(hit.normal.y)<.5)
            for (const auto& [id,c]:s.camps)
                if (c.plan.kind==play::CampKind::Cabin && c.stage>=2 && play::in_camp(c.plan,p,.3)) {
                    // Seat the plate on the crown of the nearest 132 mm radius
                    // wall log (250 mm course spacing), on either side of the wall.
                    const auto base=play::metres(c.plan.at);
                    const auto normal=play::wall_normal(c.plan,p);
                    const double projection=forge::dot(p-base,normal);
                    const double plane=projection<0?-1.5:1.5;
                    auto face=p+normal*(plane+.132-projection);
                    const double course=std::clamp(std::round((p.y-base.y-cabinSill-.125)/.25),0.,8.);
                    face.y=base.y+cabinSill+.125+.25*course;
                    found=play::HitchKnot{play::HitchOn::Camp,id,0,play::spot(face)};
                    break;
                }
    }
    return found;
}

Expedition::FireAim Expedition::fireAim() const {
    using play::BurnOn;
    const forge::DVec3 from{eye.x,eye.y,eye.z},way{gaze.x,gaze.y,gaze.z};
    FireAim out;
    double best=1e9;
    if (const auto k=mountAim(); k && k->on!=play::HitchOn::Camp) {  // a cabin wall: found by the camp scan below
        out.at=play::metres(k->at);
        best=length(out.at-from);
        out.on=k->on==play::HitchOn::Tree?BurnOn::Tree:k->on==play::HitchOn::Member?BurnOn::Member:BurnOn::Log;
        out.what=k->id;
    }
    const bool looking=way.x!=0 || way.y!=0 || way.z!=0;
    if (looking) for (double d=.3;d<std::min(best,3.4);d+=.1) {  // a tent or cabin in the way first
        const auto p=from+way*d;
        for (const auto& [id,c]:session->state().camps) {
            const double base=play::metres(c.plan.at).y;
            if (id!=play::kLandingCabin && c.stage && play::in_camp(c.plan,p) && p.y>base-.2 && p.y<base+2.6) return {BurnOn::Camp,id,p};
        }
    }
    if (best<1e9) return out;
    if (looking) for (double d=.3;d<3.4;d+=.1) {
        const auto p=from+way*d;
        const double y=terrain.ground(p.x,p.z);
        if (p.y<=y+.05) return {BurnOn::Ground,0,{p.x,y,p.z}};
    }
    const auto f=Quat::yaw(facing).rotate({0,0,-.9f});
    const double x=feet.x+f.x,z=feet.z+f.z;
    return {BurnOn::Ground,0,{x,terrain.ground(x,z),z}};
}

bool Expedition::fixtureKeys(unsigned& press) {
    const auto& s=session->state();
    const bool f=press&takeKit;
    const auto held=selection.held;
    if (blockLine && now-blockTaken>30) blockLine=0;
    if (const auto id=aimFixture()) {
        const auto fx=s.fixtures.at(id);
        const bool torch=fx.item==play::item::Torch;
        if (!torch && fx.line) {
            timberHint="F   Take the line in hand    /    the load stays up until you lower it";
            if (f) {
                press&=~takeKit;
                if (session->take_line(id)) blockLine=id,blockTaken=now,notify("Line in hand    /    LMB   Lift   C   Lower");
                else notify("Out of reach");
            }
            return true;
        }
        if (torch && fx.lit && held==play::item::Torch && torchLit<0 && count(play::item::Torch)) {
            timberHint="F   Light your torch from it    /    E   Take it down";
            if (f) press&=~takeKit,torchLit=now,notify("Torch lit");
            if (!(press&play::kInteract)) return true;
        } else timberHint=torch?(fx.lit?"F   Take the torch down    /    it burns on while it is fixed up":"F   Take the torch down"):"F   Take the block down";
        if (f || (press&play::kInteract)) {
            press&=~(takeKit|play::kInteract);
            if (!session->unmount(id)) notify("Out of reach");
            else if (torch && fx.lit && held==play::item::Torch) torchLit=now,notify("Torch taken down, still alight");
            else notify(torch?"Torch taken down":"Block taken down");
        }
        return true;
    }
    if ((held!=play::item::Block && held!=play::item::Torch) || !count(held)) return false;
    const auto knot=mountAim();
    if (held==play::item::Torch && torchLit>=0 && !knot) {
        const auto aim=fireAim();
        const auto problem=session->ignite_problem(aim.on,aim.what,aim.at);
        timberHint=!problem.empty()?problem:aim.on==play::BurnOn::Camp?"LMB   Set it alight":"LMB   Set the ground alight";
        return false;
    }
    if (!knot) return false;
    const bool torch=held==play::item::Torch;
    const auto problem=session->mount_problem(held,*knot);
    if (!problem.empty()) {
        timberHint=problem;
        return false;
    }
    if (knot->on==play::HitchOn::Camp) timberHint="F   Fix the torch to this wall";
    else timberHint=torch?(torchLit>=0?"F   Fix the torch here    /    LMB   Set it alight":"F   Fix the torch here"):
                      "F   Fix the block here    /    then run a tied rope through it";
    if (f) {
        press&=~takeKit;
        const bool lit=torch && torchLit>=0;
        if (session->mount(held,*knot,lit)) {
            if (torch) torchLit=-1;
            notify(torch?(lit?"Torch fixed up    /    it burns on there":"Torch fixed up    /    light it from a lit torch"):
                         "Block fixed up    /    tie a load, then F at the block");
        } else notify("Could not fix it there");
    }
    if (torch && torchLit>=0 && (press&play::kUse)) {  // a lit torch held to it: LMB sets it alight, F fixes it there
        press&=~play::kUse;
        const auto aim=fireAim();
        torchDip=now;
        torchDipLow=aim.at.y<feet.y+.6;
        const auto problem=session->ignite_problem(aim.on,aim.what,aim.at);
        if (!problem.empty()) notify(problem);
        else if (session->ignite(aim.on,aim.what,aim.at)) notify("It has caught");
    }
    return true;
}

// The loose piece in view, leaving out one, and where on it. Zero when the view is on none.
uint32_t Expedition::aimPiece(uint32_t but,double& along) const {
    if (gaze.x==0 && gaze.y==0 && gaze.z==0) return 0;
    const forge::DVec3 from{eye.x,eye.y,eye.z},to=from+forge::DVec3{gaze.x,gaze.y,gaze.z}*9.;
    const auto moving=session->moving();
    uint32_t found=0;
    double first=1e9;
    for (const auto& [id,l]:session->state().logs) if (id!=but && l.where==Where::Ground) {
        auto a=metres(l.a),b=metres(l.b);
        for (const auto& [i,m]:moving) if (i==id) a=m.a,b=m.b;
        if (length((a+b)*.5-from)>length(b-a)*.5+9) continue;
        double v;
        const double rank=aimRank(from,to,a,b,l.timber.a_mm*.0005+.08,v);
        if (rank>=0 && rank<first) first=rank,found=id,along=v;
    }
    return found;
}

uint32_t Expedition::aimLashing() const {
    const forge::DVec3 from{eye.x,eye.y,eye.z},to=from+forge::DVec3{gaze.x,gaze.y,gaze.z}*5.;
    uint32_t found=0;
    if (session->state().lashings.empty()) return 0;
    double first=1e9;
    double along=0;
    const auto piece=aimPiece(0,along);
    for (const auto& l:session->lashings()) {
        double u,v;
        const double gap=play::segment_gap(from,to,l.a,l.b,u,v);
        const bool attached=piece && (piece==l.piece_a || piece==l.piece_b);
        if (gap>.36 && !attached) continue;
        if (gap>.36 && (u>.99 && gap>4.)) continue;
        Order test{Do::Unlash};
        test.target=l.id;
        const double rank=(session->preview(test).ok()?0.:100.)+(gap>.36?5.:0.)+gap+u*.15;
        if (rank<first) first=rank,found=l.id;
    }
    return found;
}

bool Expedition::timberKeys(unsigned& press,unsigned down,Game& game) {
    using play::kBuild; using play::kUse; using play::kCraft; using play::kRotate; using play::kInteract;
    namespace item=play::item;
    const auto& s=session->state();
    const auto& r=session->rules();
    const auto tool=selection.held;
    const bool axe=tool==Axe || tool==item::StoneAxe;
    const bool primary=press&kUse, secondary=press&kCraft, rotate=press&kRotate;
    const bool interact=press&kInteract;
    const bool log=focus && focus->kind==TargetKind::Log && s.logs.contains(uint32_t(focus->id));
    const bool member=focus && focus->kind==TargetKind::Member;
    auto act=[&](Do what,uint32_t id) -> Order& {
        auto& cmd=orders.emplace_back(Order{what});
        cmd.target=id;
        return cmd;
    };
    auto strike=[&](const Order& cut) {  // and again for as long as the button is held
        stroke=cut;
        strokeTool=tool;
        strikeNext=false;
    };
    haulBrace=false;
    stackGhost.id=layGhost.id=0;
    if (!view.shoulder) freeLay=false;
    layBlocked=false;
    knotId=joinId=0;
    timberHint.clear();
    if (book || mapOpen || status.collapsed) return true;
    if (!view.rope.tied && fixtureKeys(press)) return true;
    if (view.rope.tied) {
        build=false;
        haulBrace=down&kUse;
        if (interact || rotate) act(Do::Untie,0),blockLine=0;
        press&=~(kInteract|kBuild|kCraft|kRotate|kUse);
        auto& rope=view.rope;
        if (!rope.hand && !view.job.request && !interact && !rotate) {
            // Through a block fixed up earlier: LMB hauls, C pays out, F ties the load off there.
            if (blockLine) {
                const auto f=s.fixtures.find(blockLine);
                const auto at=f!=s.fixtures.end()?session->fixture_point(f->second):std::nullopt;
                if (!at || f->second.line || play::flat_length(*at-forge::DVec3{feet.x,feet.y,feet.z})>5.5) blockLine=0;
                else {
                    windHoist=(down&kUse)?1:(down&kCraft)?-1:0;
                    haulBrace=windHoist!=0;
                    if (press&takeKit) {
                        press&=~takeKit;
                        if (session->belay()) blockLine=0,windHoist=0,notify("Tied off at the block    /    F at the block   Take the line");
                        else notify("Lift it with LMB first, then tie it off");
                    }
                    timberHint=format("Block   %.0f / %.0f kg   LMB   Lift   C   Lower   F   Tie off   E   Release",
                                      rope.mass_kg,session->hoist_limit_kg(f->second));
                    return true;
                }
            }
            if (!pulley) if (const auto id=aimFixture(); id && s.fixtures.at(id).item==item::Block && !s.fixtures.at(id).line) {
                const double limit=session->hoist_limit_kg(s.fixtures.at(id));
                if (press&takeKit) {
                    press&=~takeKit;
                    if (rope.mass_kg>limit) notify(format("This block holds %.0f kg here",limit));
                    else blockLine=id,blockTaken=now,notify("Line through the block    /    LMB   Lift");
                } else timberHint=format("F   Run the line through the block    /    %.0f of %.0f kg",rope.mass_kg,limit);
                return true;
            }
            // A line tied to a load can be redirected over a raised timber,
            // including the demo cabin's deck beam. E releases it as usual.
            uint32_t candidate=0;
            forge::DVec3 anchor{};
            const forge::DVec3 eyeAt{eye.x,eye.y,eye.z},end=eyeAt+forge::DVec3{gaze.x,gaze.y,gaze.z}*6.;
            double best=1e6;
            auto offer=[&](uint32_t id,forge::DVec3 a,forge::DVec3 b,double radius) {
                double along;
                const double rank=aimRank(eyeAt,end,a,b,radius+.21,along);
                if (rank<0 || rank>=best) return;
                const auto point=play::lerp3(a,b,along)-forge::DVec3{0,radius+.12,0};
                if (point.y-feet.y<1.18 || length(point-eyeAt)>4.5 || rope.path.empty() ||
                    length(point-rope.path.back())>8.7) return;
                candidate=id; best=rank; anchor=point;
            };
            if (!pulley) {
                for (const auto& [id,m]:s.members) {
                    const auto a=metres(m.a),b=metres(m.b);
                    if (std::abs(a.y-b.y)<.45*length(b-a)) offer(id,a,b,play::half_thickness(m.timber));
                }
                if (auto it=s.camps.find(play::kLandingCabin);it!=s.camps.end()) {
                    const auto p=metres(it->second.plan.at);
                    offer(it->first,p+forge::DVec3{-1.08,1.987,-3.03},p+forge::DVec3{1.08,1.987,-3.03},.07);
                }
            }
            if (candidate && (press&takeKit)) {
                press&=~takeKit;
                if (rope.mass_kg<=play::kHoistLimitKg) {pulley=candidate;blockAt=anchor;}
                else notify("Hoist limit   /   30,000 kg including lashings");
            }
            if (pulley) {
                if ((!s.members.contains(pulley) && !s.camps.contains(pulley)) ||
                    length(blockAt-forge::DVec3{feet.x,feet.y,feet.z})>5.5 || rope.mass_kg>play::kHoistLimitKg) {
                    pulley=0; act(Do::Untie,0); return true;
                }
                windHoist=(down&kUse)?1:(down&kCraft)?-1:0;
                haulBrace=windHoist!=0;
                timberHint=format("Hoist   %.0f / 30000 kg   LMB   Lift   C   Lower   E   Release",rope.mass_kg);
                return true;
            }
            if (candidate) {
                timberHint=format("F   Rig hoist over beam    /    %.0f kg    E   Untie",rope.mass_kg);
                return true;
            }
        }
        if (secondary && tool==item::Rope && !view.job.request) {
            if (auto knot=aimLashing()) {
                const auto& tie=s.lashings.at(knot);
                if (tie.a==rope.log || tie.b==rope.log) {
                    double u=0;
                    auto other=aimPiece(rope.log,u);
                    if (!other) {
                        act(Do::Unlash,knot);
                        return true;
                    }
                }
            }
        }
        if (rope.hand) {
            timberHint=format("%.0f kg, %.0f kg in hand    %s    E   Let go",rope.mass_kg,rope.lift_kg,
                rope.caught?"Caught - change angle":rope.lift_kg>r.hand.lift_kg?"Heaving   /   Back up slowly":"Walk to drag it");
            return true;
        }
        timberHint=format("%d pc   %.0f kg    /    %s    /    E   Untie",int(rope.load.size()),rope.mass_kg,
            rope.caught?"Snagged - change angle":view.pace<.001 && haulBrace?"Stuck - change angle or trim":rope.slack_m>.02?"Walk away to take up slack":haulBrace?"Heaving":"Hold LMB to heave");
        double along=0;
        const auto other=rope.stack>1 || haulBrace || view.job.request?0:aimPiece(rope.log,along);
        if (!other) return true;
        // The rope runs from the first piece to the one in view. C makes it fast there.
        Order lash{Do::Lash};
        lash.target=rope.log;
        lash.other=other;
        lash.along[0]=int(std::lround(rope.at*s.logs.at(rope.log).timber.length_mm));
        lash.along[1]=ropeSpot(s.logs.at(other),along);
        const auto pre=session->preview(lash);
        if (pre.deny==Deny::TooFar && !secondary) return true;
        if (pre.deny!=Deny::TooFar) joinId=other,joinMm=lash.along[1];
        if (pre.ok()) timberHint=format("C   Lash the two together  (%lld cord)    /    E   Untie",(long long)-pre.items.at(0).count);
        else timberHint=pre.text;
        if (secondary) {
            if (pre.ok()) orders.push_back(lash);
            else notify(pre.text);
        }
        return true;
    }
    if (view.job.request) {
        if (firstPerson && tool==Saw && view.job.strokes && strokeTool==Saw && !approach.manual) {
            auto& rig=game.camera_rig();
            auto to=workAt-feet;
            auto yaw=float(std::atan2(-to.x,-to.z))+.40f;
            rig.set_yaw(rig.yaw()+std::clamp(wrap_angle(yaw-rig.yaw()),-.032f,.032f));
        }
        // A click during a stroke asks for one more after it.
        if (view.job.strokes && primary) strikeNext=true;
        if (!(down&kUse) && !strikeNext && !benchFeed) cutting=false;
        if (buildPiece) buildAsked=now;
        if ((view.job.what==Do::Place || view.job.what==Do::Remove) && now-lastWork>=32) lastWork=now;
        press&=~kInteract;
        return true;
    }
    if (approach.until && !approach.tree) {
        const auto found=s.logs.find(uint32_t(stroke.target));
        if (!(down&kUse) || tool!=strokeTool || now>=approach.until || !game.character().grounded() ||
            found==s.logs.end() || found->second.where!=Where::Ground) {
            if (now>=approach.until) notify("Path blocked  /  Move closer to the cut");
            approach.until=0;
            return true;
        }
        timberHint="Hold LMB   Step into cutting position    /    Release to stop";
        if (firstPerson) {
            auto& rig=game.camera_rig();
            auto to=approach.mark-feet;
            const float yaw=float(std::atan2(-to.x,-to.z))+(tool==Saw?.38f:0.f);
            const float pitch=float(std::atan2(to.y-game.character().eye_height(),std::hypot(to.x,to.z)));
            rig.set_yaw(rig.yaw()+std::clamp(wrap_angle(yaw-rig.yaw()),-.058f,.058f));
            rig.set_pitch(rig.pitch()+std::clamp(pitch-rig.pitch(),-.045f,.045f));
        }
        if (std::hypot(approach.goal.x-feet.x,approach.goal.z-feet.z)>.085 ||
            game.character().horizontal_speed()>.32f) return true;
        approach.until=0;
        const auto& piece=found->second;
        const auto a=metres(piece.a), b=metres(piece.b);
        double u;
        play::point_gap({feet.x,feet.y+1,feet.z},a,b,u);
        if (stroke.what==Do::Saw) u=double(stroke.mm[0])/piece.timber.length_mm;
        const auto mark=a+(b-a)*u;
        const DVec3 at{mark.x,mark.y,mark.z};
        const auto delta=at-feet;
        if (std::hypot(delta.x,delta.z)>1.12) { notify("Move beside the mark"); return true; }
        orders.push_back(stroke);
        return true;
    }
    if (cutting) {  // the last stroke landed and the cut is not through
        // At the saw bench one F runs the cut through, while the sawyer stays by it.
        const auto feeder=benchFeed && stroke.site.id?s.camps.find(stroke.site.id):s.camps.end();
        const bool fed=feeder!=s.camps.end() && std::hypot(metres(feeder->second.plan.at).x-feet.x,metres(feeder->second.plan.at).z-feet.z)<=3.3;
        if (((down&kUse) || strikeNext || fed) && strokeTool==tool && !build &&
            (stroke.what==Do::Sever?s.members.contains(uint32_t(stroke.target)):s.logs.contains(uint32_t(stroke.target)))) {
            orders.push_back(stroke);
            strikeNext=false;
            press&=~(kInteract|kCraft|kRotate);
            return true;
        }
        cutting=strikeNext=benchFeed=false;
    }
    uint32_t id=log?uint32_t(focus->id):0;
    const uint32_t knot=tool==item::Rope && !build?aimLashing():0;
    const bool undo=knot && session->preview([&]{Order o{Do::Unlash};o.target=knot;return o;}()).ok();
    if (knot && secondary) {
        Order undoTie{Do::Unlash};
        undoTie.target=knot;
        auto check=session->preview(undoTie);
        if (check.ok()) orders.push_back(undoTie);
        else notify(check.text);
        press&=~kCraft;
        return true;
    }
    if (build && !s.logs.contains(uint32_t(placement.target))) build=false;
    const auto on=tool==Hammer && !build && !view.shoulder?faceAt(r.frame.reach_m):Onto{};
    const bool entering=!build && primary && tool==Hammer && ((!member && !on.id) || view.shoulder);
    const bool lifted=buildPiece && view.shoulder==buildPiece;
    if (lifted || now-buildAsked>5) buildPiece=0;
    const bool starting=(press&kBuild) || entering || lifted;
    if (starting) {
        if (build) {build=false;return true;}
        auto piece=view.shoulder?view.shoulder:id;
        if (!piece) for (auto& [i,l]:s.logs) if (l.where==Where::Pack) {piece=i;break;}
        if (!piece) {notify("Stand by a log or carry a piece to build");return true;}
        // One too heavy to shoulder but light enough to lift by one end is walked up and set as a post where it lies.
        const auto grip=s.logs.at(piece).where==Where::Ground?session->handle(s.logs.at(piece)).grip:play::Grip::Carry;
        const bool raising=s.logs.at(piece).where==Where::Ground && grip==play::Grip::Drag;
        if (s.logs.at(piece).where==Where::Ground && grip==play::Grip::Rope) {
            notify("Too heavy to raise by hand    /    Cut it shorter");
            return true;
        }
        if (s.logs.at(piece).where==Where::Ground && !raising) {
            act(Do::Shoulder,piece);
            buildPiece=piece;
            buildAsked=now;
            return true;
        }
        cutting=false;
        placement=Order{Do::Place};
        placement.target=piece;
        if (count(Hammer) && count(item::Nail)>=2) placement.item=item::Nail;
        build=true;
        fixedFrame=freeLay=fineFrame=facePinned=false;
        faceFrom={};
        faceLay.reset();
        frameSnap=true;
        railStart=railEnd=0;
        turn=(int(std::round(game.camera_rig().yaw()*180/kPi))+360)%360;
        frameLift=frameRoll=frameTilt=0;
        placement.force=true;
        messageUntil=0;
        if (raising) {
            horizontal=false;
            notify("Raise it upright    /    Set its butt in the ground as a post");
        }
    }
    if (build) {
        press&=~kInteract;
        const auto& stock=s.logs.at(uint32_t(placement.target)).timber;
        const bool board=stock.shape==Shape::Sawn;
        // Looking at standing timber lays the piece on it. The foot of an upright still picks that post for a rail.
        faceInteract=interact;
        bool foot=false;
        if ((press&Drink) && !faceFrom.id && !facePinned) if (const auto seen=faceAt(r.frame.reach_m);seen.id) {
            const auto a=metres(s.members.at(seen.id).a),b=metres(s.members.at(seen.id).b);
            foot=a.x==b.x && a.z==b.z && b.y>a.y && seen.at.p.y<terrain.ground(a.x,a.z)+.45;
        }
        if (!starting && !railStart && !fixedFrame && !foot && faceKeys(press,stock)) return true;
        faceLay.reset();
        if (press&Drink) { // J selects a pair of vertical posts at the ground cursor.
            press&=~Drink;
            if (railEnd) {railStart=railEnd=0; frameLift=0;}
            else {
                const auto cursor=fireSite();
                double best=1.15;
                uint32_t pick=0;
                for (const auto& [key,m]:s.members) {
                    const auto a=metres(m.a),b=metres(m.b);
                    const double gap=play::flat_length(a-cursor);
                    if (gap<best && b.y>a.y && a.x==b.x && a.z==b.z)
                        best=gap,pick=key;
                }
                if (!pick || pick==railStart) notify("Point at the foot of a different upright");
                else if (!railStart) {
                    railStart=pick;
                    frameLift=95;
                    if (board) frameRoll=90;
                    railSlide=0;
                    horizontal=true;
                } else if (s.members.contains(railStart)) {
                    railEnd=pick;
                    const auto a=metres(s.members.at(railStart).a), d=metres(s.members.at(railEnd).a)-a;
                    railSide=(feet.z-a.z)*d.x-(feet.x-a.x)*d.z<0?-1:1;
                }
            }
        }
        // Release a span in place. A player can now tweak the free pose
        // without the board jumping back to a post head.
        if (railEnd && (press&Cycle)) {
            placementAnchor=placement.at;
            turn=(int(std::round(std::atan2(-placement.dir.x,-placement.dir.z)*180/forge::kPi))+360)%360;
            frameLift=std::clamp(int(std::round((placement.at.y-terrain.ground(placement.at.x,placement.at.z))*100)),0,370);
            fixedFrame=true;
            frameSnap=false;
            frameTilt=0;
            railStart=railEnd=0;
            press&=~Cycle;
        }
        if (railStart && (!s.members.contains(railStart) || (railEnd && !s.members.contains(railEnd)) ||
                          rotate || (press&Cycle))) {
            railStart=railEnd=0;
            frameLift=0;
            press&=~Cycle;
        }
        if (interact && !railStart) fixedFrame=!fixedFrame;
        if (press&Cycle) frameSnap=!frameSnap;
        if (press&Track) fineFrame=!fineFrame;
        press&=~(Track|Cycle);
        const int degrees=fineFrame?1:3;
        if (rotate) {
            horizontal=!horizontal;
            frameTilt=frameLift=0;
            if (board) frameRoll=horizontal?90:0;
        }
        if (board && (starting || (rotate && horizontal)) && frameSnap && !railStart) {
            // Prefer the near face of the bay under the cursor. Rank actual
            // spans, so walking along a fence picks the local pair.
            const auto cursor=fireSite();
            const forge::DVec3 eye{feet.x,feet.y,feet.z};
            std::vector<const play::Member*> posts;
            for (auto& [_,m]:s.members) {
                auto a=metres(m.a),b=metres(m.b);
                if (a.x==b.x && a.z==b.z && b.y>a.y && play::flat_length(a-eye)<r.frame.reach_m)
                    posts.push_back(&m);
            }
            double best=1.45;
            for (auto first:posts) for (auto second:posts) {
                if (first->id>=second->id) continue;
                auto a=metres(first->a),b=metres(second->a);
                const double span=play::flat_length(b-a);
                if (span<.15 || span+.05>stock.length_mm*.001) continue;
                a.y=b.y=cursor.y;
                double along;
                double score=play::point_gap(cursor,a,b,along)+.12*span;
                if (score>=best) continue;
                best=score;
                railStart=first->id;
                railEnd=second->id;
                railSide=(eye.z-a.z)*(b.x-a.x)-(eye.x-a.x)*(b.z-a.z)<0?-1:1;
            }
            if (railEnd) {
                horizontal=true;
                frameRoll=90;
                railSlide=0;
                const auto& first=s.members.at(railStart);
                const auto& second=s.members.at(railEnd);
                auto a=metres(first.a),b=metres(second.a);
                const auto base=terrain.ground(a.x,a.z);
                const double top=std::min(metres(first.b).y,metres(second.b).y);
                const double height=stock.a_mm*.001;
                // Start just below the top, then offer the next clear course.
                frameLift=std::clamp(int(std::floor(100*(top-base-height*.5-.02))),5,350);
                int next=frameLift;
                for (auto& [id,m]:s.members) {
                    if (id==railStart || id==railEnd) continue;
                    auto p=metres(m.a),q=metres(m.b);
                    if (std::abs(p.y-q.y)>.03) continue;
                    a.y=b.y=p.y;
                    double u;
                    if (play::point_gap(a,p,q,u)>.3 || play::point_gap(b,p,q,u)>.3) continue;
                    next=std::min(next,int(std::floor(100*(p.y-base-height*.5-m.timber.a_mm*.0005-.02))));
                }
                if (next>=5) frameLift=next;
            } else if (horizontal) {
                frameRoll=90;
                turn=(int(std::round(game.camera_rig().yaw()*180/kPi))+270)%360;
                frameLift=95;
            }
        }
        if (press&takeKit) {
            if (placement.item==item::Nail) placement.item=item::Cord;
            else if (placement.item==item::Cord) placement.item=0;
            else placement.item=item::Nail;
        }
        frameLift=std::clamp(frameLift+(fineFrame?1:5)*(int(bool(press&(1u<<25)))-int(bool(press&(1u<<26)))),0,370);
        if (railStart) railSlide=std::clamp(railSlide+scroll*(fineFrame?1:5),-600,600);
        else if (tiltWheel) frameTilt=std::clamp(frameTilt+scroll*degrees,-81,81);
        else if (horizontal) turn=(turn+degrees*scroll+3600)%360;
        else frameRoll=(frameRoll+degrees*scroll+3600)%360;
        if (secondary) frameRoll=(frameRoll+15)%360;
        const auto dir=Quat::yaw(turn*kPi/180).rotate({0,0,-1});
        const double angle=(horizontal?frameTilt:90-frameTilt)*forge::kPi/180;
        const double run=!horizontal && !frameTilt?0.:std::cos(angle);
        placement.dir={dir.x*run,std::sin(angle),dir.z*run};
        placement.mm[0]=frameRoll;
        const bool snap=!railStart && frameSnap && !frameLift;
        placement.mm[1]=snap?0:1;
        placement.mm[2]=!placement.item;
        if (!fixedFrame) {
            if (horizontal) {
                placementAnchor=fireSite();
                if (board && !railStart) placementAnchor=placementAnchor-placement.dir*(stock.length_mm*.0005);
            }
            else {
                // Keep the foot of the post out past the avatar, on the camera's
                // sight line even when the character is facing another way.
                const auto& camera=game.camera_rig();
                const float reach=std::clamp(1.55f/std::tan(std::clamp(-camera.pitch(),.1f,1.3f)),1.85f,2.85f);
                const auto ahead=Quat::yaw(camera.yaw()).rotate({firstPerson?0.f:CameraProfile{}.shoulder,0,-reach});
                placementAnchor=play::on_ground(terrain,feet.x+ahead.x,feet.z+ahead.z);
            }
        }
        if (press&(leftKey|rightKey|upKey|downKey)) fixedFrame=true;
        nudge(press,placementAnchor,game.camera_rig().yaw(),fineFrame?.01f:.10f);
        placement.at=placementAnchor;
        placement.at.y=terrain.ground(placement.at.x,placement.at.z);
        placement.at.y+=frameLift*.01;
        if (horizontal && snap) {
            double best=.65;
            for (auto& [_,m]:s.members) for (auto q:{metres(m.a),metres(m.b)}) {
                double dist=play::flat_length(q-placement.at);
                if (q.y>=placement.at.y && dist<=best) best=dist,placement.at=q;
            }
        }
        std::string railError;
        if (railStart) {
            const auto& first=s.members.at(railStart);
            const auto a=metres(first.a);
            placement.at={a.x,terrain.ground(a.x,a.z)+frameLift*.01,a.z};
            if (!railEnd) railError="J   Choose second post    /    X   Cancel span";
            else {
                const auto& second=s.members.at(railEnd);
                const auto b=metres(second.a);
                const double span=play::flat_length(b-a);
                if (span<.1) railError="Posts too close";
                else {
                    const forge::DVec3 axis{(b.x-a.x)/span,0,(b.z-a.z)/span};
                    const forge::DVec3 side{-axis.z*railSide,0,axis.x*railSide};
                    auto face=[&](const play::Member& post) {
                        if (post.timber.shape!=Shape::Sawn) return half_thickness(post.timber);
                        const double angle=(s.twists.contains(post.id)?s.twists.at(post.id):0)*forge::kPi/180;
                        return .0005*(post.timber.a_mm*std::abs(side.x*std::cos(angle)-side.z*std::sin(angle))+
                                      post.timber.b_mm*std::abs(side.x*std::sin(angle)+side.z*std::cos(angle)));
                    };
                    const double roll=frameRoll*forge::kPi/180;
                    const double thick=board?.0005*(stock.a_mm*std::abs(std::cos(roll))+stock.b_mm*std::abs(std::sin(roll))):half_thickness(stock);
                    const auto nearPoint=placement.at+side*(thick+face(first));
                    const auto farPoint=placement.at+axis*span+side*(thick+face(second));
                    const double spare=(stock.length_mm*.001-length(farPoint-nearPoint))*.5;
                    placement.dir=normalize(farPoint-nearPoint);
                    placement.at=nearPoint-placement.dir*(spare+railSlide*.01);
                    if (spare<.025) railError="Rail too short   /   Leave 25 mm past each post";
                    else if (spare-std::abs(railSlide)*.01<.025) railError="Wheel   Slide rail back over both posts";
                    else if (placement.at.y>std::min(metres(first.b).y,metres(second.b).y) ||
                             placement.at.y<std::max(terrain.ground(a.x,a.z),terrain.ground(b.x,b.z))+.05)
                        railError="PgUp/Dn   Choose a height on both posts";
                }
            }
        }
        placement.posts[0]=railStart;
        placement.posts[1]=railEnd;
        ghostWood=session->preview_place(uint32_t(placement.target),placement.at,placement.dir,true,snap);
        if (railEnd) ghostWood.cord=2*r.frame.cord_per_joint;
        auto pre=session->preview(placement);
        // Field validates both supports for preview and again at commit.
        blocked=railError.empty()?pre.text:railError;
        const bool nails=placement.item==item::Nail;
        timberHint=blocked.empty() && !horizontal && !ghostWood.cord ? "LMB   Plant post in ground" :
            blocked.empty()?format("LMB   Set %s   /   %d %s",horizontal?"beam":"post",
            nails?2*ghostWood.cord/std::max(1,r.frame.cord_per_joint):ghostWood.cord,nails?"nails":"cord"):blocked;
        if (pre.ok() && (ghostWood.provisional || placement.mm[2]))
            timberHint="LMB   Brace 60 s   /   Then F at each post with hammer or rope";
        if (pre.ok()) timberHint+=format("    /    %.2f m    %s",s.logs.at(uint32_t(placement.target)).timber.length_mm*.001,railEnd?"Two posts":fixedFrame?"Pinned":"Following");
        if (!railError.empty()) timberHint=railError;
        if (railError.empty() && primary && !entering && !(press&kBuild) && pre.ok()) {
            orders.push_back(placement);
            lastWork=now;
            build=false;
        }
        return true;
    }
    if (view.shoulder) {
        auto downOrder=putDown(view.shoulder);
        double u=0;
        const bool adjust=scroll || secondary || (press&(leftKey|rightKey|upKey|downKey));
        if (!freeLay && (rotate || adjust)) {
            // The preview stays put when the player walks around to inspect it.
            placementAnchor=downOrder.at;
            layYaw=facing;
            layTurn=0;
            freeLay=true;
        } else if (rotate) freeLay=false;
        if (freeLay) {
            layTurn=((layTurn+scroll+int(secondary))%120+120)%120;
            nudge(press,placementAnchor,game.camera_rig().yaw());
            auto axis=Quat::yaw(layYaw+layTurn*kPi/60).rotate({1,0,0});
            downOrder.force=true;
            downOrder.dir={axis.x,0,axis.z};
            downOrder.at=play::on_ground(terrain,placementAnchor.x,placementAnchor.z);
        }
        const auto base=freeLay?0:aimPiece(view.shoulder,u);
        if (base) {
            const auto& below=s.logs.at(base);
            const auto a=metres(below.a), b=metres(below.b), at=a+(b-a)*u;
            const forge::DVec3 chest{feet.x,feet.y+1,feet.z};
            if (length(at-chest)<r.reach_m+.6 && !below.branches_cm3) {
                // Place on the near side of the pile or in a hollow seen from above.
                auto stack=downOrder;
                stack.other=base;
                const forge::DVec3 ray{gaze.x,gaze.y,gaze.z};
                auto across=ray-(b-a)*(dot(ray,b-a)/std::max(.001,dot(b-a,b-a)));
                if (length(across)>.001) across=normalize(across);
                stack.at=at-across*(.06+below.timber.a_mm*.0005);
                if (session->preview_down(stack,stackGhost)) downOrder=stack;
            }
        }
        const bool clear=stackGhost.id || session->preview_down(downOrder,layGhost);
        if (interact && clear) orders.push_back(downOrder);
        press&=~kInteract;
        timberHint=format("%.0f kg%s    E   %s    B   Build",log_g(s.logs.at(view.shoulder),r)*.001,
                          view.strain>.7?"  (heavy)":"",stackGhost.id?"Stack here":freeLay?"Place loose":"Put down");
        if (!clear) {
            timberHint=session->preview(downOrder).text;
            // Keep a red guide at the rejected position so the next nudge is predictable.
            layBlocked=true;
            layGhost=s.logs.at(view.shoulder);
            const auto half=downOrder.dir*(layGhost.timber.length_mm*.0005);
            const auto mid=downOrder.at+forge::DVec3{0,layGhost.timber.a_mm*.0005,0};
            layGhost.a=play::spot(mid-half);
            layGhost.b=play::spot(mid+half);
        }
        return true;
    }
    // The chisel can reach a stump even when loose timber is the nearest
    // E target. An explicitly selected joint still takes precedence.
    if (tool==Chisel && !interact && !(member && (targetId==focus->id || lookedAt==focus->id))) {
        const auto at=groundSpot();
        Order flush{Do::Flush};
        double best=.48;
        for (const auto& stump:terrain.stumps(feet.x,feet.z,r.reach_m+1)) {
            if (sim.state_of(stump.key)==play::TreeState::Falling || s.flushed.contains(stump.key)) continue;
            const double gap=std::hypot(at.x-stump.foot.x,at.z-stump.foot.z)-stump.radius;
            if (gap<best) best=gap,flush.target=stump.key;
        }
        if (flush.target) {
            const auto check=session->preview(flush);
            timberHint=check.ok()?"LMB   Cut stump flush":check.text;
            if (primary && game.character().grounded()) orders.push_back(flush),lastWork=now;
            return true;
        }
        if (!member && primary) notify("Face a stump or frame joint");
    }
    if (on.id && nailKeys(press,down,on)) return true;
    if (member && !groundTool()) {
        press&=~kInteract;
        const auto idFix=uint32_t(focus->id);
        const bool loose=s.unsecured.contains(idFix);
        const bool driven=tool==Hammer && std::any_of(s.nails.begin(),s.nails.end(),
            [idFix](const auto& entry){return uint32_t(entry.first)==idFix;});
        const auto joints=s.fastened.contains(idFix)?s.fastened.at(idFix).size():0;
        if ((tool==Hammer || tool==item::Rope) && (driven || loose || joints)) {
            Order fix{Do::Secure};
            fix.target=focus->id;
            fix.item=tool==Hammer?item::Nail:item::Cord;
            const auto& rail=s.members.at(idFix);
            const forge::DVec3 from{eye.x,eye.y,eye.z},ray{gaze.x,gaze.y,gaze.z};
            double u;
            if (length(ray)>.9 && aimRank(from,from+ray*9.,metres(rail.a),metres(rail.b),
                    rail.timber.a_mm*.0005+.05,u)>=0)
                fix.along[0]=int(std::lround(u*rail.timber.length_mm));
            if (driven) {
                auto pull=fix;
                pull.what=Do::PullNail;
                const auto nail=session->preview(pull);
                if (nail.support && s.nails.contains((uint64_t(nail.support)<<32)|idFix) &&
                    s.nails.at((uint64_t(nail.support)<<32)|idFix).hits==6) {
                    jointRail=idFix;
                    jointPost=pull.other=nail.support;
                    timberHint=nail.ok()?"C   Pull seated nail    /    Release joint":nail.text;
                    if (secondary) {
                        if (nail.ok()) orders.push_back(pull);
                        else notify(nail.text);
                        press&=~kCraft;
                    }
                    return true;
                }
            }
            const auto check=session->preview(fix);
            auto drive=fix;
            drive.what=Do::Drive;
            const auto tap=tool==Hammer?session->preview(drive):check;
            if ((check.ok() || tap.ok()) && check.support) {
                jointRail=idFix;
                jointPost=fix.other=check.support;
            }
            const auto progress=s.nails.find((uint64_t(check.support)<<32)|idFix);
            const int hits=progress==s.nails.end()?0:progress->second.hits;
            const auto left=loose?std::max<int64_t>(0,s.unsecured.at(idFix)-session->tick()):0;
            timberHint=loose?format("%lld s   /   ",(long long)((left+59)/60)):
                joints==1?"One joint fixed    /    ":format("%d joints fixed    /    ",int(joints));
            if (tool==Hammer && (tap.ok() || hits)) {
                timberHint+=tap.ok()?format("LMB   Nail %d/2   Hit %d/3",hits/3+1,hits%3+1):tap.text;
                if (hits) timberHint+="    C   Pull nail";
                else if (check.ok()) timberHint+="    F   Quick fix (2)";
            } else timberHint+=check.ok()?(tool==Hammer?"F   Secure with 2 nails":"F   Secure with 2 cord"):check.text;
            if (tool==Hammer && secondary && hits) {
                drive.what=Do::PullNail;
                drive.other=check.support;
                orders.push_back(drive);
                press&=~kCraft;
            } else if (tool==Hammer && primary) {
                if (tap.ok()) orders.push_back(drive),lastWork=now;
                else notify(tap.text);
            } else if ((press&takeKit) && check.ok()) orders.push_back(fix);
            return true;
        }
        if (axe && rotate) chopping=!chopping;
        if (tool==Saw || (axe && chopping)) {
            // Across the piece where it is looked at. The wheel moves the cut, and a begun one is taken up again.
            const auto& m=s.members.at(uint32_t(focus->id));
            play::Log piece;
            piece.id=m.id, piece.timber=m.timber, piece.a=m.a, piece.b=m.b;
            const int gone=tool==Saw?r.saw_kerf_mm:r.axe_kerf_mm, most=m.timber.length_mm-gone-r.min_cut_mm;
            if (most<r.min_cut_mm) { cutId=0; timberHint="Too short to cut    /    X   Next"; return true; }
            if (cutId!=m.id) cutId=m.id,cutMm=m.timber.length_mm/2,aimMm=-1,cutChecked=-60;
            cutMode=CutMode::Across;
            const double u=aimAlong(piece);
            if (const int mm=u<0?-1:int(std::lround(u*m.timber.length_mm/50))*50;mm>=0 && std::abs(mm-aimMm)>60) {
                aimMm=cutMm=mm;
                for (const Do kind:{Do::Sever,Do::Hew}) if (const auto* begun=play::mark_on(s,m.id,kind,mm,130)) cutMm=begun->at;
            }
            if (cutRoute) cutMm=cutRoute,cutRoute=0;
            cutMm=std::clamp(cutMm+scroll*50,r.min_cut_mm,most);
            Order o{Do::Sever};
            o.target=m.id;
            o.item=tool;
            o.mm[0]=cutMm;
            if (primary || rotate || scroll || now-cutChecked>=8) {
                cutCheck=session->preview(o);
                cutChecked=now;
                Order whole{Do::Remove};
                whole.target=m.id;
                cutBears=session->preview(whole).deny==Deny::HoldsOthers;
            }
            timberHint=!cutCheck.ok()?cutCheck.text:format("LMB   %s at %.2f m%s%s    /    X   Next",tool==Saw?"Saw through":"Chop through",cutMm*.001,
                cutBears?"    It carries other timber":"",tool==Saw?"":"    R   Take down whole");
            if (primary) {
                if (cutCheck.ok()) orders.push_back(o),strike(o);
                else notify(cutCheck.text);
            }
            return true;
        }
        cutId=0;
        Order remove{Do::Remove};
        remove.target=focus->id;
        bool support=session->preview(remove).deny==Deny::HoldsOthers;
        timberHint=!(axe || tool==Chisel)?"Axe or chisel takes it down    Saw cuts it    X   Next":
            support?"Load bearing    C   Drop this and supported pieces":axe?"LMB   Take down    R   Chop through    /    X   Next":"LMB   Take down    /    X   Next";
        if ((axe || tool==Chisel) && (primary || (support && secondary))) {
            remove.force=secondary;
            orders.push_back(remove);
            lastWork=now;
        }
        return true;
    }
    if (!id) {
        cutId=0;
        if (tool==item::Rope || tool==Hammer) {
            if (primary || !focus) timberHint=tool==Hammer?"B   Build from nearby or carried timber":"Look at a trunk, log or plank to tie it";
            if (undo) timberHint="C   Undo this lashing";
            return true;
        }
        return false;
    }
    press&=~kInteract;
    auto& l=s.logs.at(id);
    auto& t=l.timber;
    auto name=format("%s %.2f m   %.0f kg",focus->name.c_str(),t.length_mm*.001,log_g(l,r)*.001);
    bool plank=t.shape==Shape::Sawn;
    bool packable=t.shape==Shape::QuarterRound && t.length_mm<=r.pack.max_length_mm;
    if (l.where==Where::Hung && tool!=Saw) {
        timberHint="Lodged   /   9 + LMB   Pull butt    2   Saw off a section";
        if ((primary || interact) && tool==item::Rope) act(Do::Pull,id);
        return true;
    }
    if (tool==item::Rope) {
        auto tie=tieAt(l,plank && secondary);
        auto pre=session->preview(tie);
        if (pre.deny!=Deny::TooFar) knotId=id,knotMm=tie.along[0];
        timberHint=pre.ok()?name+(undo?"    LMB   Tie here    C   Undo lashing":plank?"   LMB   Tie one    C   Lash stack":"    LMB   Tie the rope here"):
            pre.deny==Deny::TooFar?"Move closer to tie the rope there":pre.text;
        if (primary || interact || (secondary && plank)) orders.push_back(tie);
        return true;
    }
    if (groundTool() && !interact) return false;  // hoe and rake work on the ground beside it
    if (const auto load=session->lashed_to(id);load.size()>1 && tool!=Saw) {
        double all=0;
        for (auto piece:load) all+=log_g(s.logs.at(piece),r)*.001;
        timberHint=format("%d pieces lashed, %.0f kg    /    9   Rope hauls them, or undoes a lashing",int(load.size()),all);
        if (interact || primary) notify("Undo the lashing first    /    9   Rope, look at it, C");
        return true;
    }
    const auto way=session->handle(l);
    const bool oneEnd=l.where==Where::Ground && t.shape==Shape::Round;
    if (oneEnd && (press&oneEndKey)) {
        orders.push_back(dragEnd(l));
        return true;
    }
    if (interact) {
        if (l.branches_cm3) notify("Clear the branches with an axe, or rope it whole");
        else if (packable) act(Do::PackLog,id);
        else if (way.grip!=Grip::Carry && l.where==Where::Ground) orders.push_back(dragEnd(l));
        else act(Do::Shoulder,id);  // too heavy: the refusal says what to do instead
        return true;
    }
    auto beginCut=[&](const Order& order) {
        if (l.where==Where::Ground && session->preview(order).ok()) {
            const auto start=metres(l.a), end=metres(l.b);
            const DVec3 a{start.x,start.y,start.z}, b{end.x,end.y,end.z};
            auto axis=b-a;
            const double u=order.what==Do::Saw?double(order.mm[0])/t.length_mm:
                std::clamp(dot(feet+DVec3{0,1,0}-a,axis)/std::max(.001,dot(axis,axis)),.009,.991);
            const auto mark=a+axis*u;
            if (std::hypot(mark.x-feet.x,mark.z-feet.z)>1.02) {
                DVec3 side{axis.z,0,-axis.x};
                if (length(side)<.01 || approach.manual || !game.character().grounded()) {
                    notify("Stand beside the cut");
                    return;
                }
                side=normalize(side);
                if (dot(side,feet-mark)<0) side=-side;
                // Beyond the butt, stop on this side of the stump instead of walking through it.
                if (order.what!=Do::Saw && (u<=.009 || u>=.991))
                    side=normalize(DVec3{feet.x-mark.x,0,feet.z-mark.z});
                auto goal=mark+side*std::clamp(.60+t.a_mm*.0005,.68,.96);
                const double travel=std::hypot(goal.x-feet.x,goal.z-feet.z);
                if (travel>3.25) {
                    notify("Move closer to the cut");
                    return;
                }
                strike(order);
                approach.goal=goal;
                approach.mark=mark;
                approach.tree=0;
                approach.until=now+int64_t(55+travel*55);
                return;
            }
        }
        orders.push_back(order);
        strike(order);
    };
    if (l.branches_cm3 && l.where!=Where::Hung) {
        timberHint=name+(axe?"    LMB   Clear branches":"    Axe   Clear branches    9   Rope");
        if (primary && axe) { Order limb{Do::Limb}; limb.target=id; beginCut(limb); }
        return true;
    }
    const bool reach=way.grip==Grip::Carry || session->preview(dragEnd(l)).deny!=Deny::TooFar;
    const char* lift=packable?"    E   Pack":way.grip==Grip::Carry?(oneEnd?"    E   Carry    O   Lift one end":"    E   Carry"):way.grip==Grip::Rope?(reach?"    E   Heave end   /   9   Rope":"    Go to an end to heave"):
        reach?"    E   Drag by one end":"    Go to an end to drag it";
    // Aaron's saw bench (15 December): a finished one with this log alongside saws boards and beams whatever is in
    // hand, other than an axe. The same reach the field checks.
    uint32_t benchId=0;
    if (const auto* fed=l.where==Where::Ground?play::feeding_bench(s,l):nullptr) {
        const auto at=metres(fed->plan.at);
        if (std::hypot(at.x-feet.x,at.z-feet.z)<=3.2) benchId=fed->plan.id;
    }
    bool nearBench=false;  // a finished bench to hand, and this log is not on it yet
    if (!benchId && t.shape==Shape::Round && l.where==Where::Ground)
        for (const auto& [cid,camp]:s.camps)
            if (camp.plan.kind==play::CampKind::Bench && camp.complete() &&
                std::hypot(metres(camp.plan.at).x-feet.x,metres(camp.plan.at).z-feet.z)<=3.2) nearBench=true;
    if (tool!=Saw && !axe && !benchId) {
        timberHint=name+lift+(nearBench?"    Bench   Lift one end onto its bed":"    X   Next");
        return true;
    }
    // What this tool can do to this piece. LMB does it, R changes to the next.
    const int kerf=r.saw_kerf_mm, maxCut=t.length_mm-kerf-r.min_cut_mm;
    std::vector<CutMode> can;
    if (axe) {
        if (t.shape==Shape::Round || t.shape==Shape::HalfRound) can.push_back(CutMode::Halves);
        if (t.length_mm<=r.pack.max_length_mm) can.push_back(CutMode::Billets);
    } else {
        if (maxCut>=r.min_cut_mm && tool==Saw) can.push_back(CutMode::Across);
        if (l.where!=Where::Hung && session->lashed_to(id).size()==1 && !plank && t.length_mm>=r.saw.min_log_mm) can.push_back(CutMode::Boards);
        if (l.where!=Where::Hung && session->lashed_to(id).size()==1 && t.shape==Shape::Round && t.length_mm>=r.saw.min_log_mm) can.push_back(CutMode::Beam);
    }
    if (can.empty()) {
        timberHint=name+lift;
        return true;
    }
    auto& mode=axe?axeMode:sawMode;
    // R steps on from the mode shown, also when the one remembered is not offered here (at the saw bench, crosscut).
    auto it=std::find(can.begin(),can.end(),mode);
    if (it==can.end()) it=can.begin();
    if (rotate) it=std::next(it)==can.end()?can.begin():std::next(it);
    if (rotate) mode=*it;
    cutMode=*it;
    if (cutId!=id) {
        cutId=id;
        cutMm=std::min(2000,(t.length_mm-kerf)/2);
        aimMm=-1;
        cutChecked=-60;
    }
    Order o{};
    o.target=id;
    if (cutMode==CutMode::Across) {
        // The cut follows the eye along the timber. The wheel and C set it exactly,
        // until the player looks somewhere else.
        const double u=aimAlong(l);
        if (const int mm=u<0?-1:int(std::lround(u*t.length_mm/50))*50;mm>=0 && std::abs(mm-aimMm)>60) {
            aimMm=mm;
            cutMm=mm;
            if (const auto* begun=play::mark_on(s,id,Do::Saw,mm,130)) cutMm=begun->at;
        }
        if (secondary) {
            const int sizes[]={300,500,1000,1500,2000,(t.length_mm-kerf)/2};
            int next=0;
            for (int i=0;i<6;++i) if (cutMm==sizes[i]) next=i+1;
            for (int i=0;i<6;++i) {
                const int size=sizes[(next+i)%6];
                if (size<=maxCut && size!=cutMm) {cutMm=size;break;}
            }
        }
        if (cutRoute) cutMm=cutRoute,cutRoute=0;
        cutMm=std::clamp(cutMm+scroll*50,r.min_cut_mm,maxCut);
        o.what=Do::Saw;
        o.item=Saw;
        o.mm[0]=cutMm;
    } else if (cutMode==CutMode::Halves) {
        if (t.shape==Shape::Round) splitTurn=std::clamp(splitTurn+scroll*15,-90,90);
        o.what=Do::Halve;
        o.mm[1]=t.shape==Shape::Round?splitTurn:0;
    } else if (cutMode==CutMode::Billets) o.what=Do::Split;
    else {
        o.what=Do::Mill;
        o.site.id=benchId;
        if (cutMode==CutMode::Beam) {
            // Square the butt end for structural work. The sawyer lays every
            // usable offcut alongside the beam, debiting the same source once.
            // At the bench: as many cabin beams of up to 3 m as the log yields.
            o.mm[0]=benchId?std::min(t.length_mm,3000):t.length_mm;
            o.mm[1]=o.mm[2]=100;
            if (benchId) o.count=0;
        }
    }
    if (primary || rotate || scroll || secondary || now-cutChecked>=8) {
        cutCheck=session->preview(o);
        cutChecked=now;
    }
    auto modeName=[](CutMode m) {
        switch (m) {
        case CutMode::Across: return "Cut across";
        case CutMode::Boards: return "Boards";
        case CutMode::Beam: return "Beam";
        case CutMode::Halves: return "Split";
        default: return "Firewood";
        }
    };
    if (!cutCheck.ok()) timberHint=cutCheck.text;
    else if (cutMode==CutMode::Across) {
        auto piece=[&](int from,int to) {
            play::Timber q=t;
            auto wide=[&](int at) {return plank?t.a_mm:t.a_mm-int(int64_t(t.a_mm-t.b_mm)*at/t.length_mm);};
            q.length_mm=to-from;
            q.a_mm=wide(from);
            if (!plank) q.b_mm=wide(to);
            const double share=double(q.length_mm)*(double(q.a_mm)*q.a_mm+double(q.a_mm)*q.b_mm+double(q.b_mm)*q.b_mm)/
                (double(t.length_mm)*(double(t.a_mm)*t.a_mm+double(t.a_mm)*t.b_mm+double(t.b_mm)*t.b_mm));
            return play::handling(q,log_g(l,r)*.001*(plank?double(q.length_mm)/t.length_mm:share),r.hand,status.energy.value*1./status.energy.max);
        };
        const bool low=cutMm*2<=t.length_mm;
        const auto off=low?piece(0,cutMm):piece(cutMm+kerf,t.length_mm);
        timberHint=format("LMB   Saw off %.2f m  (%.0f kg, %s)    Scroll   Move",(low?cutMm:t.length_mm-cutMm-kerf)*.001,off.mass_kg,
            off.grip==Grip::Carry?"carry":off.grip==Grip::Drag?"drag":"rope");
    } else timberHint=format("LMB   %s",cutMode==CutMode::Boards?(benchId?"Saw boards on the bench":"Saw 22 mm boards"):
            cutMode==CutMode::Beam?(benchId?"Saw 100 x 100 mm cabin beams on the bench":"Saw a 100 x 100 mm beam"):
            cutMode==CutMode::Billets?"Split into firewood":t.shape==Shape::HalfRound?"Split into quarters":"Split along the grain    Scroll   Turn");
    if (can.size()>1) {
        auto next=std::next(it)==can.end()?can.begin():std::next(it);
        timberHint+=format("    R   %s",modeName(*next));
    }
    if (primary) beginCut(o);
    return true;
}
} // namespace bm
