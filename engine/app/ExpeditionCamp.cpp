#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include "forge/gameplay/LandingCabin.hpp"

namespace bm {
namespace play=forge::play;
using play::CampKind;
using play::Order;
using play::Do;
namespace {
DVec3 centre(const play::SitePlan& site) {
    auto p=metres(site.at);
    return {p.x,p.y,p.z};
}
}

void Expedition::syncCamp() {
    groundStale=true;
    const auto& state=session->state();
    if (nature.quarried.size()!=state.quarried.size()) {
        nature.quarried=state.quarried;
        for (auto& [_,cl]:clusters) std::erase_if(cl.rocks,[&](const Rock& rock){
            if (!state.quarried.contains(play::rock_key(rock.centre()))) return false;
            if (rock.body!=~0u) physics.remove(rock.body);
            return true;
        });
        stones=int(state.quarried.size());
    }
    for (auto body:campBodies) physics.remove(body);
    campBodies.clear();
    for (const auto& [id,c]:state.camps) {
        auto q=Quat::yaw(c.plan.turn*kPi/12);
        auto box=[&](Vec3 at,Vec3 size,bool door=false) {
            if (c.plan.kind==CampKind::Cabin) at.y+=cabinSill;
            campBodies.push_back(physics.add_static(PhysicsWorld::box_shape(size),centre(c.plan)+DVec3(q.rotate(at)),q,.78f,(0x4341ull<<48)|(door?((1ull<<47)|id):0)));
        };
        if (!c.stage) continue;
        if (c.plan.kind==CampKind::Chest) box({0,.27f,0},{.49f,.29f,.27f});
        else if (c.plan.kind==CampKind::Tarp) {
            for (float x:{-1.47f,1.47f}) box({x,1.f,-1.30f},{.03f,1.f,.03f});
            // The sheet, one slope from the ridge down to the pegged back edge: rain stops on it.
            const float rise=1.90f,run=2.62f;
            campBodies.push_back(physics.add_static(PhysicsWorld::box_shape({1.45f,.02f,.5f*std::hypot(rise,run)}),
                centre(c.plan)+DVec3(q.rotate(Vec3{0,.05f+rise*.5f-.06f,.01f})),q*Quat::axis_angle({1,0,0},std::atan2(rise,run)),.78f,0x4341ull<<48));
        }
        else if (c.plan.kind==CampKind::Bench) {
            box({0,.31f,0},{.52f,.31f,1.27f});                               // the bed on its trestles
            for (float x:{-.28f,.28f}) box({x,1.26f,-.86f},{.05f,.64f,.05f});  // the posts of the saw frame
        }
        else if (c.plan.kind==CampKind::Cabin) {
            if (id==play::kLandingCabin && c.complete()) {
                box({0,2.024f,-2.48f},{1.32f,.096f,.70f});
                box({-.65f,2.56f,-3.07f},{.45f,.44f,.06f});
                for (float s:{-1.f,1.f}) {
                    box({s*1.18f,2.57f,-2.57f},{.06f,.45f,.555f});
                    for (float z:{-2.f,-3.03f}) box({s*1.18f,.91f,z},{.079f,1.02f,.079f});
                }
                box({0,-.10f,2.30f},{1.60f,.10f,.72f});
                box({0,-.155f,3.19f},{.83f,.065f,.18f});
                for (float s:{-1.f,1.f}) {
                    box({s*1.48f,1.11f,2.86f},{.085f,1.11f,.085f});
                    box({s*1.48f,.45f,2.21f},{.067f,.45f,.62f});
                }
            }
            if (c.complete()) {
                box(kCot+Vec3{0,.20f,0},{.44f,.20f,1.02f});  // the cot, solid to lie on
                // The two pitched slopes of shingles (cabin::Builder::roof), so the roof is solid to stand on
                // and to walk into, not only the flat ceiling under it.
                const float rear=-1.94f,front=id==play::kLandingCabin?3.23f:1.94f,pitch=std::atan(.59f);
                for (float side:{-1.f,1.f}) {
                    const Vec3 at{side*.94f,3.245f-.59f*.94f+.04f+cabinSill,(front+rear)*.5f};
                    const auto tilt=q*Quat::axis_angle({0,0,1},-side*pitch);
                    campBodies.push_back(physics.add_static(PhysicsWorld::box_shape({1.11f,.05f,(front-rear)*.5f}),
                        centre(c.plan)+DVec3(q.rotate(at)),tilt,.78f,0x4341ull<<48));
                }
            }
            if (c.stage==1) {
                for (float x:{-1.5f,1.5f}) for (float z:{-1.5f,1.5f}) box({x,1,z},{.11f,1.25f,.11f});
            } else {
                for (auto [at,size]:walls) if (at.y<2.3 || c.complete()) box(at,size);
                if (c.complete()) {
                    for (float s:{-1.f,1.f}) box({s*.55f,1,1.57f},{.043f,1,.075f});
                    if (c.open) box({-.525f,1,2.15f},{.06f,1,.5f},true);
                    else box({0,1,1.65f},{.50f,1,.055f},true);
                }
            }
        } else if (c.stage>=2) {
            // Walk through either end of the ridge tent.
            for (float side:{-1.f,1.f}) {
                box({side*.97f,.41f,0},{.08f,.48f,1.36f});
                box({side*.74f,.99f,0},{.075f,.36f,1.36f});
            }
        }
    }
}

void Expedition::nudge(unsigned press,forge::DVec3& at,float yaw,float step) const {
    const int dx=int(bool(press&rightKey))-int(bool(press&leftKey));
    const int dz=int(bool(press&downKey))-int(bool(press&upKey));
    if (!dx && !dz) return;
    const auto d=Quat::yaw(yaw).rotate({step*dx,0,step*dz});
    at.x+=d.x;
    at.z+=d.z;
}

void Expedition::stepLadder(Game& game) {
    auto& l=ladder;
    l.wound=std::clamp(l.wound+(l.raised?1.f:-1.f)/120.f,0.f,1.f);
    if (!l.direction) return;
    auto& actor=game.character();
    if (status.collapsed || noclip || fauna.mounted || length(actor.position()-l.foot)>4.5) {
        l.direction=0;
        return;
    }
    const double t=double(++l.climb)/Ladder::duration;
    const double progress=l.direction>0?t:1-t;
    auto ease=[](double x){x=std::clamp(x,0.,1.);return x*x*(3-2*x);};
    // Rise clear of the lip before transferring weight to the work deck.
    auto target=l.foot;
    target.y+=(l.landing.y-l.foot.y+.07)*std::clamp((progress-.085)/.705,0.,1.);
    target=lerp(target,l.landing,ease((progress-.79)/.21));
    actor.place(lerp(l.start,target,ease(t/.09)),kPi);
    if (l.climb>=Ladder::duration) l.direction=0;
}

bool Expedition::campKeys(unsigned& press,Game& game) {
    campHint.clear();
    campHelp.clear();
    if (ladder.direction) {
        campHint=ladder.direction>0?"Climbing to the work deck":"Climbing down";
        press=0;
        return true;
    }
    if (book || mapOpen || status.collapsed || selection.open || view.job.request || view.rope.tied || build || (!campMode && (press&play::kBuild))) return false;
    const auto& state=session->state();
    const float yaw=game.camera_rig().yaw();
    // Aimed interactions own the input before broad camp proximity checks.
    // Keep the camp collision category, and identify the actual moving door leaf.
    if (!campMode && !view.shoulder && !fauna.mounted && !fauna.led) {
        if (aimFixture()) return timberKeys(press,0,game);
        const bool placing=selection.held==play::item::Torch || selection.held==play::item::Block;
        if (placing && count(selection.held)) {
            const auto knot=mountAim();
            if (knot && (knot->on==play::HitchOn::Camp || session->mount_problem(selection.held,*knot).empty())) {
                timberKeys(press,0,game);
                // A rejected mount must never fall through to an unrelated door or bed.
                press&=~takeKit;
                return true;
            }
        }
        if (selection.held==Hands && length(gaze)>.5f) {
            RayHit hit;
            if (physics.raycast(eye,gaze*9.f,hit,false) && (hit.user>>47)==((0x4341ull<<1)|1) &&
                length(hit.point-(feet+DVec3{0,1,0}))<session->rules().reach_m+.3) {
                auto it=state.camps.find(uint32_t(hit.user));
                if (it!=state.camps.end()) {
                    timberHint.clear();
                    campHint=it->second.open?"LMB   Close door":"LMB   Open door";
                    if (press&(play::kUse|takeKit)) {
                        Order door{Do::Door};
                        door.site=it->second.plan;
                        orders.push_back(door);
                        press&=~(play::kUse|takeKit);
                    }
                    return true;
                }
            }
        }
    }
    const auto found=state.camps.find(play::kLandingCabin);
    if (found!=state.camps.end() && !campMode && !fauna.mounted && !fauna.led && !noclip) {
        auto base=centre(found->second.plan);
        base.y+=cabinSill;
        const auto d=feet-base;
        const bool top=std::abs(d.y-2.12)<.26 && d.z< -2.17 && d.z> -3.35;
        const bool ground=std::abs(d.y)<.58 && d.z< -3.22 && d.z> -4.65;
        if ((top || ground) && std::abs(d.x)<1.14) {
            const bool crank=d.x<-.11;
            const bool winding=ladder.wound>0 && ladder.wound<1;
            campHint=winding?"Winding the ladder":crank?(ladder.raised?"F   Lower rope ladder":"F   Hoist rope ladder"):
                ladder.raised?"Use the side rope to lower the ladder":top?"F   Climb down":"F   Climb to work deck";
            campHelp=crank?"Twin ropes   /   Cut short boards for rungs":"Beside the ladder   /   F   Operate hoist";
            if ((press&takeKit) && !winding) {
                if (view.shoulder || view.rope.tied) notify("Set the timber down first");
                else if (crank) ladder.raised=!ladder.raised;
                else if (!ladder.raised && game.character().grounded()) {
                    ladder.start=feet;
                    ladder.foot=base+DVec3{Ladder::axisX,0,Ladder::drumZ-.524};
                    ladder.foot.y=groundY(ladder.foot.x,ladder.foot.z)+.04;
                    ladder.landing=base+DVec3{Ladder::axisX,2.15,-2.65};
                    ladder.direction=top?-1:1;
                    ladder.climb=0;
                    firstPerson=false;
                    approach={};
                }
                press&=~takeKit;
                return true;
            }
            press&=~takeKit;
            return false;
        }
    }
    if (press&campKey) {
        if (view.shoulder) {notify("Set timber down before marking out a site");return false;}
        campMode=!campMode;
        if (campMode) {
            proposal=Order{Do::Found};
            auto& plan=proposal.site;
            plan.kind=CampKind::Tent;
            plan.turn=(int(std::round(yaw*12/kPi))%24+24)%24;
            auto at=feet+DVec3(Quat::yaw(yaw).rotate({0,0,-2.65f}));
            plan.at=play::spot({at.x,at.y,at.z});
        }
    }
    if (campMode) {
        timberHint.clear();
        stackGhost.id=layGhost.id=0;
        auto& site=proposal.site;
        if (press&play::kRotate) site.kind=CampKind(1+int(site.kind)%5);
        proposal.item=site.kind==CampKind::Tarp?chosenCloth():play::kEmptyHands;
        site.turn=((site.turn+scroll+int(bool(press&play::kCraft)))%24+24)%24;
        auto at=metres(site.at);
        nudge(press,at,yaw);
        site.at=play::spot(play::on_ground(terrain,at.x,at.z));
        campBlock=session->preview(proposal).text;
        if (play::in_camp(site,{bench.x,bench.y,bench.z},1.15) || play::in_camp(site,{},.90))
            campBlock="Leave the landing and rack clear";
        const bool tent=site.kind==CampKind::Tent;
        const bool tarp=site.kind==CampKind::Tarp;
        const char* name=tent ? "Ridge tent" : site.kind==CampKind::Cabin ? "Timber cabin" : site.kind==CampKind::Bench ? "Saw bench" :
            tarp ? "Tarp shelter" : "Storage chest";
        const std::string pitch=tarp?format("LMB   Pitch it   /   %s, rope, 4 pegs, 2 sticks",play::find_item(proposal.item)->name):"";
        campHint=format("%s   %03d deg    /    %s",name,(360-site.turn*15)%360,
            !campBlock.empty()?campBlock.c_str():tent?"LMB   Tie frame   /   6 sticks + 2 cord":tarp?pitch.c_str():"LMB   Mark corners   /   1 stick");
        campHelp="R   Change plan      Wheel   Rotate      Arrows   Move 10 cm      K   Cancel";
        if ((press&play::kUse) && campBlock.empty()) orders.push_back(proposal);
        press=0;
        return true;
    }
    // In a finished cabin, by the cot: F sleeps in it.
    for (const auto& [id,c]:state.camps) {
        if (c.plan.kind!=CampKind::Cabin || !c.complete()) continue;
        const auto turn=c.plan.turn*kPi/12;
        const auto cot=centre(c.plan)+DVec3(Quat::yaw(turn).rotate(kCot+Vec3{0,cabinSill,0}));
        if (std::hypot(cot.x-feet.x,cot.z-feet.z)>1.35 || std::abs(cot.y-feet.y)>.9) continue;
        campHint=format("F   Sleep in the bed    /    %d h",sleepHours());
        campHelp="Cabin bed   /   Rest until morning, out of the weather";
        if (press&takeKit) {
            press&=~takeKit;
            if (wolfNearby()) notify("Wolf nearby   /   Move to safety before resting");
            else {
                bedSite=id;
                bedSince=now;
                restDue=now+4;  // once the body lies on the cot, so the rest does not count the move as walking away
                game.character().place(cot+DVec3(Quat::yaw(turn).rotate({0,kCotTop+.12f,.10f})),turn);
                facing=turn;
            }
        }
        return false;
    }
    const play::CampStructure* site=nullptr;
    double best=1e6;
    for (const auto& [id,c]:state.camps) {
        auto p=centre(c.plan);
        if (length(p-feet)>(c.plan.kind==CampKind::Chest?2.2:3.24)) continue;
        if (c.complete() && c.plan.kind==CampKind::Cabin) {
            p+=DVec3(Quat::yaw(c.plan.turn*kPi/12).rotate({0,0,1.5f}));
            if (length(p-feet)>2) continue;
        }
        auto d=Vec3(p-feet);
        const double score=length(d)-dot(d,Quat::yaw(yaw).rotate({0,0,-.5f}));
        if (score<best) best=score,site=&c;
    }
    if (!site) return false;
    const auto kind=site->plan.kind;
    const bool tent=kind==CampKind::Tent, chest=kind==CampKind::Chest, bench=kind==CampKind::Bench, tarp=kind==CampKind::Tarp;
    const std::string name=tent?"Ridge tent":chest?"Storage chest":bench?"Saw bench":tarp?"Tarp shelter":"Timber cabin";
    if (bench && site->complete()) {
        // Fed like a sash mill: a log with one end resting on the in-feed half of the bed, in line with it.
        // F saws it through and out past the frame, R chooses cabin beams or boards.
        const play::Log* fed=nullptr;
        for (const auto& [lid,l]:state.logs) if (l.where==play::Where::Ground && !l.branches_cm3 && l.timber.shape==play::Shape::Round && play::feeding_bench(state,l)==site) {fed=&l;break;}
        if (view.shoulder && !freeLay && state.logs.at(view.shoulder).timber.shape==play::Shape::Round) {
            Order feed{Do::PutDown};
            feed.site.id=site->plan.id;
            feed.target=view.shoulder;
            const auto check=session->preview(feed);
            campHint=check.ok()?"Saw bench    F   Set carried log on bed":name+"   /   "+check.text;
            campHelp="O   Lift one end of a loose log    E   Release";
            if (press&takeKit) {
                press&=~takeKit;
                if (check.ok()) orders.push_back(feed);
                else notify(check.text);
                return true;
            }
            return false;
        }
        if (!fed) {
            if (!focus || focus->kind!=play::TargetKind::Log) {
                campHint=name+"   /   Lift one end of a round log onto the bed, in line with it";
                campHelp="O   Lift one end    E   Release    /    F   Load a carried short log";
            }
            return false;
        }
        if (press&play::kRotate) benchBoards=!benchBoards,benchChecked=-60,press&=~play::kRotate;
        Order cut{Do::Mill};
        cut.target=fed->id;
        cut.site.id=site->plan.id;
        if (!benchBoards && fed->timber.shape==play::Shape::Round) {
            cut.mm[0]=std::min(fed->timber.length_mm,3000);
            cut.mm[1]=cut.mm[2]=100;
            cut.count=0;  // as many cabin beams as it yields
        }
        if (now-benchChecked>=8 || (press&takeKit) || fed->id!=benchLog || site->plan.id!=benchSite) {
            benchCheck=session->preview(cut);
            benchChecked=now;
            benchLog=fed->id;
            benchSite=site->plan.id;
        }
        const bool ready=benchCheck.ok() && !view.job.request;
        campHint=benchCheck.ok()?format("%.2f m log   /   F   Saw %d %s at %.2f m",
            fed->timber.length_mm*.001,benchCheck.mill_count,benchBoards?"boards":"beams",benchCheck.mill_length_mm*.001):
            name+"   /   "+benchCheck.text;
        campHelp=format("R   %s instead    /    Stay by the bench while it saws",benchBoards?"Cabin beams":"Boards");
        if ((press&takeKit) && ready) {
            press&=~takeKit;
            stroke=cut;
            strokeTool=selection.held;
            strikeNext=false;
            benchFeed=true;
            orders.push_back(cut);
            lastWork=now;
        }
        return false;
    }
    Order o{Do::Raise};
    o.site=site->plan;
    if (site->complete()) {
        if (tent) {
            campHint=play::sheltered_by(*site,{feet.x,feet.y,feet.z})?
                format("F   Sleep in the bedroll    /    %d h",sleepHours()):"Ridge tent   /   Enter at either end to sleep";
            campHelp=play::generated_site(site->plan.id)?"Settlement tent   /   Cannot pack up":"Backspace   Pack up tent";
        } else if (tarp) {
            campHint=play::sheltered_by(*site,{feet.x,feet.y,feet.z})?
                format("F   Rest under the tarp    /    %d h",sleepHours()):"Tarp shelter   /   Crawl in under it out of the rain";
            campHelp=format("%s    /    Backspace   Take it down",play::find_item(site->cloth?site->cloth:play::item::Cloth)->name);
        } else if (chest) {
            campHint=format("F   Open chest    /    %.1f of 120 kg",play::load_of(site->stock,{}).mass_g*.001);
        } else {
            if (selection.held==play::item::Torch || selection.held==play::item::Block) return false;
            o.what=Do::Door;
            campHint=site->open?"F   Close door":"F   Open door";
        }
    } else if (site->need_wood()) {
        o.what=Do::Supply;
        o.target=view.shoulder;
        if (!o.target && focus && focus->kind==play::TargetKind::Log) o.target=focus->id;
        const auto check=session->preview(o);
        campHint=name+format("   /   %.1f L left   /   ",site->need_wood()*.001);
        if (check.ok()) {
            const auto& t=state.logs.at(uint32_t(o.target)).timber;
            campHint+=format("F   Build with %.2f m (%.1f L)",t.length_mm*.001,t.volume_cm3*.001);
        } else campHint+=check.text;
        if (check.ok()) {
            campHelp=kind==CampKind::Cabin?"Builds this piece into the cabin   /   Uses all of it":
                "Uses the entire piece   /   Cut off any spare length first";
        } else {
            const auto it=state.logs.find(uint32_t(o.target));
            if (it!=state.logs.end()) {
                const auto& l=it->second;
                const int mm=l.timber.length_mm;
                const int min=kind==CampKind::Cabin?950:400;
                if (l.branches_cm3) campHelp="Clear the branches with an axe first";
                else if (mm>3200) campHelp=format("%.2f m log   /   Saw into lengths of 3.2 m or less",mm*.001);
                else if (mm<min) campHelp=format("%.2f m piece   /   Choose one at least %.2f m long",mm*.001,min*.001);
                else campHelp=format("Selected piece   /   %.2f m",mm*.001);
            } else campHelp=site->wood_cm3?"Carry a piece or aim at it   /   F uses the whole piece":
                "Aim at a log or carry it here    /    Backspace   Reclaim stake";
        }
    } else {
        if (tent && site->stage==1) o.item=chosenCloth();
        const std::string drape=tent && site->stage==1?std::string("Drape the ")+play::find_item(o.item)->name:"";
        const char* step=tent ? (site->stage==1?drape.c_str():"Tie down corners") :
            chest?"Nail chest together":bench?"Nail bench together":site->stage==0?"Nail frame":site->stage==1?"Nail walls":"Fix roof and door";
        const auto pre=session->preview(o);
        campHint=std::string("F   ")+step+"    /    "+(pre.ok()?(tent?"Ready":chest?"6 nails":"8 nails"):pre.text);
        campHelp=tent?(site->stage==1?"Hold a dyed cloth to use it    /    Q then B   Dye cloth in a vessel":"Q then B   Recipes    /    Backspace   Pack up"):
            "F at rack   Starter nails    /    Q then B   Forge more";
    }
    if (tent && play::generated_site(site->plan.id) && (press&Cancel)) {
        press&=~Cancel;
        notify("This tent belongs to the settlement");
    } else if (!site->wood_cm3 && !play::generated_site(site->plan.id) && (press&Cancel)) {
        o.what=Do::PackCamp;
        orders.push_back(o);
        press&=~Cancel;
    } else if ((press&takeKit) && site->complete() && (tent || tarp) && play::sheltered_by(*site,{feet.x,feet.y,feet.z})) {
        // Lie down in the bedroll, head at the pillow, and sleep (Aaron, 16 December: beds you can sleep in).
        press&=~takeKit;
        if (wolfNearby()) notify("Wolf nearby   /   Move to safety before resting");
        else {
            Order rest{Do::Rest};
            rest.count=sleepHours();
            orders.push_back(rest);
            bedSite=site->plan.id;
            bedSince=now;
            const float turn=site->plan.turn*kPi/12;
            const auto lie=centre(site->plan)+DVec3(Quat::yaw(turn).rotate({0,tent?.16f:.08f,tent?.18f:.42f}));
            game.character().place(lie,turn);
            facing=turn;
        }
    } else if ((press&takeKit) && !(site->complete() && (tent || tarp))) {
        if (site->complete() && chest) {
            if (view.shoulder) notify("Set down the wood first");
            else {
                chestId=site->plan.id;
                book=true;
                rackPage=cookbook=chestSide=false;
                openStock();
            }
        } else {
            orders.push_back(o);
            lastWork=now;
        }
        press&=~takeKit;
    }
    return false;
}
} // namespace bm

namespace bm {
// The top of the first solid a ray from the sky meets over this half-metre cell, or far below when that is the
// ground, snow or a tree. Cells are relearnt every 1.5 s; a frame learns at most `budget` of them.
play::ItemId Expedition::chosenCloth() const {
    if (play::is_cloth(selection.held)) return selection.held;
    if (count(play::item::Cloth)) return play::item::Cloth;
    for (play::ItemId id=play::item::RedCloth;id<=play::item::GreenCloth;++id) if (count(id)) return id;
    return play::item::Cloth;
}

float Expedition::coverTop(double x,double z,double above,int& budget) {
    const auto cx=std::int64_t(std::floor(x*2)),cz=std::int64_t(std::floor(z*2));
    const std::int64_t key=(cx<<32)^(cz&0xffffffff);
    auto& cell=rainCover[size_t(((cx&63)<<6)|(cz&63))];
    if (cell.key==key && now-cell.stamp<90) return cell.top;
    if (budget<=0) return cell.key==key?cell.top:-1e9f;
    --budget;
    cell.key=key;
    cell.stamp=now;
    cell.top=-1e9f;
    RayHit hit;
    if (physics.raycast_static({(cx+.5)*.5,above,(cz+.5)*.5},{0,-60,0},hit,{})) {
        const auto tag=hit.user>>48;
        if (tag!=0x5746 && tag!=(snowTag>>48) && tag!=(treeTag>>48)) cell.top=float(hit.point.y);
    }
    return cell.top;
}
} // namespace bm
