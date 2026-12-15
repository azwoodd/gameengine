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
    std::map<std::string,std::shared_ptr<GpuMaterial>> materials;

    auto bytes(const std::string& file,size_t cap) {
        if(file.starts_with("night_") && file.ends_with(".skm")) {
            const auto hash=file.substr(6,64);
            auto b=read_file(Wardrobe::catalogue()/(hash+".skm"),cap);
            require(to_hex(sha256(b))==hash,"Outfit file changed");
            return b;
        }
        const bool detail=details.contains(file);
        auto b=read_file((detail?detailDir:dir)/file,cap);
        require((detail?details:index).at(file)==to_hex(sha256(b)),"Character component hash: "+file);
        return b;
    }
    Figure& piece(Renderer& r,const std::string& id) {
        auto& fig=parts[id];
        if(!fig.mesh) {
            fig.skin=parse_skm1(bytes(id+".skm",8000000));
            require(fig.skin.joint_names.size()==17,"Character rig mismatch");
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
        int suit=w.baseSuit();
        std::string cut=suit==2?"double":suit?"formal":"day";
        auto look=w.selected();
        layer(cut,prefix+cut,1024,4,w.value[Wardrobe::Coat],w.value[Wardrobe::Lower],look?look->upper:"");
        if(woman && suit!=1) layer("skirt","fskirt",1024,4,w.value[Wardrobe::Lower],-1,look?look->skirt:"");
        layer("shoes",prefix+"shoes",1024,5);
    }
};
