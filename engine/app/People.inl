// Included next to the field renderer's Figure type. One pose drives every equipped layer.
struct People {
    fs::path dir="D:/WorldForge/assets/people-v2";
    fs::path detailDir="D:/WorldForge/assets/people-materials-v1";
    TripJson index,details;
    void loadDetails() {
        if(fs::exists(detailDir/"index.json")) details=TripJson::parse(read_file(detailDir/"index.json",16384));
    }
    std::string bodyId(const Wardrobe& w) const {
        const std::string prefix=w.value[Wardrobe::Body]?"f":"m";
        auto candidate=prefix+std::to_string(w.baseSuit())+"_body";
        return details.contains(candidate+".skm")?candidate:prefix+"body";
    }
    bool fabrics() const { return details.contains("thread0.rgba"); }
    std::map<std::string,Figure> parts;
    std::set<std::string> broken;  // survival looks whose files failed to load this session
    std::map<std::string,std::shared_ptr<GpuMaterial>> materials;

    auto bytes(const std::string& file,size_t cap) {
        if(file.starts_with("night_") && (file.ends_with(".skm") || file.ends_with(".rgba"))) {
            const auto hash=file.substr(6,64);
            auto b=read_file(Wardrobe::catalogue()/(hash+fs::path(file).extension().string()),cap);
            require(to_hex(sha256(b))==hash,"Outfit file changed");
            return b;
        }
        const bool detail=details.contains(file);
        auto b=read_file((detail?detailDir:dir)/file,cap);
        require((detail?details:index).at(file)==to_hex(sha256(b)),"Character component hash: "+file);
        return b;
    }
    // Shape the fitted shoulder line once, in bind space. The same smooth
    // deformation on skin and cloth keeps their clearance through arm swings.
    static void slopeShoulders(SkinnedMesh& skin) {
        for (auto& v:skin.base.vertices) {
            const float x=std::abs(v.px);
            if (x<=.081f || v.py<=1.30f || v.py>=1.70f) continue;
            const float u=std::clamp((x-.081f)/.161f,0.f,1.f);
            const float h=std::clamp((v.py-1.30f)/.255f,0.f,1.f);
            const float edge=std::clamp((1.70f-v.py)/.06f,0.f,1.f);
            auto curve=[](float a){return a*a*(3-2*a);};
            auto slope=[](float a){return 6*a*(1-a);};
            float fall=.040f*curve(u)*curve(h)*curve(edge);
            if (fall==0) continue;
            // Transform shading normals by the inverse transpose of the shear.
            const float dx=std::copysign(.040f*slope(u)*curve(h)*curve(edge)/.161f,v.px);
            const float dy=.040f*curve(u)*(slope(h)*curve(edge)/.255f-curve(h)*slope(edge)/.06f);
            v.py-=fall;
            auto n=normalize(Vec3{v.nx+dx*v.ny/(1-dy),v.ny/(1-dy),v.nz});
            auto t=normalize(Vec3{v.tx,(1-dy)*v.ty-dx*v.tx,v.tz});
            v.nx=n.x; v.ny=n.y; v.nz=n.z;
            v.tx=t.x; v.ty=t.y; v.tz=t.z;
        }
    }
    Figure& piece(Renderer& r,const std::string& id) {
        auto& fig=parts[id];
        if(!fig.mesh) {
            fig.skin=parse_skm1(bytes(id+".skm",8000000));
            require(fig.skin.joint_names.size()==17,"Character rig mismatch");
            if (id.ends_with("body") || id.ends_with("day") || id.ends_with("formal") ||
                id.ends_with("double") || id.starts_with("night_")) slopeShoulders(fig.skin);
            fig.mesh=r.create_mesh(fig.skin.base,id.c_str(),true);
            if(id.ends_with("body")) {
                fig.limbs=fit_limbs(fig.skin);
                fig.palms.fit(fig.skin);
            }
        }
        return fig;
    }
    std::map<std::string,std::shared_ptr<GpuTexture>> textures;
    std::shared_ptr<GpuTexture> texture(Renderer& r,const std::string& id,unsigned size,bool normal=false) {
        auto& cached=textures[id];
        if(cached) return cached;
        DdsImage img;
        img.format=normal?DxgiFormat::R8G8B8A8_UNORM:DxgiFormat::R8G8B8A8_UNORM_SRGB;
        img.width=img.height=size;
        size_t count=0;
        for(unsigned n=size;n;n/=2) {
            img.mips.push_back({n,n,count,4*n*n,4*n});
            count+=4*n*n;
        }
        img.data=bytes(id+".rgba",count);
        require(img.data.size()==count,"Character mip chain");
        cached=r.create_texture(img,id,0);
        return cached;
    }
    const GpuMaterial* material(Renderer& r,const std::string& id,unsigned size,int type,int dye=-1,int textile=-1) {
        auto& cached=materials[id+":"+std::to_string(dye)+":"+std::to_string(textile)];
        if(!cached) {
            MaterialDef mat;
            mat.roughness=type==1?.55f:type==2?.22f:type==3?.67f:.94f;
            if(type==3) { mat.alpha=AlphaMode::Mask; mat.alpha_cutoff=id=="locks"?.54f:id.starts_with("eyebrow")?.47f:.29f; }
            if(dye>=0) {
                static constexpr float tint[][3]={{.42f,.67f,1.18f},{1.42f,.31f,.27f},{1.8f,1.44f,.98f},
                    {.62f,.81f,.41f},{2.15f,2.02f,1.73f},{.86f,.49f,.31f},{.45f,.44f,.43f},
                    {.88f,.94f,1.f},{.92f,.41f,.68f},{1.42f,.62f,.32f}};
                for(int i=0;i<3;++i) mat.base_color[i]=tint[dye][i];
            }
            auto source=id.starts_with("tailor_")?id.substr(7):id;
            auto normal=index.contains(source+"_n.rgba")?texture(r,source+"_n",1024,true):nullptr;
            if(type==3) {
                mat.roughness=.88f;
                if(id.starts_with("eyebrow")) {
                    mat.base_color[0]=.60f;mat.base_color[1]=.42f;mat.base_color[2]=.32f;
                }
            }
            std::shared_ptr<GpuTexture> detail;
            if(textile>=0) detail=texture(r,"thread"+std::to_string(textile),1024,true);
            else if(details.contains(id+"_s.rgba")) detail=texture(r,id+"_s",1024,true);
            cached=r.create_material(mat,texture(r,id,size),normal,detail);
        }
        return cached.get();
    }
    // Real fabric over a pattern-space base: the scan rides in the ORM slot, as in the fabric pack.
    const GpuMaterial* scanned(Renderer& r,const Wardrobe::Garment& g) {
        auto& cached=materials["scan:"+g.base+":"+g.detail];
        if(!cached) {
            MaterialDef mat;
            mat.roughness=.9f;
            cached=r.create_material(mat,texture(r,"night_"+g.base,1024),nullptr,texture(r,"night_"+g.detail,1024,true));
        }
        return cached.get();
    }
    // Secondary motion for loose cloth. One damped spring per person, driven by the body's own
    // movement and the weather's wind, applied after skinning. Cheap enough for any machine.
    struct Cloth {
        float windStrength=0,windTime=0;
        Vec3 last{},speed{},offset{},drift{};
        double seen=-1;
        float clock=0;
        Vec3 world{};  // this frame's swing in world space, metres at full freedom
        void step(const Mat4& m) {
            const double now=std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
            const Vec3 at{m.m[3][0],m.m[3][1],m.m[3][2]};
            const float dt=seen<0?0.f:float(std::min(.1,now-seen));
            if (seen>=0 && dt<.001f) return;  // drawn twice in one frame
            seen=now;
            if (dt<=0 || length(at-last)>3.f) { last=at; speed=offset=drift={}; world={}; return; }
            const Vec3 v=(at-last)/dt;
            last=at;
            const Vec3 before=speed;
            speed=speed+(v-speed)*std::min(1.f,dt*14.f);
            Vec3 accel=(speed-before)/dt;
            accel.y=0;
            clock+=dt;
            const float gust=.55f+.3f*std::sin(windTime*1.9f)+.15f*std::sin(windTime*4.3f+1.f);
            Vec3 target=Vec3{1,0,.39f}*(.05f*windStrength*gust)-Vec3{speed.x,0,speed.z}*.02f;
            const Vec3 force=(target-offset)*60.f-drift*7.f-accel*.9f;
            drift=drift+force*dt;
            offset=offset+drift*dt;
            offset.y=0;
            const float reach=length(offset);
            if (reach>.14f) offset=offset*(.14f/reach);
            world=offset;
        }
        // Freedom per vertex from the rest pose: the hem below the hips, the back of an unworn hood,
        // the lower half of a long skirt. Arms and legs keep following their bones.
        static std::vector<float> freedom(const SkinnedMesh& s,bool skirt) {
            std::vector<float> out(s.base.vertices.size(),0.f);
            auto ease=[](float t){ t=std::clamp(t,0.f,1.f); return t*t*(3-2*t); };
            for (size_t i=0;i<out.size();++i) {
                const auto& v=s.base.vertices[i];
                const int j=s.joints[i][0];
                if (skirt) { out[i]=.8f*ease((.98f-v.py)/.55f); continue; }
                if (j>=5 && j<=10) continue;
                float a=ease((1.03f-v.py)/.2f);
                if (v.py>1.42f && v.pz>.02f) a=std::max(a,.45f*ease((v.py-1.40f)/.15f));
                out[i]=a;
            }
            return out;
        }
        void hang(Figure& part,const Mat4& m,bool skirt,float amount) {
            if (part.loose.size()!=part.skin.base.vertices.size()) {
                part.loose=freedom(part.skin,skirt);
                for (auto& f:part.loose) f*=amount;
            }
            // World swing into the model's own axes (row-vector matrices, uniform scale).
            const Vec3 ax{m.m[0][0],m.m[0][1],m.m[0][2]},ay{m.m[1][0],m.m[1][1],m.m[1][2]},az{m.m[2][0],m.m[2][1],m.m[2][2]};
            const float s2=std::max(1e-6f,dot(ax,ax));
            part.swing={dot(world,ax)/s2,dot(world,ay)/s2,dot(world,az)/s2};
            part.flutter=.006f*std::clamp(windStrength,0.f,2.f)+.06f*length(world);
            part.clock=clock;
        }
    } cloth;
    void viewHands(Renderer& r,const Wardrobe& w,FieldGlove& hands,Figure& body) {
        if(hands.fitted!=&body.skin) hands.bare(r,body.skin,body.palms);
        std::string prefix=w.value[Wardrobe::Body]?"f":"m";
        int tone=w.value[Wardrobe::Skin];
        if(tone>=12 && !details.contains(prefix+"skin"+std::to_string(tone)+".rgba")) tone-=2;
        int suit=w.baseSuit();
        auto cut=prefix+(suit==2?"double":suit?"formal":"day");
        if(details.contains("sleeve.rgba")) cut="sleeve";
        hands.slots={material(r,prefix+"skin"+std::to_string(tone),tone>=10?2048:1024,1),
                     material(r,cut,1024,4,w.value[Wardrobe::Coat])};
    }
    void draw(Renderer& r,const Wardrobe& w,const std::vector<Mat4>& pose,Mat4 world,int grip,float curl) {
        const bool woman=w.value[Wardrobe::Body]!=0;
        cloth.step(world);
        const std::string prefix=woman?"f":"m";
        auto layer=[&](std::string mesh,std::string tex,unsigned size,int type,int dye=-1,int lower=-1,std::string generated={}) {
            const bool fitted=details.contains("cut_"+prefix+mesh+".skm");
            auto id=generated.empty()?(fitted?"cut_":"")+prefix+mesh:"night_"+generated;
            auto& part=piece(r,mesh=="body"?bodyId(w):id);
            part.pose=pose;
            part.surface=float((w.open?20:10)+type);
            if(!generated.empty() && details.contains("tailor_"+tex+".rgba")) tex="tailor_"+tex;
            if(type==3 && !mesh.starts_with("eyebrow") && mesh!="lashes") part.surface+=.25f;
            const int textile=!fabrics()?-1:type==4?w.value[Wardrobe::Weave]:mesh=="shoes"?5:-1;
            if(textile>=0) part.surface=(w.open?24.5f:14.5f)+.1f*textile;
            else if(type==4) part.surface+=.1f*w.value[Wardrobe::Weave];
            else if(type==5) part.surface+=.2f;
            else if(type==1 && details.contains(tex+"_s.rgba")) part.surface+=.1f;
            part.slots={material(r,tex,size,type,dye,textile)};
            if(part.skin.base.material_slots.size()==2) part.slots.push_back(material(r,tex,size,type,lower,textile));
            if(mesh=="body") part.palms.flex(part.skin,grip,curl);
            if(mesh=="skirt") cloth.hang(part,world,true,1.f);
            part.draw(r,world,!w.open);
        };
        int tone=w.value[Wardrobe::Skin];
        if(tone>=12 && !details.contains(prefix+"skin"+std::to_string(tone)+".rgba")) tone-=2;
        layer("body",prefix+"skin"+std::to_string(tone),tone>=10?2048:1024,1);
        layer("eyes_hd",w.name(Wardrobe::Eyes)+"_eye",256,2);
        // The original lash cards cross the entire iris on this retarget.
        // The eyelids already have their own line in the face atlas.
        auto brow=w.name(Wardrobe::Brows),hair=w.name(Wardrobe::Hair);
        layer(brow,brow,512,3);
        if(w.value[Wardrobe::Hat]) layer("hat",prefix+"hat",512,5);
        else if(hair!="none") {
            auto colour=details.contains("fibre_"+hair+".rgba")?"fibre_"+hair:hair;
            layer(hair,colour,colour==hair?512:1024,3);
            if(details.contains(prefix+hair+"_locks.skm")) layer(hair+"_locks","locks",512,3);
        }
        if(!woman && w.value[Wardrobe::Facial]) {
            std::string style=w.value[Wardrobe::Facial]==1?"scruff":w.value[Wardrobe::Facial]==2?"beard":"moustache";
            layer(style,prefix+style,512,3);
        }
        auto look=w.selected();
        bool sewn=look && !look->garments.empty() && !broken.contains(look->title);
        if(sewn) try {
            for(const auto& g:look->garments) {
                auto& part=piece(r,"night_"+g.mesh);
                part.pose=pose;
                part.surface=(w.open?26.f:16.f)+.1f*float(g.kind);
                part.slots={scanned(r,g)};
                if(g.loose) cloth.hang(part,world,false,1.f);
                part.draw(r,world,!w.open);
            }
        } catch(const std::exception& e) {
            // A damaged or missing garment file must never stop the game: wear the tailored cut instead.
            BM_ERROR("Survival look %s unavailable: %s",look->title.c_str(),e.what());
            broken.insert(look->title);
            sewn=false;
        }
        if(!sewn) {
            int suit=w.baseSuit();
            std::string cut=suit==2?"double":suit?"formal":"day";
            layer(cut,prefix+cut,1024,4,w.value[Wardrobe::Coat],w.value[Wardrobe::Lower],look?look->upper:"");
            if(woman && suit!=1) layer("skirt","fskirt",1024,4,w.value[Wardrobe::Lower],-1,look?look->skirt:"");
        }
        layer("shoes",prefix+"shoes",1024,5);
    }
};
