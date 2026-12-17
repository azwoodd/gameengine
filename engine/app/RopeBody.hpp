// A rope that hangs, drags and drapes. It knows nothing about trees, timber or animals: the caller hands in
// "push", which answers how far a short thick line has to move to leave whatever is solid there. That is the
// physics world for things and the fitted limbs of a skinned figure for living ones, so whatever is added to
// either later stops a rope as well.
#pragma once
#include "anim/SkinnedMesh.hpp"
#include "core/Math.hpp"
#include <algorithm>
#include <cmath>
#include <map>
#include <vector>

namespace bm {
// Nearest points of two segments. Returns p - q, from the second towards the first.
inline DVec3 segment_gap(const DVec3& a,const DVec3& b,const DVec3& c,const DVec3& d,double& s,double& t) {
    const auto u=b-a,v=d-c,w=a-c;
    const double A=dot(u,u),B=dot(u,v),C=dot(v,v),D=dot(u,w),E=dot(v,w),den=A*C-B*B;
    s=den>1e-12?std::clamp((B*E-C*D)/den,0.,1.):0;
    t=C>1e-12?(B*s+E)/C:0;
    if (t<0) t=0,s=A>1e-12?std::clamp(-D/A,0.,1.):0;
    else if (t>1) t=1,s=A>1e-12?std::clamp((B-D)/A,0.,1.):0;
    return a+u*s-c-v*t;
}

// A capsule with a different radius at each end, fitted to the skin that follows one joint.
struct Limb { int joint=0; Vec3 a,b; float ra=0,rb=0; };
// `along` and `side` turn with the limb, so a thing stuck in it can stay where it is.
struct PosedLimb { DVec3 a,b,mid; double ra=0,rb=0,reach=0; Vec3 along{0,1,0},side{1,0,0}; };

// Works for any skinned figure in its rest pose. Joints that move next to no skin are left out.
inline std::vector<Limb> fit_limbs(const SkinnedMesh& skin) {
    std::map<int,std::vector<Vec3>> parts;
    for (size_t i=0;i<skin.base.vertices.size();++i) {
        int best=0;
        for (int k=1;k<4;++k) if (skin.weights[i][k]>skin.weights[i][best]) best=k;
        const auto& v=skin.base.vertices[i];
        parts[skin.joints[i][best]].push_back({v.px,v.py,v.pz});
    }
    std::vector<Limb> out;
    for (auto& [joint,points]:parts) {
        if (points.size()<24) continue;
        Vec3 mid{};
        for (auto p:points) mid+=p;
        mid=mid*(1.f/points.size());
        float c[3][3]{};
        for (auto p:points) {
            const float d[3]={p.x-mid.x,p.y-mid.y,p.z-mid.z};
            for (int i=0;i<3;++i) for (int j=0;j<3;++j) c[i][j]+=d[i]*d[j];
        }
        Vec3 axis{.31f,.83f,.47f};
        for (int i=0;i<40;++i) {
            axis={c[0][0]*axis.x+c[0][1]*axis.y+c[0][2]*axis.z,c[1][0]*axis.x+c[1][1]*axis.y+c[1][2]*axis.z,
                  c[2][0]*axis.x+c[2][1]*axis.y+c[2][2]*axis.z};
            const float size=length(axis);
            if (size<1e-12f) { axis={0,1,0}; break; }
            axis=axis*(1.f/size);
        }
        std::vector<float> along;
        for (auto p:points) along.push_back(dot(p-mid,axis));
        auto sorted=along;
        std::sort(sorted.begin(),sorted.end());
        const float lo=sorted[sorted.size()/40],hi=sorted[sorted.size()-1-sorted.size()/40];
        // The thickness of each half. Nine points in ten lie inside.
        auto thick=[&](bool far) {
            std::vector<float> r;
            for (size_t i=0;i<points.size();++i)
                if ((along[i]>(lo+hi)*.5f)==far) r.push_back(length(points[i]-mid-axis*along[i]));
            if (r.empty()) return 0.f;
            std::nth_element(r.begin(),r.begin()+std::ptrdiff_t(r.size()*9/10),r.end());
            return r[r.size()*9/10];
        };
        float ra=thick(false),rb=thick(true);
        if (ra<=0) ra=rb;
        if (rb<=0) rb=ra;
        if (std::max(ra,rb)<.014f) continue;
        const float half=(hi-lo)*.5f,centre=(hi+lo)*.5f;
        const float a=centre-std::max(0.f,half-ra),b=centre+std::max(0.f,half-rb);
        out.push_back({joint,mid+axis*a,mid+axis*b,ra,rb});
    }
    return out;
}

class RopeBody {
public:
    std::vector<DVec3> p;
    std::vector<DVec3> drawn;  // the same with the turns it is wound in laid exactly on what they go round
    double clock=-1,length_now=0,turned=0;
    mutable double deepest=0,fastest=0;  // for checks: in any frame since they were last read, see Expedition::ropeReport
    bool laid=false;   // laid afresh this step, because it is new or an end was put somewhere else
    bool slips=false;  // hung up on something its own way does not go round: it is being laid back along that way

    // Floor: height of the ground at x,z. Push: bool(a,b,radius,DVec3& out) as above. `start` and `end` hold the
    // ends. The rope is `want` long and pays out up to `most` when it has to go round something.
    // `path` is the shortest way it can take, ends included. Wound more than a quarter turn it grips there: the
    // turns stay where they are and only the two ends hang.
    template<class Floor,class Push>
    void step(double time,DVec3 start,DVec3 end,double want,double most,double radius,Floor&& floor,Push&& push,
              const std::vector<DVec3>& path={}) {
        const size_t count=p.empty()?size_t(std::clamp(int(std::ceil(most/.12)),8,72))+1:p.size();
        // An end that leaps further than anything walks or gallops in the time was put there, not carried: the rope
        // is laid afresh rather than dragged across.
        const double leap=clock<0?0:std::max(.75,30*(time-clock));
        const bool fresh=p.empty() || clock<0 || time<clock || time-clock>1. ||
            length(p.front()-start)>leap || length(p.back()-end)>leap;
        laid=fresh;
        double dt=fresh?0:time-clock;
        clock=time;
        if (fresh) {
            lay(count,start,end,want,path);
            length_now=std::max(want,length(end-start));
            dt=.45;  // let it settle before it is first seen
            grip_=0; snag_=0; slips=false;
            due_=length_now;
        }
        if (dt<=0) { p.front()=start; p.back()=end; trace(); return; }
        const auto from=p.front(),to=p.back();
        wind(path);
        double taut=length(end-start);
        if (path.size()>2) {
            taut=0;
            for (size_t i=1;i<path.size();++i) taut+=length(path[i]-path[i-1]);
        }
        // Drawn tight it lies along its shortest way, however little it is bent there.
        const bool grips=turned>1.6 || (turned>.25 && want-taut<(grip_>0?.2:.1));
        grip_=std::clamp(grip_+(grips?fresh?1.:dt*5:-dt*5),0.,1.);
        length_now=std::max(length_now,taut+.01);  // any shorter and it could only go through what it lies round
        const int steps=std::clamp(int(std::ceil(dt*90)),1,fresh?40:9);
        const double h=dt/steps;
        for (int i=1;i<=steps;++i) {
            const double u=double(i)/steps;
            substep(from+(start-from)*u,to+(end-to)*u,h,radius,floor,push);
        }
        double size=0;
        for (size_t i=1;i<p.size();++i) size+=length(p[i]-p[i-1]);
        // As long as it would be by now with nothing to hold it. Spare rope takes a moment to be gathered in.
        due_=std::max(due_,taut+.01);
        due_+=(want-due_)*std::min(1.,dt*1.5);
        const double over=size-std::max(taut,due_);
        if (!slips) snag_=over>.45?snag_+dt:0;
        if (snag_>.3) slips=true;
        if (slips) {  // as a flick of the hand frees it. The way itself is clear of everything solid.
            const auto loose=p;
            lay(count,start,end,std::max(taut,want),path);
            // It is on it when the time is up, however far the ends went meanwhile. Only when its way changed in
            // the last moment does it take longer: nothing is ever seen to jump.
            const double left=std::max(dt,.6-std::max(snag_,.3)),reach=9*dt;
            double behind=0;
            for (size_t i=0;i<count;++i) {
                const auto go=p[i]-loose[i];
                const double far=length(go),now=std::min(far*(dt/left),reach);
                if (i && i+1<count) behind=std::max(behind,far-now);
                if (far>1e-9 && i && i+1<count) p[i]=loose[i]+go*(now/far);
            }
            was_=p;
            size=0;
            for (size_t i=1;i<count;++i) size+=length(p[i]-p[i-1]);
            length_now=std::max({taut+.01,want,size});  // no shorter than it lies, or the next moment would snatch it in
            if (snag_=std::max(snag_,.3)+dt;(snag_>.6 && behind<.03) || snag_>1.5) slips=false,snag_=0;
        }
        // Pay out when it is drawn tight round something, take it in again when there is spare. Where it grips what
        // it is wound round its length is known, and being pushed about by the load or a body does not draw out more.
        if (size>length_now*1.02 && !slips && grip_<=0) length_now=std::min(std::max(most,taut+.01),size);
        else length_now+=(want-length_now)*std::min(1.,dt*1.5);
        trace();
    }

private:
    std::vector<DVec3> was_;
    std::vector<double> ground_;
    std::vector<DVec3> turns_;      // smooth, close together
    std::vector<double> at_;        // how far along them each is
    double grip_=0,first_=0;        // rope before the turns
    double snag_=0,due_=0;
    std::vector<char> held_;

    void wind(const std::vector<DVec3>& path) {
        turned=0;
        for (size_t i=1;i+1<path.size();++i) {
            const auto in=path[i]-path[i-1],out=path[i+1]-path[i];
            if (const double s=length(in)*length(out);s>1e-12) turned+=std::acos(std::clamp(dot(in,out)/s,-1.,1.));
        }
        if (path.size()<4) { if (path.size()<3) turned=0; if (grip_<=0) turns_.clear(),at_.clear(); return; }
        turns_.clear(); at_.clear();
        for (size_t i=1;i+2<path.size();++i) {  // a curve through the points, so a turn is round and not a polygon
            const auto &a=path[i],&b=path[i+1];
            const double gap=length(b-a);
            // Only neighbours on the same turn shape it. The long ways off it at each end do not.
            const auto lead=length(a-path[i-1]),trail=length(path[i+2]-b);
            const auto u=i>1?(b-path[i-1])*(gap/std::max(1e-9,lead+gap)):b-a;
            const auto v=i+3<path.size()?(path[i+2]-a)*(gap/std::max(1e-9,trail+gap)):b-a;
            const int cuts=std::clamp(int(gap/.025),1,8);
            for (int k=0;k<cuts;++k) {
                const double t=double(k)/cuts,t2=t*t,t3=t2*t;
                turns_.push_back(a*(2*t3-3*t2+1)+u*(t3-2*t2+t)+b*(3*t2-2*t3)+v*(t3-t2));
            }
        }
        turns_.push_back(path[path.size()-2]);
        at_.assign(turns_.size(),0.);
        for (size_t i=1;i<turns_.size();++i) at_[i]=at_[i-1]+length(turns_[i]-turns_[i-1]);
    }
    DVec3 turn(double s) const {
        size_t k=size_t(std::upper_bound(at_.begin(),at_.end(),s)-at_.begin());
        k=std::clamp<size_t>(k,1,at_.size()-1);
        const double gap=at_[k]-at_[k-1];
        return turns_[k-1]+(turns_[k]-turns_[k-1])*(gap>1e-9?std::clamp((s-at_[k-1])/gap,0.,1.):0.);
    }
    // Which points lie on the turns this moment, and how much rope hangs before them.
    void grip(DVec3 start,DVec3 end) {
        held_.assign(p.size(),0);
        if (grip_<=0 || turns_.size()<2) return;
        const double a=length(turns_.front()-start),b=length(end-turns_.back()),core=at_.back();
        const double total=std::max(length_now,a+core+b),spare=total-a-core-b,rest=total/(p.size()-1);
        first_=a+spare*a/std::max(1e-6,a+b);
        for (size_t i=1;i+1<p.size();++i) if (const double s=i*rest-first_;s>=0 && s<=core) held_[i]=1;
    }
    void trace() {
        if (grip_<=0 || turns_.size()<2 || held_.size()!=p.size()) { drawn=p; return; }
        const auto a=std::find(held_.begin(),held_.end(),1);
        const auto b=std::find(held_.rbegin(),held_.rend(),1);
        // Between two points the turns may hold none of them: then they go where the rope before them ends.
        size_t i=size_t(a-held_.begin()),j=size_t(held_.rend()-b);
        if (a==held_.end()) {
            const double rest=std::max(1e-9,length_now/(p.size()-1));
            i=j=std::clamp<size_t>(size_t(first_/rest)+1,1,p.size()-1);
        }
        drawn.assign(p.begin(),p.begin()+std::ptrdiff_t(i));
        // While it takes hold it goes over from where the rope is. A straight line between its ends would lead
        // through what it lies round.
        const size_t last=std::min(j,p.size()-1);
        std::vector<double> far{0};
        for (size_t k=i;k<=last;++k) far.push_back(far.back()+length(p[k]-p[k-1]));
        for (size_t k=0,m=1;k<turns_.size();++k) {
            if (grip_>=1) { drawn.push_back(turns_[k]); continue; }
            const double s=far.back()*(at_[k]/std::max(1e-9,at_.back()));
            while (m+1<far.size() && far[m]<s) ++m;
            const double gap=far[m]-far[m-1];
            const auto loose=p[i+m-2]+(p[i+m-1]-p[i+m-2])*(gap>1e-9?std::clamp((s-far[m-1])/gap,0.,1.):0.);
            drawn.push_back(loose+(turns_[k]-loose)*grip_);
        }
        drawn.insert(drawn.end(),p.begin()+std::ptrdiff_t(j),p.end());
    }

    void lay(size_t count,DVec3 start,DVec3 end,double want,const std::vector<DVec3>& path) {
        std::vector<DVec3> line{start};
        for (size_t i=1;i+1<path.size();++i) line.push_back(path[i]);
        line.push_back(end);
        double total=0;
        for (size_t i=1;i<line.size();++i) total+=length(line[i]-line[i-1]);
        const double sag=std::sqrt(std::max(0.,.375*total*(want-total)));
        p.clear();
        for (size_t i=0;i<count;++i) {
            const double u=double(i)/(count-1);
            double at=u*total;
            size_t k=1;
            while (k+1<line.size() && at>length(line[k]-line[k-1])) at-=length(line[k]-line[k-1]),++k;
            const double size=length(line[k]-line[k-1]);
            p.push_back(line[k-1]+(line[k]-line[k-1])*(size>1e-9?std::min(1.,at/size):0)-DVec3{0,4*u*(1-u)*sag,0});
        }
        was_=p;
    }
    template<class Floor,class Push>
    void substep(DVec3 start,DVec3 end,double h,double radius,Floor& floor,Push& push) {
        const size_t n=p.size();
        const double rest=length_now/(n-1),damp=std::pow(.22,h);
        ground_.resize(n);
        grip(start,end);
        const double hold=std::min(1.,h*18+(grip_>=1?.2:0));
        for (size_t i=1;i+1<n;++i) {
            if (held_[i]) {
                p[i]=was_[i]=p[i]+(turn(i*(std::max(length_now,first_+at_.back())/(n-1))-first_)-p[i])*hold;
                ground_[i]=-1e18;
                continue;
            }
            auto v=(p[i]-was_[i])*damp;
            if (const double s=length(v);s>14*h) v=v*(14*h/s);
            was_[i]=p[i];
            p[i]=p[i]+v-DVec3{0,9.81*h*h,0};
            ground_[i]=floor(p[i].x,p[i].z)+radius;
        }
        for (int round=0;round<4;++round) {
            for (int k=0;k<7;++k) {
                p.front()=start; p.back()=end;
                for (size_t i=1;i<n;++i) pull(i-1,i,rest,true);
                for (size_t i=n-1;i>0;--i) pull(i-1,i,rest,true);
                for (size_t i=2;i<n;++i) pull(i-2,i,rest*1.5,false);  // it does not fold flat on itself
            }
            p.front()=start; p.back()=end;
            for (size_t i=0;i+1<n;++i) {
                DVec3 out;
                if (!push(p[i],p[i+1],radius,out)) continue;
                for (size_t j:{i,i+1}) if (j && j+1<n && !held_[j]) {
                    p[j]=p[j]+out;
                    was_[j]=was_[j]+out+(p[j]-was_[j]-out)*.35;  // it rubs
                }
            }
            for (size_t i=1;i+1<n;++i) if (p[i].y<ground_[i]) {
                p[i].y=ground_[i];
                was_[i]=was_[i]+(p[i]-was_[i])*.5;
            }
        }
    }
    void pull(size_t i,size_t j,double rest,bool shorten) {
        const auto d=p[j]-p[i];
        const double size=length(d);
        if (size<1e-9 || (shorten?size<=rest:size>=rest)) return;
        const bool a=i>0 && !held_[i],b=j+1<p.size() && !held_[j];
        const auto move=d*((size-rest)/size*(a && b?.5:1.)*(shorten?1.:.18));
        if (a) p[i]=p[i]+move;
        if (b) p[j]=p[j]-move;
    }
};
} // namespace bm
