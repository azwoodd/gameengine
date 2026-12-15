#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"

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
        auto box=[&](Vec3 at,Vec3 size) {
            if (c.plan.kind==CampKind::Cabin) at.y+=cabinSill;
            campBodies.push_back(physics.add_static(PhysicsWorld::box_shape(size),centre(c.plan)+DVec3(q.rotate(at)),q,.78f,0x4341ull<<48));
        };
        if (!c.stage) continue;
        if (c.plan.kind==CampKind::Chest) box({0,.27f,0},{.49f,.29f,.27f});
        else if (c.plan.kind==CampKind::Cabin) {
            if (c.stage==1) {
                for (float x:{-1.5f,1.5f}) for (float z:{-1.5f,1.5f}) box({x,1,z},{.11f,1.25f,.11f});
            } else {
                for (auto [at,size]:walls) if (at.y<2.3 || c.complete()) box(at,size);
                if (c.complete()) {
                    for (float s:{-1.f,1.f}) box({s*.55f,1,1.57f},{.043f,1,.075f});
                    if (c.open) box({-.525f,1,2.15f},{.06f,1,.5f});
                    else box({0,1,1.65f},{.50f,1,.055f});
                }
            }
        } else if (c.stage>=2) {
            // Walk through either end of the ridge tent.
            for (float side:{-1.f,1.f}) box({side*.97f,.41f,0},{.08f,.48f,1.36f});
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

bool Expedition::campKeys(unsigned& press,Game& game) {
    campHint.clear();
    campHelp.clear();
    if (book || mapOpen || status.collapsed || selection.open || view.job.request || view.rope.tied || build || (!campMode && (press&play::kBuild))) return false;
    const auto& state=session->state();
    const float yaw=game.camera_rig().yaw();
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
        if (press&play::kRotate) site.kind=CampKind(1+int(site.kind)%3);
        site.turn=((site.turn+scroll+int(bool(press&play::kCraft)))%24+24)%24;
        auto at=metres(site.at);
        nudge(press,at,yaw);
        site.at=play::spot(play::on_ground(terrain,at.x,at.z));
        campBlock=session->preview(proposal).text;
        if (play::in_camp(site,{bench.x,bench.y,bench.z},1.15) || play::in_camp(site,{},.90))
            campBlock="Leave the landing and rack clear";
        const bool tent=site.kind==CampKind::Tent;
        const char* name=tent ? "Ridge tent" : site.kind==CampKind::Cabin ? "Timber cabin" : "Storage chest";
        campHint=format("%s   %03d deg    /    %s",name,(360-site.turn*15)%360,
            !campBlock.empty()?campBlock.c_str():tent?"LMB   Tie frame   /   6 sticks + 2 cord":"LMB   Mark corners   /   1 stick");
        campHelp="R   Change plan      Wheel   Rotate      Arrows   Move 10 cm      K   Cancel";
        if ((press&play::kUse) && campBlock.empty()) orders.push_back(proposal);
        press=0;
        return true;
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
    if (!site || nearKit) return false;
    const auto kind=site->plan.kind;
    const bool tent=kind==CampKind::Tent, chest=kind==CampKind::Chest;
    const std::string name=tent?"Ridge tent":chest?"Storage chest":"Timber cabin";
    Order o{Do::Raise};
    o.site=site->plan;
    if (site->complete()) {
        if (tent) {
            campHint=name+"   /   Pegged down";
            campHelp=play::generated_site(site->plan.id)?"Settlement tent   /   Cannot pack up":"Backspace   Pack up tent";
        } else if (chest) {
            campHint=format("F   Open chest    /    %.1f of 120 kg",play::load_of(site->stock,{}).mass_g*.001);
        } else {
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
            campHint+=format("F   Fit %.2f m piece (%.1f L)",t.length_mm*.001,t.volume_cm3*.001);
        } else campHint+=check.text;
        campHelp=site->wood_cm3?"F   Fit a whole cut with the saw    /    Carry it or aim at it":
            "F   Fit a whole cut with the saw    /    Backspace   Reclaim stake";
    } else {
        const char* step=tent ? (site->stage==1?"Drape cloth":"Tie down corners") :
            chest?"Nail chest together":site->stage==0?"Nail frame":site->stage==1?"Nail walls":"Fix roof and door";
        const auto pre=session->preview(o);
        campHint=std::string("F   ")+step+"    /    "+(pre.ok()?(tent?"Ready":chest?"6 nails":"8 nails"):pre.text);
        campHelp=tent?"Q then B   Recipes    /    Backspace   Pack up":"F at rack   Starter nails    /    Q then B   Forge more";
    }
    if (tent && play::generated_site(site->plan.id) && (press&Cancel)) {
        press&=~Cancel;
        notify("This tent belongs to the settlement");
    } else if (!site->wood_cm3 && !play::generated_site(site->plan.id) && (press&Cancel)) {
        o.what=Do::PackCamp;
        orders.push_back(o);
        press&=~Cancel;
    } else if ((press&takeKit) && !(site->complete() && tent)) {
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
