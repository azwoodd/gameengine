#include "app/FieldAudio.hpp"
#include <SDL3/SDL.h>
#include <memory>
#include <algorithm>
#define STB_VORBIS_NO_PUSHDATA_API
#include <stb_vorbis.c>

namespace bm {
size_t FieldAudio::load(const std::filesystem::path& dir) {
    // Decode once at start. Bound each effect to three seconds, mono or stereo.
    auto read=[&](std::string name) {
        auto path=dir/(name+".ogg");
        std::error_code ec;
        if (!std::filesystem::is_regular_file(path,ec) || std::filesystem::file_size(path,ec)>2097152) return;
        std::unique_ptr<stb_vorbis,decltype(&stb_vorbis_close)> file(
            stb_vorbis_open_filename(path.string().c_str(),nullptr,nullptr),stb_vorbis_close);
        if (!file) return;
        auto info=stb_vorbis_get_info(file.get());
        if (info.channels<1 || info.channels>2 || info.sample_rate<8000 || info.sample_rate>96000) return;
        std::vector<float> pcm(info.sample_rate*info.channels*3);
        int n=stb_vorbis_get_samples_float_interleaved(file.get(),info.channels,pcm.data(),int(pcm.size()));
        if (n<=0) return;
        SDL_AudioSpec src{SDL_AUDIO_F32,info.channels,int(info.sample_rate)},dst{SDL_AUDIO_F32,1,24000};
        Uint8* bytes=nullptr;
        int size=0;
        if (!SDL_ConvertAudioSamples(&src,reinterpret_cast<Uint8*>(pcm.data()),n*info.channels*int(sizeof(float)),
                                     &dst,&bytes,&size)) return;
        auto* data=reinterpret_cast<float*>(bytes);
        if (size>0) clips[name].assign(data,data+size/sizeof(float));
        SDL_free(bytes);
    };
    for (int i=1;i<=3;++i) {
        for (auto surface:{"grass","stone","snow","wade"})
            for (auto side:{"-L","-R"}) read(std::string(surface)+side+std::to_string(i));
        for (auto event:{"chop","saw","fell","rock","swim","bite","door","lash","hammer"})
            read(std::string(event)+"-"+std::to_string(i));
    }
    return clips.size();
}
bool FieldAudio::play(std::string name,float gain) {
    auto it=clips.find(name);
    if (it==clips.end()) {
        name.back()='1';
        it=clips.find(name);
        if (it==clips.end()) return false;
    }
    voices[next++%voices.size()]={&it->second,0,gain};
    return true;
}
float FieldAudio::sample() {
    float sum=0;
    for (auto& v:voices) if (v.pcm) {
        sum+=(*v.pcm)[v.at++]*v.gain;
        if (v.at==v.pcm->size()) v.pcm=nullptr;
    }
    return sum;
}
}
