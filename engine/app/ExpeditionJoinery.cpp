// Building by the real surfaces of timber: a piece laid flush on whatever face is in view, at any angle, or from
// one face to another, and nails driven one at a time where the player looks.
#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include <algorithm>

namespace bm {
namespace play=forge::play;
using play::Do;
using play::Order;
using play::Shape;

play::Solid Expedition::standing(const play::Member& m) const {
    const auto& twists=session->state().twists;
    const auto it=twists.find(m.id);
    return play::solid_of(m.timber,metres(m.a),metres(m.b),it==twists.end()?0:it->second);
}

// The standing timber in view and where on its surface, within reach of the arms.
Expedition::Onto Expedition::faceAt(double far) const {
    Onto out;
    if (gaze.x==0 && gaze.y==0 && gaze.z==0) return out;
    const auto way=forge::normalize(forge::DVec3{gaze.x,gaze.y,gaze.z});
    const forge::DVec3 chest{feet.x,feet.y+1,feet.z};
    forge::DVec3 from{eye.x,eye.y,eye.z};
    // Seen from behind, nothing between the camera and the player is meant.
    from=from+way*std::max(0.,dot(chest-from,way)-.25);
    double best=far+1;
    for (const auto& [id,m]:session->state().members) {
        const auto a=metres(m.a),b=metres(m.b);
        if (length((a+b)*.5-from)>length(b-a)*.5+best+.3) continue;
        if (const auto hit=play::meet(standing(m),from,way,best)) best=hit->in,out={id,*hit};
    }
    if (out.id && length(out.at.p-chest)>far) out.id=0;
    return out;
}

// Build mode while the view is on standing timber. The piece goes onto that surface instead of the ground.
bool Expedition::faceKeys(unsigned& press,const play::Timber& stock) {
    const auto& s=session->state();
    const auto& r=session->rules();
    const auto seen=faceAt(r.frame.reach_m);
    if (faceFrom.id && !s.members.contains(faceFrom.id)) faceFrom={};
    if (!facePinned && !seen.id && !faceFrom.id) return false;
    const double len=stock.length_mm*.001;
    const int step=fineFrame?1:15;
    auto turned=[](const forge::DVec3& v,const forge::DVec3& axis,double angle) {
        const double c=std::cos(angle),k=std::sin(angle);
        return v*c+cross(axis,v)*k+axis*(dot(axis,v)*(1-c));
    };
    if (press&Track) fineFrame=!fineFrame;
    if (press&Cycle) frameSnap=!frameSnap;
    if (press&takeKit) faceFix=!faceFix;
    const bool primary=press&play::kUse;
    const int slide=int(bool(press&(1u<<25)))-int(bool(press&(1u<<26)));
    const unsigned arrows=press&(leftKey|rightKey|upKey|downKey);
    if (press&play::kCraft) faceQuarter=(faceQuarter+1)%4;
    if ((press&play::kRotate) && !faceFrom.id) faceOut=!faceOut,faceTurn=0;
    if (press&Drink) {
        if (faceFrom.id || facePinned) faceFrom={},facePinned=false;
        else if (seen.id) faceFrom=seen,faceSlide=0;
    }
    if (facePinned && (faceInteract || (press&play::kRotate))) facePinned=false;
    else if (faceInteract && faceLay) facePinned=true;
    press&=~(Track|Cycle|takeKit|Drink|play::kInteract|play::kRotate|play::kCraft);
    std::string why;
    forge::DVec3 second,secondWay;
    if (!facePinned) {
        faceLay.reset();
        if (faceFrom.id) {  // from the first surface to the one in view, or to the ground
            faceSlide=std::clamp(faceSlide+(slide+scroll)*(fineFrame?1:5),-800,800);
            bool have=seen.id && seen.id!=faceFrom.id;
            if (have) second=seen.at.p,secondWay=seen.at.normal;
            else if (!seen.id) {
                RayHit hit;
                if (physics.raycast(eye,gaze*9.f,hit,false)) {
                    second={hit.point.x,hit.point.y,hit.point.z};
                    secondWay={hit.normal.x,hit.normal.y,hit.normal.z};
                    have=length(second-forge::DVec3{feet.x,feet.y+1,feet.z})<r.frame.reach_m+1;
                }
            }
            if (!have) why="Look at the second timber, or the ground    /    J   Start again";
            else {
                auto p=faceFrom.at.p,pn=faceFrom.at.normal,q=second,qn=secondWay;
                if (p.y>q.y) std::swap(p,q),std::swap(pn,qn);  // the butt goes to the lower end
                const auto dir=forge::normalize(q-p);
                auto out=pn-dir*dot(pn,dir);
                if (length(out)<.2) out=qn-dir*dot(qn,dir);
                faceTwist=play::twist_to(dir,out,faceQuarter);
                faceLay=play::lay_between(stock,p,pn,q,qn,faceTwist,faceSlide*.01);
                if (!faceLay) why=format("Too short   /   %.2f m of %.2f m",length(q-p),len);
            }
        } else {
            const auto solid=standing(s.members.at(seen.id));
            auto n=seen.at.normal,p=seen.at.p;
            const bool end=seen.at.side==play::Side::End;
            double t=seen.at.u*solid.length;
            auto middle=solid.a+solid.y*t;
            if (frameSnap && seen.at.side==play::Side::Round && std::abs(solid.y.y)<.8) {
                // The crown of a round log, so that boards across several of them lie level.
                auto crown=forge::DVec3{0,1,0}-solid.y*solid.y.y;
                crown=forge::normalize(crown);
                if (dot(crown,n)>.82) n=crown,p=middle+n*play::reach_along(solid,n,seen.at.u);
            }
            auto base=end?solid.x:forge::normalize(cross(solid.y,n));
            const auto right=Quat::yaw(float(std::atan2(-gaze.x,-gaze.z))).rotate({1,0,0});
            if (dot(base,forge::DVec3{right.x,right.y,right.z})<0) base=base*-1.;
            faceTurn=((faceTurn+scroll*step)%360+360)%360;
            faceSlide=std::clamp(faceSlide+slide*(fineFrame?1:5),-stock.length_mm/20,stock.length_mm/20);
            auto dir=faceOut?n:turned(base,n,faceTurn*forge::kPi/180);
            const bool under=dir.y<-.9;  // posts are always reckoned from the foot up
            if (under) dir=dir*-1.;
            faceTwist=faceOut?(play::twist_to(dir,end?solid.z:solid.y,faceQuarter)+faceTurn)%360:play::twist_to(dir,n,faceQuarter);
            const auto piece=play::solid_of(stock,{},dir*len,faceTwist);
            if (frameSnap && !end) {
                const auto wide=forge::normalize(cross(n,solid.y));
                const double off=dot(p-middle,wide),reach=play::reach_along(solid,wide*(off<0?-1.:1.),seen.at.u);
                if (std::abs(off)<reach*.75) p=p-wide*off;
                const double half=play::reach_along(piece,solid.y,.5)+(faceOut?0:0);
                for (double to:{half,solid.length-half}) if (std::abs(t-to)<.10) p=p+solid.y*(to-t),t=to;
            } else if (frameSnap) {
                const auto centre=seen.at.u>.5?solid.b:solid.a;
                if (length(p-centre)<.06) p=centre;
            }
            if (faceOut) {
                const auto a=under?p-dir*len:p;
                faceLay=play::Lay{a,a+dir*len};
            } else {
                double grip=std::clamp(.5-faceSlide*.01/len,0.,1.);
                if (frameSnap && !end) {
                    const double flush=play::reach_along(solid,dir,seen.at.u)/len;
                    for (double to:{flush,.5,1-flush}) if (to<1 && std::abs(grip-to)*len<.04) grip=to;
                }
                faceLay=play::lay_on(stock,p,n,dir,faceTwist,grip);
                if (frameSnap) beside(*faceLay,piece,n);
            }
        }
    } else if (arrows || slide) {
        forge::DVec3 move;
        nudge(press,move,camera_yaw(),fineFrame?.01f:.05f);
        move.y+=slide*(fineFrame?.01:.05);
        faceLay->a=faceLay->a+move,faceLay->b=faceLay->b+move;
    }
    if (arrows && !facePinned && faceLay) facePinned=true;
    placement.posts[0]=placement.posts[1]=0;
    placement.mm[0]=faceTwist;
    placement.mm[1]=1;
    placement.mm[2]=!faceFix || !placement.item;
    ghostWood.why.clear();
    if (faceLay) {
        placement.at=faceLay->a;
        placement.dir=forge::normalize(faceLay->b-faceLay->a);
        ghostWood=session->preview_place(uint32_t(placement.target),placement.at,placement.dir,true,false);
        const auto pre=session->preview(placement);
        why=pre.text;
        const auto piece=play::solid_of(stock,metres(ghostWood.a),metres(ghostWood.b),faceTwist);
        if (pre.ok()) for (const auto& [id,m]:s.members) {
            if (faceFrom.id && (id==faceFrom.id || id==seen.id)) continue;
            if (length((metres(m.a)+metres(m.b))*.5-(piece.a+piece.b)*.5)>(len+m.timber.length_mm*.001)*.5+.3) continue;
            if (play::overlap(piece,standing(m))>.014) { why="It runs into another piece"; break; }
        }
        if (why.empty()) {
            const int rests=int(std::count_if(ghostWood.joints.begin(),ghostWood.joints.end(),[](const auto& c){return c.on==play::Holds::Member;}));
            timberHint=format("LMB   Set it here   /   %s%s",placement.mm[2]?"then nail it, 60 s":placement.item==play::item::Nail?"nailed for you":"tied for you",
                rests>1?format("   /   meets %d pieces",rests).c_str():"");
            if (primary) {
                orders.push_back(placement);
                lastWork=now;
                build=facePinned=false;
                faceFrom={};
            }
        }
    } else ghostWood={};
    blocked=why;
    if (!why.empty()) {
        timberHint=why;
        if (primary) notify(why);
    }
    return true;
}

// Edge to edge and end to end with a piece that already lies on the same surface the same way.
void Expedition::beside(play::Lay& lay,const play::Solid& piece,const forge::DVec3& n) const {
    const auto dir=forge::normalize(lay.b-lay.a),wide=cross(n,dir),mid=(lay.a+lay.b)*.5;
    double best=.07;
    forge::DVec3 move;
    for (const auto& [id,m]:session->state().members) {
        const auto o=standing(m);
        if (std::abs(dot(o.y,dir))<.9985) continue;
        const auto gap=(o.a+o.b)*.5-mid;
        if (std::abs(dot(gap,n))>.03 || std::abs(dot(gap,dir))>(o.length+piece.length)*.5) continue;
        const double away=dot(gap,wide),sign=away<0?-1:1;
        const double room=play::reach_along(piece,wide*sign,.5)+play::reach_along(o,wide*-sign,.5)+.002;
        const double shift=away-sign*room;
        if (std::abs(shift)>=best) continue;
        best=std::abs(shift);
        move=wide*shift;
        const double ends=dot(o.a+o.b,dir)*.5-dot(mid,dir);
        if (std::abs(ends)<.12) move=move+dir*ends;
    }
    lay.a=lay.a+move,lay.b=lay.b+move;
}

// One nail at a time, exactly where the view meets the timber. A tap starts a nail; striking a started nail drives
// it home blow by blow, without holding the button, while the view stays on it. Holding drives the same nail home too.
bool Expedition::nailKeys(unsigned& press,unsigned down,const Onto& on) {
    const auto& s=session->state();
    Order nail{Do::Nail};
    nail.target=on.id;
    nail.at={eye.x,eye.y,eye.z};
    nail.dir={gaze.x,gaze.y,gaze.z};
    const auto pre=session->preview(nail);
    auto draw=nail;
    draw.what=Do::DrawNail;
    const auto pull=session->preview(draw);
    // A joint begun the older way, two nails of three blows each, is finished that way.
    const bool older=std::any_of(s.nails.begin(),s.nails.end(),[&](const auto& n){return uint32_t(n.first)==on.id || uint32_t(n.first>>32)==on.id;});
    if (older && !pre.ok() && !pull.ok()) return false;
    nailOn=on.id;
    nailReady=pre.ok();
    nailGhost=pre.nail;
    nailAt=on.at.p;
    nailNormal=on.at.normal;
    if (!(down&play::kUse)) hammering=false;
    if (pre.ok()) {
        const auto& k=*pre.nail;
        const bool begun=k.depth>play::kNailBlow || (k.depth==k.length && k.length<=play::kNailBlow);
        const auto waits=s.unsecured.contains(on.id)?s.unsecured.find(on.id):s.unsecured.find(pre.support);
        timberHint=waits==s.unsecured.end()?"":format("%lld s   /   ",(long long)((std::max<int64_t>(0,waits->second-session->tick())+59)/60));
        timberHint+=format("LMB   %s  %d of %d mm",begun?"Hammer":"Start a nail",std::min(k.depth,k.length),k.length);
        if (pre.hold_kg>0) timberHint+=format("   /   holds %.0f kg%s",pre.hold_kg,pre.turn>1?", still turns":"");
        else timberHint+=format("   /   %d mm to the piece behind",k.through);
        if (pull.ok()) timberHint+="    C   Pull";
        const bool same=driving && hammerOn==on.id && k.x==hammerAt[0] && k.y==hammerAt[1] && k.z==hammerAt[2];
        if (!same) driving=false;
        if ((press&play::kUse) || ((hammering || driving) && begun)) {
            orders.push_back(nail);
            hammering=true;
            if (begun) {
                driving=true;
                hammerOn=on.id;
                hammerAt[0]=k.x,hammerAt[1]=k.y,hammerAt[2]=k.z;
            }
            lastWork=now;
        }
    } else {
        hammering=false;
        driving=false;
        timberHint=pull.ok()?"C   Pull this nail    /    "+pre.text:pre.text;
        if (press&play::kUse) notify(pre.text);
    }
    if ((press&play::kCraft) && pull.ok()) orders.push_back(draw);
    // Two nails at once in the joint nearest the view, for whoever would rather not.
    Order fix{Do::Secure};
    fix.target=s.unsecured.contains(on.id) || !s.unsecured.contains(pre.support)?on.id:pre.support;
    fix.item=play::item::Nail;
    if (fix.target==on.id) fix.along[0]=int(std::lround(on.at.u*s.members.at(on.id).timber.length_mm));
    else fix.other=on.id;
    if ((press&takeKit) || !pre.ok()) {
        const auto quick=session->preview(fix);
        if (quick.ok()) {
            fix.other=quick.support;
            if (!pre.ok()) jointRail=uint32_t(fix.target),jointPost=quick.support;  // ring the joint that F will fix
            if (press&takeKit) orders.push_back(fix);
            else timberHint+="    F   Quick fix (2 nails)";
        } else if (press&takeKit) notify(quick.text);
    } else if (s.unsecured.contains(uint32_t(fix.target))) timberHint+="    F   Quick fix";
    press&=~(play::kUse|play::kCraft|takeKit|play::kInteract);
    return true;
}

// A piece on its way round its one nail, from the record of where it was and where it came to rest.
std::optional<std::pair<play::Spot,play::Spot>> Expedition::swinging(uint32_t id,int& twist,float alpha) const {
    const auto& all=session->swings();
    for (auto it=all.rbegin();it!=all.rend();++it) {
        if (it->id!=id) continue;
        const double t=(double(session->tick()-it->tick)+alpha)/60.,fall=.30+.22*std::abs(it->turn);
        if (t<0 || t>fall+.9) return std::nullopt;
        const double after=(t-fall)/.9;
        const double share=t<fall?(t/fall)*(t/fall):1-.07*std::abs(std::sin(after*forge::kPi*2))*(1-after);
        auto round=[&](const forge::DVec3& p) {
            const auto v=p-it->pivot;
            const double c=std::cos(it->turn*share),k=std::sin(it->turn*share);
            return it->pivot+v*c+cross(it->axis,v)*k+it->axis*(dot(it->axis,v)*(1-c));
        };
        twist=it->twist;
        return std::pair{play::spot(round(metres(it->from.a))),play::spot(round(metres(it->from.b)))};
    }
    return std::nullopt;
}
} // namespace bm
