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
using play::Grip;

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

Order Expedition::dragEnd(const play::Log& l) const {
    Order o{Do::Drag};
    o.target=l.id;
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
    timberHint.clear();
    if (book || mapOpen || status.collapsed) return true;
    if (view.rope.tied) {
        build=false;
        haulBrace=down&kUse;
        if (interact || rotate) act(Do::Untie,0);
        press&=~(kInteract|kBuild|kCraft|kRotate|kUse);
        auto& rope=view.rope;
        if (rope.hand) {
            timberHint=format("%.0f kg, %.0f kg in hand    %s    E   Let go",rope.mass_kg,rope.lift_kg,
                rope.caught?"Caught - change angle":"Walk to drag it");
            return true;
        }
        timberHint=format("%d pc   %.0f kg    /    %s    /    E   Untie",int(rope.load.size()),rope.mass_kg,
            rope.caught?"Snagged - change angle":view.pace<.001 && haulBrace?"Stuck - change angle or trim":rope.slack_m>.02?"Walk away to take up slack":haulBrace?"Heaving":"Hold LMB to heave");
        return true;
    }
    if (view.job.request) {
        // A click during a stroke asks for one more after it.
        if (view.job.strokes && primary) strikeNext=true;
        if (!(down&kUse) && !strikeNext) cutting=false;
        if (buildPiece) buildAsked=now;
        if ((view.job.what==Do::Place || view.job.what==Do::Remove) && now-lastWork>=32) lastWork=now;
        press&=~kInteract;
        return true;
    }
    if (cutting) {  // the last stroke landed and the cut is not through
        if (((down&kUse) || strikeNext) && strokeTool==tool && s.logs.contains(uint32_t(stroke.target)) && !build) {
            orders.push_back(stroke);
            strikeNext=false;
            press&=~(kInteract|kCraft|kRotate);
            return true;
        }
        cutting=strikeNext=false;
    }
    uint32_t id=log?uint32_t(focus->id):0;
    if (build && !s.logs.contains(uint32_t(placement.target))) build=false;
    const bool entering=!build && primary && tool==Hammer;
    const bool lifted=buildPiece && view.shoulder==buildPiece;
    if (lifted || now-buildAsked>5) buildPiece=0;
    if ((press&kBuild) || entering || lifted) {
        if (build) {build=false;return true;}
        auto piece=view.shoulder?view.shoulder:id;
        if (!piece) for (auto& [i,l]:s.logs) if (l.where==Where::Pack) {piece=i;break;}
        if (!piece) {notify("Stand by a log or carry a piece to build");return true;}
        if (s.logs.at(piece).where==Where::Ground) {
            act(Do::Shoulder,piece);
            buildPiece=piece;
            buildAsked=now;
            return true;
        }
        cutting=false;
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
        timberHint=format("Carrying %.0f kg%s    E   Put down    B   Build",log_g(s.logs.at(view.shoulder),r)*.001,view.strain>.7?"  (heavy)":"");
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
    auto name=format("%s %.2f m   %.0f kg",focus->name.c_str(),t.length_mm*.001,log_g(l,r)*.001);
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
    const auto way=session->handle(l);
    if (interact) {
        if (l.branches_cm3) notify("Clear the branches with an axe, or rope it whole");
        else if (packable) act(Do::PackLog,id);
        else if (way.grip==Grip::Drag) orders.push_back(dragEnd(l));
        else act(Do::Shoulder,id);  // too heavy: the refusal says what to do instead
        return true;
    }
    if (l.branches_cm3) {
        timberHint=name+(axe?"    LMB   Clear branches":"    Axe   Clear branches    9   Rope");
        if (primary && axe) strike(act(Do::Limb,id));
        return true;
    }
    const bool reach=way.grip!=Grip::Drag || session->preview(dragEnd(l)).deny!=Deny::TooFar;
    const char* lift=packable?"    E   Pack":way.grip==Grip::Carry?"    E   Carry":way.grip!=Grip::Drag?"    9   Rope":
        reach?"    E   Drag by one end":"    Go to an end to drag it";
    if (tool!=Saw && !axe) {
        timberHint=name+lift+"    X   Next";
        return true;
    }
    // What this tool can do to this piece. LMB does it, R changes to the next.
    const int kerf=r.saw_kerf_mm, maxCut=t.length_mm-kerf-r.min_cut_mm;
    std::vector<CutMode> can;
    if (axe) {
        if (t.shape==Shape::Round || t.shape==Shape::HalfRound) can.push_back(CutMode::Halves);
        if (t.length_mm<=r.pack.max_length_mm) can.push_back(CutMode::Billets);
    } else {
        if (maxCut>=r.min_cut_mm) can.push_back(CutMode::Across);
        if (!plank && t.length_mm>=r.saw.min_log_mm) can.push_back(CutMode::Boards);
        if (t.shape==Shape::Round && t.length_mm>=r.saw.min_log_mm) can.push_back(CutMode::Beam);
    }
    if (can.empty()) {
        timberHint=name+lift;
        return true;
    }
    auto& mode=axe?axeMode:sawMode;
    auto it=std::find(can.begin(),can.end(),mode);
    if (rotate && it!=can.end()) it=std::next(it)==can.end()?can.begin():std::next(it);
    if (it==can.end()) it=can.begin();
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
        if (cutMode==CutMode::Beam) {
            // Square the butt end for structural work. The sawyer lays every
            // usable offcut alongside the beam, debiting the same source once.
            o.mm[0]=t.length_mm;
            o.mm[1]=o.mm[2]=100;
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
    } else timberHint=format("LMB   %s",cutMode==CutMode::Boards?"Saw into boards":cutMode==CutMode::Beam?"Saw a 100 mm beam":
            cutMode==CutMode::Billets?"Split into firewood":t.shape==Shape::HalfRound?"Split into quarters":"Split along the grain    Scroll   Turn");
    if (can.size()>1) {
        auto next=std::next(it)==can.end()?can.begin():std::next(it);
        timberHint+=format("    R   %s",modeName(*next));
    }
    if (primary) {
        orders.push_back(o);
        strike(orders.back());
    }
    return true;
}
} // namespace bm
