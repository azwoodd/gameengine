#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include <algorithm>

namespace bm {
namespace play=forge::play;
using play::Do;
using play::Order;
using play::Shape;
using play::Deny;
using play::Where;
using play::TargetKind;

Order Expedition::tieAt(const play::Log& l,bool bundle) const {
    Order o{Do::Tie};
    o.target=l.id;
    auto p=forge::DVec3{feet.x,feet.y+1,feet.z};
    o.tip=length(metres(l.b)-p)<length(metres(l.a)-p);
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
    haulBrace=false;
    timberHint.clear();
    if (book || mapOpen || status.collapsed) return true;
    if (view.rope.tied) {
        build=false;
        haulBrace=down&kUse;
        if (interact || rotate) act(Do::Untie,0);
        press&=~(kInteract|kBuild|kCraft|kRotate|kUse);
        auto& rope=view.rope;
        timberHint=format("%d pc   %.0f kg    /    %s    /    E   Untie",int(rope.load.size()),rope.mass_kg,
            rope.caught?"Snagged - change angle":view.pace<.001 && haulBrace?"Stuck - change angle or trim":rope.slack_m>.02?"Walk away to take up slack":haulBrace?"Heaving":"Hold LMB to heave");
        return true;
    }
    if (view.job.request) {
        switch (view.job.what) {
        case Do::Saw: case Do::Limb: case Do::Halve: case Do::Mill: case Do::Split: case Do::Remove: case Do::Place:
            if (now-lastWork>=32) lastWork=now;
            break;
        default: break;
        }
        press&=~kInteract;
        return true;
    }
    uint32_t id=log?uint32_t(focus->id):0;
    if (build && !s.logs.contains(uint32_t(placement.target))) build=false;
    const bool entering=!build && primary && tool==Hammer;
    if ((press&kBuild) || entering) {
        if (build) {build=false;return true;}
        auto piece=view.shoulder?view.shoulder:id;
        if (!piece) for (auto& [i,l]:s.logs) if (l.where==Where::Pack) {piece=i;break;}
        if (!piece) {notify("Stand by a log or carry a piece to build");return true;}
        if (s.logs.at(piece).where==Where::Ground) {
            act(Do::Shoulder,piece);
            return true;
        }
        placement=Order{Do::Place};
        placement.target=piece;
        build=true;
        turn=int(std::round(game.camera_rig().yaw()*12/kPi));
        messageUntil=0;
    }
    if (build) {
        press&=~kInteract;
        if (rotate) horizontal=!horizontal;
        turn=(turn+scroll+(secondary?1:0)+48)%24;
        auto dir=Quat::yaw(turn*kPi/12).rotate({0,0,-1});
        placement.dir=horizontal?forge::DVec3{dir.x,0,dir.z}:forge::DVec3{0,1,0};
        placement.at=fireSite();
        if (horizontal) {
            double best=.65;
            for (auto& [_,m]:s.members) for (auto q:{metres(m.a),metres(m.b)}) {
                double dist=play::flat_length(q-placement.at);
                if (q.y>=placement.at.y && dist<=best) best=dist,placement.at=q;
            }
        }
        ghostWood=session->preview_place(uint32_t(placement.target),placement.at,placement.dir);
        auto pre=session->preview(placement);
        blocked=pre.text;
        timberHint=blocked.empty()?format("LMB   Set %s   /   %d cord",horizontal?"beam":"post",ghostWood.cord):blocked;
        if (primary && !entering && !(press&kBuild) && pre.ok()) {
            orders.push_back(placement);
            lastWork=now;
            build=false;
        }
        return true;
    }
    if (view.shoulder) {
        if (interact) orders.push_back(putDown(view.shoulder));
        press&=~kInteract;
        timberHint=format("Carrying %.1f kg    /    E   Put down    B   Build",log_g(s.logs.at(view.shoulder),r)*.001);
        return true;
    }
    if (member) {
        press&=~kInteract;
        Order remove{Do::Remove};
        remove.target=focus->id;
        bool support=session->preview(remove).deny==Deny::HoldsOthers;
        timberHint=!(axe || tool==Chisel)?"Use axe or chisel to take down    X   Next":
            support?"Load bearing    C   Drop this and supported pieces":"LMB   Take down    /    X   Next";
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
            if (primary || !focus) timberHint=tool==Hammer?"B   Build from nearby or carried timber":"Move to either end of a trunk or plank";
            return true;
        }
        return false;
    }
    press&=~kInteract;
    auto& l=s.logs.at(id);
    auto& t=l.timber;
    auto name=format("%s %.2f m   %.1f kg",focus->name.c_str(),t.length_mm*.001,log_g(l,r)*.001);
    bool plank=t.shape==Shape::Sawn;
    bool packable=t.shape==Shape::QuarterRound && t.length_mm<=r.pack.max_length_mm;
    if (tool==item::Rope) {
        auto tie=tieAt(l,plank && secondary);
        auto pre=session->preview(tie);
        timberHint=pre.ok()?name+(plank?"   LMB   Tie one    C   Lash stack":"    LMB   Tie rope    X   Next"):
            pre.deny==Deny::TooFar?"Move closer to either end to tie the rope":pre.text;
        if (primary || interact || (secondary && plank)) orders.push_back(tie);
        return true;
    }
    if (interact) {
        if (l.branches_cm3) notify("Use axe or saw to clear branches, or 9 to haul intact");
        else act(packable?Do::PackLog:Do::Shoulder,id);
        return true;
    }
    if (l.branches_cm3) {
        timberHint=name+"   /   Axe or saw   Limb    9   Haul";
        if (primary && (axe || tool==Saw)) act(Do::Limb,id),lastWork=now;
        return true;
    }
    if (tool!=Saw && !axe) {
        timberHint=name+(packable?"   E   Pack":"   E   Lift")+"    X   Next";
        return true;
    }
    const int kerf=axe?r.axe_kerf_mm:r.saw_kerf_mm;
    const int maxCut=t.length_mm-kerf-r.min_cut_mm;
    const bool canCut=maxCut>=r.min_cut_mm;
    if (cutId!=id) {
        cutId=id;
        cutMm=std::min(2000,(t.length_mm-kerf)/2);
    }
    if (canCut) {
        if (rotate) {
            int half=(t.length_mm-kerf)/2;
            const int sizes[]={500,1000,1500,2000,half};
            int next=0;
            for (int i=0;i<5;++i) if (cutMm==sizes[i]) next=i+1;
            for (int i=0;i<5;++i) {
                int size=sizes[(next+i)%5];
                if (size<=maxCut && size!=cutMm) {cutMm=size;break;}
            }
        }
        cutMm=std::clamp(cutMm+scroll*50,r.min_cut_mm,maxCut);
    } else cutMm=0;
    if (tool==Saw && t.shape==Shape::Round && (press&takeKit)) {
        // Square the butt end for structural work. The sawyer lays every
        // usable offcut alongside the beam, debiting the same source once.
        auto& beam=act(Do::Mill,id);
        beam.mm[0]=t.length_mm;
        beam.mm[1]=beam.mm[2]=100;
        lastWork=now;
        return true;
    }
    const bool cleave=t.shape==Shape::Round || t.shape==Shape::HalfRound;
    timberHint=canCut?format("LMB   Cut %.2f / %.2f m    R / scroll   Size",cutMm*.001,t.length_mm*.001):name;
    if (axe && cleave) timberHint+=t.shape==Shape::Round?"    C   Halve":"    C   Quarter";
    else if (tool==Saw && !plank) timberHint+=t.shape==Shape::Round?"   C  Planks   F  Beam":"    C   Planks";
    else if (axe && t.length_mm<=r.pack.max_length_mm) timberHint+="    C   Firewood";
    if (primary && canCut) {
        auto& saw=act(Do::Saw,id);
        saw.item=tool;
        saw.mm[0]=cutMm;
    } else if (secondary && axe && cleave) act(Do::Halve,id);
    else if (secondary && !plank && tool==Saw) act(Do::Mill,id);
    else if (secondary && axe) act(Do::Split,id);
    if (primary || secondary) lastWork=now;
    return true;
}
} // namespace bm
