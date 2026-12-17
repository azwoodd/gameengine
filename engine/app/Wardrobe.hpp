#pragma once
#include "core/Core.hpp"
#include <array>
#include <algorithm>

namespace bm {
struct Wardrobe {
    enum Row { Body, Skin, Hair, Brows, Eyes, Outfit, Coat, Lower, Weave, Facial, Hat, Count };
    static constexpr const char* titles[]={"Body","Skin","Hair","Brows","Eyes","Outfit","Top colour","Lower colour","Weave","Facial hair","Hat"};
    static constexpr const char* colours[]={"indigo","madder","oat","moss","cream","umber","charcoal","slate","plum","rust"};
    static constexpr const char* weaves[]={"linen","denim","herringbone","hessian","gingham"};
    static constexpr const char* eyes[]={"blue","bluegreen","brown","brownlight","deepblue","green","grey","ice","lightblue"};
    static constexpr const char* hair[]={"short01","short02","short03","short04","afro01","bob01","bob02","braid01","ponytail01","long01","none"};
    static constexpr const char* tones[]={"Mature 1","Mature 2","Mature 3","Older 1","Older 2","Older 3","Young 1","Young 2","Young 3","Young 4","Portrait 1","Portrait 2","Sun & freckles","Weathered"};
    std::array<uint8_t,Count> value={0,10,1,3,6,0,7,5,2,0,0}, prior=value;
    fs::path path;
    // A sewn survival piece: its own mesh, a base texture in pattern space and a real fabric scan
    // tiled at its measured size (shader kind). Loose pieces sway with the body and the wind.
    struct Garment { std::string mesh, base, detail; int kind=0; bool loose=false; };
    struct Look {
        std::string title, upper, skirt;
        int suit, coat, lower, weave, hat;
        std::vector<Garment> garments{};  // drawn instead of the tailored cut when present
        bool starter=false;
    };
    static fs::path catalogue() {return "D:/WorldForge/assets/wardrobe-v1";}
    std::vector<Look> looks[2];
    void loadLooks();
    void loadSurvival();
    // A new traveller starts in the first survival look when one is installed.
    void starter() {
        const auto& options=looks[value[Body]!=0];
        for(size_t k=0;k<options.size();++k) if(options[k].starter) {
            value[Outfit]=uint8_t(3+k);
            value[Coat]=uint8_t(options[k].coat); value[Lower]=uint8_t(options[k].lower);
            value[Weave]=uint8_t(options[k].weave); value[Hat]=uint8_t(options[k].hat);
            return;
        }
    }
    const Look* selected() const {
        const auto& options=looks[value[Body]!=0];
        int k=int(value[Outfit])-3;
        return k>=0 && k<int(options.size())?&options[k]:nullptr;
    }
    int baseSuit() const { return selected()?selected()->suit:value[Outfit]; }
    int row=0;
    bool open=false,available=false,error=false,closeup=false;
    float turn=.23f;

    int limit(int i) const {
        constexpr int counts[]={2,14,11,12,9,3,10,10,5,4,2};
        if(i==Outfit) return 3+int(looks[value[Body]!=0].size());
        return i==Facial && value[Body]?1:counts[i];
    }
    void edit(int step) {
        value[row]=uint8_t((value[row]+step+limit(row))%limit(row));
        if(value[Facial]>=limit(Facial)) value[Facial]=0;
        if(row==Body) {
            value[Hair]=value[Body]?8:1;
            if(value[Outfit]>=limit(Outfit)) value[Outfit]=0;
        }
        if(row==Outfit || row==Body) if(const auto* look=selected()) {
            value[Coat]=uint8_t(look->coat); value[Lower]=uint8_t(look->lower);
            value[Weave]=uint8_t(look->weave); value[Hat]=uint8_t(look->hat);
        }
    }
    std::string name(int i) const {
        int v=value[i];
        switch(i) {
        case Body: return v?"Female":"Male";
        case Skin: return v==12?(value[Body]?"Freckles":"Bronze"):tones[v];
        case Hair: return hair[v];
        case Brows: return "eyebrow0"+std::to_string(101+v).substr(1);
        case Eyes: return eyes[v];
        case Facial: return v==1?"Scruff":v==2?"Beard":v==3?"Moustache":"None";
        case Hat: return v?"Felt hat":"None";
        case Outfit:
            if(const auto* look=selected()) return look->title;
            if(value[Body]) return v==2?"Jacket and skirt":v?"Tailored suit":"Blouse and skirt";
            return v==2?"Double breasted":v?"Town suit":"Work shirt";
        case Weave: return weaves[v];
        default: return colours[v];
        }
    }
    void load(const fs::path& saves) {
        loadLooks();
        path=saves/"appearance-v1.bin";
        auto defaults=value;
        try {
            if(!fs::exists(path)) { starter(); return; }
            auto bytes=read_file(path,Count);
            if(bytes.size()!=Count && bytes.size()!=9) return;
            if(bytes.size()==9) value[Facial]=0;
            std::copy(bytes.begin(),bytes.end(),value.begin());
            // A missing optional collection must not reset the saved face.
            if(value[Outfit]>=limit(Outfit)) value[Outfit]=0;
            for(int i=0;i<Count;++i) if(value[i]>=limit(i)) { value=defaults; break; }
        } catch(const std::exception&) { value=defaults; }
    }
    void apply() {
        try { write_file_atomic(path,ByteSpan(value.data(),value.size())); open=false; }
        catch(const std::exception&) { error=true; }
    }
};
}
