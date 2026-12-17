#pragma once
#include "app/CoastalShelf.hpp"
namespace bm {
// Keep these directional components in sync with CoastWave in Shaders.hpp.
inline float oceanSwell(float d,float phase,float x,float z,float column) {
    float coastalTrain=CoastalShelf::swell(d,phase,x,z,column);
    float sea=std::clamp((column-1.4f)/3.8f,0.f,1.f);
    sea=sea*sea*(3.f-2.f*sea);
    // Spread energy over independent directions and wavelengths offshore.
    // Fixed integer frequencies close across the 100 second clock wrap.
    float longSet=.31f*std::sin(.123f*d+.097f*z+20*phase+1.1f)
                 +.265f*std::sin(.185f*d-.119f*z+23*phase+3.8f)
                 +.218f*std::sin(.281f*d+.158f*z+28*phase+5.1f)
                 +.165f*std::sin(.208f*d-.314f*z+31*phase+.3f);
    float shortSet=.137f*std::sin(.396f*d+.269f*z+35*phase+1.7f)
                  +.112f*std::sin(.53f*d-.23f*z+38*phase+4.2f)
                  +.097f*std::sin(.28f*d+.643f*z+42*phase+3.3f)
                  +.063f*std::sin(.87f*d-.46f*z+49*phase+5.9f);
    float mixed=longSet+shortSet;
    return coastalTrain*(1.f-.76f*sea)+sea*(mixed+.24f*(mixed*mixed-.16f));
}
} // namespace bm
