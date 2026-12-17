// HLSL sources, compiled by Diligent for D3D11/D3D12 (native) and Vulkan (HLSL -> SPIR-V).
// Conventions: camera-relative world space (runtime axes), reversed-Z main depth, standard-Z shadows.
#pragma once

namespace bm::shaders {

inline constexpr const char* kCommon = R"(
cbuffer cbFrame
{
    float4x4 g_ViewProj;
    float4x4 g_ShadowViewProj[3];
    float4   g_CascadeEnd;      // view-space depth where each cascade ends
    float4   g_SunDir;          // xyz: direction towards the sun, w: sun intensity
    float4   g_SunColor;        // rgb sun colour, w: night lights factor (0 day .. 1 night)
    float4   g_SkyZenith;
    float4   g_SkyHorizon;
    float4   g_Ground;
    float4   g_Params;          // x: time s, y: exposure, z: shadow texel (uv), w: fog density
    float4   g_ViewForward;     // xyz camera forward, w: camera world height (m)
    float4   g_Params2;         // x: ambient scale, y: debug view mode, z: water time, w: shadow strength
    float4   g_LightCount;      // V1.2: x = number of point lights (street lamps)
    float4   g_LightPos[32];    // xyz camera-relative position, w radius (m)
    float4   g_LightColor[32];  // rgb colour x intensity
    float4   g_LightDir[32];    // xyz spot direction, w cos outer angle (< -1: point light)
    float4   g_CameraPos;       // xyz camera position in metres, w 0 for an expedition, 1 otherwise
    float4   g_Snow;            // x cover, y number of recent impressions
    float4   g_SnowMarks[32];   // metres in the landing's horizontal frame
    float4   g_Weather;         // V1.4: x wetness 0..1, y shadow cascade blend band (fraction of a cascade, 0 = off)
                                // V1.5: z 1 = base terrain world, seen for kilometres
    int4     g_WaterOrigin;
    uint4    g_WaterMask[32];
};

static const float PI = 3.14159265;

// Same world-space phase as CoastalShelf::swell. Evaluate continuously in
// the pixel pass for the foam and slopes between displaced mesh vertices.
float CoastWave(float d,float phase,float2 p,float column)
{
    // Depth limits the incoming energy. Differing group and phase speeds
    // split successive crests; the asymmetric harmonic steepens their fronts.
    float a=saturate((column+.24)/4.);
    float bank=sin(.036*p.x+.079*p.y+5*phase);
    float train=.79+.21*sin(.067*d+.033*p.y+6*phase+bank);
    float u=.236*d+.073*p.y+24*phase+.85*bank;
    float along=sin(u);
    float crossSea=sin(.307*d+.046*p.x-.169*p.y+28*phase+.52*sin(.088*p.x+7*phase));
    float wind=sin(.44*d-.16*p.x+.245*p.y+39*phase+.82*crossSea);
    float chop=sin(.74*d-.36*p.y+45*phase+1.14*wind);
    float shape=along+.36*(along*along-.5)-.095*sin(2*u);
    float coastalTrain=(.205+.58*a)*train*shape+(.13+.18*a)*crossSea
         +(.075+.096*a)*wind+(.028+.053*a)*chop;
    float sea=saturate((column-1.4)/3.8);
    sea=sea*sea*(3.-2.*sea);
    // Spread energy over independent directions and wavelengths offshore.
    // Fixed integer frequencies close across the 100 second clock wrap.
    float longSet=.31*sin(.123*d+.097*p.y+20*phase+1.1)
                 +.265*sin(.185*d-.119*p.y+23*phase+3.8)
                 +.218*sin(.281*d+.158*p.y+28*phase+5.1)
                 +.165*sin(.208*d-.314*p.y+31*phase+.3);
    float shortSet=.137*sin(.396*d+.269*p.y+35*phase+1.7)
                  +.112*sin(.53*d-.23*p.y+38*phase+4.2)
                  +.097*sin(.28*d+.643*p.y+42*phase+3.3)
                  +.063*sin(.87*d-.46*p.y+49*phase+5.9);
    float mixed=longSet+shortSet;
    return coastalTrain*(1.-.76*sea)+sea*(mixed+.24*(mixed*mixed-.16));
}
float3 SkyRadiance(float3 dir, bool celestial)
{
    float h = dir.y;
    float3 sky = lerp(g_SkyHorizon.rgb, g_SkyZenith.rgb, pow(saturate(h), 0.45));
    float3 below = lerp(g_SkyHorizon.rgb, g_Ground.rgb, saturate(-h * 4.0));
    float3 c = h >= 0.0 ? sky : below;
    float sun = saturate(dot(dir, g_SunDir.xyz));
    c += g_SunColor.rgb * (pow(sun, 900.0) * 30.0 + pow(sun, 8.0) * 0.25) * g_SunDir.w * 0.25;
    // Only opt-in expedition sky pixels. Project stars into a stable polar
    // chart. The actual moonlight direction is shared with the scene shadows.
    if (celestial && g_CameraPos.w<.5 && g_SunColor.w>.24 && dir.y>0) {
        float t=g_Params.x;
        float night=smoothstep(.24,.96,g_SunColor.w)*smoothstep(.01,.24,dir.y);
        float2 p=dir.xz/(1+dir.y);
        float2 grid=p*235.0;
        float3 hash=frac(float3(floor(grid).xyx)*float3(.1031,.1030,.0973));
        hash+=dot(hash,hash.yzx+33.33);
        hash=frac((hash.xxy+hash.yzz)*hash.zyx);
        float2 d=frac(grid)-(.18+.64*hash.xy);
        float sunDistance=length(dir-g_SunDir.xyz);
        float star=smoothstep(.955,1,hash.z)*exp(-145*dot(d,d))*(.8+.19*sin(t*2+hash.x*73));
        float moon=1-smoothstep(.023,.025,sunDistance);
        c+=night*(star*float3(.73,.86,1)+moon*float3(.9,.87,.75)+.15*exp(-23*sunDistance));
        float epoch=floor(t/54);
        float age=frac(t/54)*54;
        if (age<1.1) {
            float2 origin=frac(float2(13.37,17.73)*(epoch+1))-.5;
            float2 delta=p-origin-float2(.3,-.18)*age;
            float along=dot(delta,float2(.8575,-.5145));
            c+=night*float3(.66,.82,1)*saturate(1-abs(delta.x*.5145+delta.y*.8575)*940)*
                saturate(1+along*10)*saturate(1-along*920)*sin(2.85599*age);
        }
        if (g_Snow.w>0) {
            float x=atan2(dir.x,-dir.z);
            float wave=.32+.105*sin(3*x+t*.12)+.045*sin(8*x-t*.17)+.018*sin(16*x+t*.3);
            float above=dir.y-wave;
            float curtain=smoothstep(-.035,.035,above)*exp(-max(0,above)*6)*
                (.64+.19*sin(x*68+t*.61)+.17*sin(x*127-t*.72));
            c+=night*curtain*lerp(float3(.028,.41,.21),float3(.22,.08,.38),smoothstep(0,.3,above));
        }
    }
    return c;
}
// Object fog and diffuse lighting cannot draw the lunar disk through occluders.
float3 SkyColor(float3 dir) { return SkyRadiance(dir,false); }

float3 Tonemap(float3 x)
{
    x *= g_Params.y;
    const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;  // ACES (Narkowicz)
    return saturate((x * (a * x + b)) / (x * (c * x + d) + e));
}

// Camera-relative path length through water. Rays emerging through the
// surface stop accumulating extinction at the interface. UI is a later pass.
float3 WaterPath(float3 color,float3 wpos)
{
    if (g_WaterOrigin.w<=0) return color;
    float depth=g_WaterOrigin.w*.001;
    float distanceM=max(.001,length(wpos));
    float3 ray=wpos/distanceM;
    float path=min(distanceM,depth/max(.0001,ray.y));
    float3 transmission=exp(-float3(.31,.112,.079)*path);
    float light=(.06+.94*saturate(g_SunDir.w*.5))*exp(-.078*depth);
    float3 scatter=lerp(float3(.004,.045,.066),float3(.017,.215,.28),saturate(.48+.52*ray.y));
    float3 water=color*transmission*exp(-float3(.16,.055,.034)*max(0.,depth-wpos.y))
                 +scatter*light*(1-transmission);
    return lerp(color,water,smoothstep(0.,.075,depth));
}

float3 ApplyFog(float3 color, float3 wpos)
{
    float dist = length(wpos);
    float3 dir = wpos / max(dist, 1e-3);
    float heightFalloff = exp(-max(wpos.y + g_ViewForward.w, 0.0) * 0.02);
    // Base terrain worlds: identical haze near the camera, far thinner beyond 600 m, with a gentle aerial
    // perspective so distant hills still recede.
    float beyond = g_Weather.z > 0.5 ? max(dist - 600.0, 0.0) : 0.0;
    float f = 1.0 - exp(-(dist - beyond * 0.93) * g_Params.w * heightFalloff);
    f = max(f, 0.8 * (1.0 - exp(-beyond / 14000.0)));
    return WaterPath(lerp(color, SkyColor(float3(dir.x, max(dir.y, 0.02), dir.z)), saturate(f)),wpos);
}

// WorldForge's local pilot uses ellipsoid elevations. Fade its last streaming ring
// into the sky independently of absolute height. Other draws keep their normal fog.
float3 LandscapeFog(float3 color, float3 wpos)
{
    float distanceM = length(wpos);
    float3 dir = wpos / max(distanceM, 1e-3);
    bool horizon = g_Weather.z > 0.5;  // real land stands behind the loaded ground
    float f = 1.0 - exp(-distanceM * 0.00165);
    f = lerp(f, 1.0, smoothstep(320.0, 565.0, distanceM));
    float3 result = lerp(color, SkyColor(dir), f);
    if (g_CameraPos.w < 0.5) {
        // Relative height keeps haze in the valley even at a high Alpine landing.
        float thickness = exp(clamp(-wpos.y * 0.009, -0.9, 0.48));
        // Near the camera nothing changes. Past the loaded ground clear air thins out, so hills kilometres away
        // are pale but there. Rain, snow and fog keep their whole depth and hide them.
        float clearAir = 1.0 - smoothstep(0.0018, 0.0046, g_Params.w);
        float through = horizon ? min(distanceM,600.0) + max(distanceM-600.0,0.0)*lerp(1.0,0.06,clearAir) : distanceM;
        if (horizon) thickness = lerp(thickness, 1.0, smoothstep(500.0,2500.0,distanceM));
        float mist = 1.0 - exp(-max(0.0,through-8.0) * g_Params.w * thickness);
        float3 air = lerp(g_SkyHorizon.rgb, SkyColor(dir), 0.32);
        float light = pow(saturate(dot(dir, g_SunDir.xyz)), 7.0) * saturate(g_SunDir.w);
        air += light * float3(0.29,0.17,0.055);
        // Without it the last loaded tiles melt into the sky. With it only the very edge does, and never quite:
        // a range against the stars is dark, not a hole in them.
        float fade = horizon ? .55*smoothstep(11500.0,15800.0,distanceM) : smoothstep(306.0,565.0,distanceM);
        result = lerp(lerp(color,air,mist),SkyColor(dir),fade);
    }
    if (g_WaterOrigin.w>0 && wpos.y<g_WaterOrigin.w*.001) {
        float2 p=(g_CameraPos.xz+wpos.xz)*3.2;
        float time=g_Params2.z;
        float a=sin(p.x+sin(p.y*1.3+time)+time*.7);
        float b=sin(p.y*1.13+sin(p.x*.81-time*.65)-time*.45);
        float net=pow(saturate(1.-abs(a+b)*.92),6.);
        result*=1.+.48*net*exp(-.22*(g_WaterOrigin.w*.001-wpos.y))*saturate(g_SunDir.w);
    }
    return WaterPath(result,wpos);
}
)";

// Same root-anchored bend in the colour and shadow passes. The instance carries
// the two horizontal displacements. Existing meshes have no displacement.
inline constexpr const char* kWind = R"(
Texture2D g_GroundMap;  // worked ground, see Renderer::set_ground_map
// No grass on worked ground: a blade whose foot is on it shrinks into its root. Groundcover meshes keep the
// foot of every blade (object x, z) in the tangent. `cam` is the camera in world metres.
float3 Rooted(float3 w, float4 tangent, float4 r0, float4 r1, float4 r2, float4 extra, float3 cam)
{
    if (extra.w > -2.9 || dot(w.xz, w.xz) > 3400.0) return w;
    float4 f = float4(tangent.x, 0.0, tangent.y, 1.0);
    float3 foot = float3(dot(r0, f), dot(r1, f), dot(r2, f));
    float2 ragged = frac(sin(tangent.xy * float2(91.7, 47.3)) * 437.5) * 0.26 - 0.13;  // no straight edges
    int2 cell = int2(floor((foot.xz + cam.xz + ragged) * 4.0)) & 511;
    float4 worked = g_GroundMap.Load(int3(cell, 0));
    return lerp(w, foot - float3(0, .05, 0), smoothstep(.12, .48, max(worked.b, max(worked.r, worked.g))));
}
float3 WindOffset(float3 pos, float4 extra)
{
    float3 offset = float3(0, 0, 0);
    if (extra.w < -1.5) {
        float h = extra.w < -2.5 ? saturate(pos.y * 1.65) : saturate((pos.y - 1.5) * 0.095);
        offset = float3(extra.x, 0, extra.y) * h * h;
    }
    return offset;
}
)";

inline constexpr const char* kMeshVS = R"(
struct VSIn
{
    float3 Pos   : ATTRIB0;
    float3 Nrm   : ATTRIB1;
    float4 Tan   : ATTRIB2;
    float2 UV    : ATTRIB3;
    float4 R0    : ATTRIB4;
    float4 R1    : ATTRIB5;
    float4 R2    : ATTRIB6;
    float4 Extra : ATTRIB7;
};
struct PSIn
{
    float4 Pos   : SV_POSITION;
    float3 WPos  : WORLD_POS;
    float3 Nrm   : NORMAL;
    float4 Tan   : TANGENT;
    float2 UV    : TEXCOORD;
    float4 Extra : EXTRA;
};
void main(in VSIn i, out PSIn o)
{
    float4 p = float4(i.Pos, 1.0);
    float3 w = float3(dot(i.R0, p), dot(i.R1, p), dot(i.R2, p));
#ifdef WATER_VERTEX
    // Water carries the ripple origin and flow type, never a foliage displacement.
    o.Extra = i.Extra;
    if (i.Extra.w < -4.5) {
        // Same components as CoastalShelf::swell. The row translation
        // carries the mean stage. UV stores bed and first connected level.
        float d=i.Tan.w, phase=i.Extra.z;
        float wave=CoastWave(d,phase,i.Pos.xz,i.R1.w+g_CameraPos.y-i.UV.x);
        w.y+=wave;
        o.Extra.z=i.R1.w+g_CameraPos.y;
    }
#else
    w += WindOffset(i.Pos, i.Extra);
    w = Rooted(w, i.Tan, i.R0, i.R1, i.R2, i.Extra, g_CameraPos.xyz);
    // Far land sinks away under the finer ground inside its ring. A wall of it closes the step between the two.
    if (i.Extra.w > -1.5 && i.Extra.w < -.5 && i.Extra.z > 7.5)
        w.y -= i.Extra.x*.14*(1.0 - smoothstep(i.Extra.x, i.Extra.x*1.09+20.0, length(w.xz)));
    o.Extra = i.Extra.w < -1.5 ? float4(0,0,0,i.Extra.w) : i.Extra;
#endif
    float3 n = float3(dot(i.R0.xyz, i.Nrm), dot(i.R1.xyz, i.Nrm), dot(i.R2.xyz, i.Nrm));
    float3 t = float3(dot(i.R0.xyz, i.Tan.xyz), dot(i.R1.xyz, i.Tan.xyz), dot(i.R2.xyz, i.Tan.xyz));
    o.Pos = mul(float4(w, 1.0), g_ViewProj);
    o.WPos = w;
    o.Nrm = normalize(n);
#ifndef WATER_VERTEX
    if (i.Extra.w < -2.5) t = cross(abs(n.z) > .9 ? float3(0,1,0) : float3(0,0,1), n);  // the tangent holds the foot
#endif
    o.Tan = float4(normalize(t), i.Tan.w);
#ifdef WATER_VERTEX
    if (i.Extra.w < -4.5) o.Tan.y=i.Extra.z;
#endif
    o.UV = i.UV;
}
)";

inline constexpr const char* kMeshPS = R"(
cbuffer cbMaterial
{
    float4 g_BaseColor;
    float4 g_Material;   // x metallic, y roughness, z alpha cutoff, w emissive (x base colour, lit at night)
#if TERRAIN
    float4 g_LayerTint[4];   // V1.3 ADR-024: per layer rgb base-colour factor, a roughness factor
    float4 g_LayerTile;      // 1 / tile size (m) per layer
    float4 g_LayerMetal;     // metallic factor per layer
    float4 g_LayerInfo;      // x = layer count
#else
    // V1.4: per-texture UV transforms, 2x3 affine rows in glTF UV space (identity unless the material's textures
    // have different transforms - KHR_texture_transform-style, e.g. imported glTF/Blender materials).
    float4 g_UVBase[2];
    float4 g_UVNormal[2];
    float4 g_UVORM[2];
    // V1.4 Phase T.7: procedural world-space surface variation. [0] = macro, wear, damp, detail amounts (0..1;
    // all zero = off), [1] = 1 / macro feature size (1/m), seed.
    float4 g_Var[2];
    // V1.5 native Window material (WINDOW=1 pipeline): (1, room depth m, width m, height m), (type, lit fraction,
    // seed, mapping 0 = one room per UV square / 1 = world grid), (picture columns, rows, depth, unused;
    // columns 0 = rooms drawn by the shader). Zero for every other material.
    float4 g_Window[3];
#endif
};
#define UVX(R, uv) float2(dot(R[0].xyz, float3(uv, 1.0)), dot(R[1].xyz, float3(uv, 1.0)))
Texture2D g_Base;
Texture2D g_Normal;
Texture2D g_ORM;
SamplerState g_Base_sampler;
SamplerState g_Normal_sampler;
SamplerState g_ORM_sampler;
#if TERRAIN
Texture2D g_GroundMap;
SamplerState g_GroundMap_sampler;
// g_Base/g_Normal/g_ORM hold the splat weights (g_Base) - see Shade(); the layers below tile in world metres.
Texture2D g_L0Base; Texture2D g_L0Normal; Texture2D g_L0ORM;
Texture2D g_L1Base; Texture2D g_L1Normal; Texture2D g_L1ORM;
Texture2D g_L2Base; Texture2D g_L2Normal; Texture2D g_L2ORM;
Texture2D g_L3Base; Texture2D g_L3Normal; Texture2D g_L3ORM;
SamplerState g_L0Base_sampler; SamplerState g_L0Normal_sampler; SamplerState g_L0ORM_sampler;
SamplerState g_L1Base_sampler; SamplerState g_L1Normal_sampler; SamplerState g_L1ORM_sampler;
SamplerState g_L2Base_sampler; SamplerState g_L2Normal_sampler; SamplerState g_L2ORM_sampler;
SamplerState g_L3Base_sampler; SamplerState g_L3Normal_sampler; SamplerState g_L3ORM_sampler;
#endif
Texture2D g_Shadow;
SamplerComparisonState g_Shadow_sampler;

struct PSIn
{
    float4 Pos   : SV_POSITION;
    float3 WPos  : WORLD_POS;
    float3 Nrm   : NORMAL;
    float4 Tan   : TANGENT;
    float2 UV    : TEXCOORD;
    float4 Extra : EXTRA;
};

float ShadowCascade(int c, float3 wpos, float3 n)
{
    float3 offsetPos = wpos + n * (0.04 + 0.06 * c);
    float4 sp = mul(float4(offsetPos, 1.0), g_ShadowViewProj[c]);
    float2 uv = sp.xy * float2(0.5, -0.5) + 0.5;
    if (any(uv < 0.0) || any(uv > 1.0) || sp.z > 1.0)
        return 1.0;
    uv.x = (uv.x + c) / 3.0;
    float d = sp.z - 0.0015;
    float2 texel = float2(g_Params.z / 3.0, g_Params.z);
    float s = 0.0;
    [unroll] for (int y = -1; y <= 1; ++y)
        [unroll] for (int x = -1; x <= 1; ++x)
            s += g_Shadow.SampleCmpLevelZero(g_Shadow_sampler, uv + float2(x, y) * texel, d);
    return s / 9.0;
}

float ShadowFactor(float3 wpos, float3 n)
{
    float depth = dot(wpos, g_ViewForward.xyz);
    int c = depth < g_CascadeEnd.x ? 0 : (depth < g_CascadeEnd.y ? 1 : 2);
    if (depth > g_CascadeEnd.z)
        return 1.0;
    float s = ShadowCascade(c, wpos, n);
    // V1.4 Phase E: blend into the next cascade over the last part of this one (no visible line where the shadow
    // resolution changes); off when the band is 0 (quality setting)
    if (g_Weather.y > 0.0 && c < 2)
    {
        float end = c == 0 ? g_CascadeEnd.x : g_CascadeEnd.y;
        float start = c == 0 ? 0.0 : g_CascadeEnd.x;
        float t = saturate((depth - (end - g_Weather.y * (end - start))) / max(g_Weather.y * (end - start), 1e-3));
        if (t > 0.0)
            s = lerp(s, ShadowCascade(c + 1, wpos, n), t);
    }
    float fade = saturate((g_CascadeEnd.z - depth) / (g_CascadeEnd.z * 0.1));
    return lerp(1.0, s, fade * g_Params2.w);
}

float D_GGX(float NoH, float a)
{
    float a2 = a * a;
    float f = (NoH * a2 - NoH) * NoH + 1.0;
    return a2 / (PI * f * f);
}
float V_SmithGGX(float NoV, float NoL, float a)
{
    float a2 = a * a;
    float gv = NoL * sqrt(NoV * NoV * (1.0 - a2) + a2);
    float gl = NoV * sqrt(NoL * NoL * (1.0 - a2) + a2);
    return 0.5 / max(gv + gl, 1e-5);
}
float3 F_Schlick(float3 f0, float VoH)
{
    return f0 + (1.0 - f0) * pow(1.0 - VoH, 5.0);
}

// V1.4 Phase T.7: deterministic value noise on absolute world coordinates (camera-relative WPos + camera world
// position), integer-hashed per lattice cell, so a surface varies identically across chunk seams, frames and runs;
// no textures. Planar coordinates follow the geometric normal's dominant axis (roads: x/z; walls: x/y or z/y).
uint VarHash(uint v)
{
    uint s = v * 747796405u + 2891336453u;
    uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
    return (w >> 22u) ^ w;
}
float VarCell(int2 c, uint seed)
{
    return float(VarHash(uint(c.x) * 73856093u ^ VarHash(uint(c.y) ^ (seed * 2654435761u))) & 0xFFFFFFu) / 16777215.0;
}
float VarNoise(float2 p, uint seed)
{
    float2 f0 = floor(p);
    float2 f = p - f0;
    int2 c = int2(f0);
    float2 u = f * f * (3.0 - 2.0 * f);
    float a = VarCell(c, seed), b = VarCell(c + int2(1, 0), seed);
    float d = VarCell(c + int2(0, 1), seed), e = VarCell(c + int2(1, 1), seed);
    return lerp(lerp(a, b, u.x), lerp(d, e, u.x), u.y);
}
float VarFbm(float2 p, uint seed)
{
    return VarNoise(p, seed) * 0.5 + VarNoise(p * 2.03 + 17.1, seed + 1u) * 0.3 + VarNoise(p * 4.11 + 41.7, seed + 2u) * 0.2;
}
// V1.4 Phase E: wet surfaces (rain). Porous materials darken (albedo towards albedo^2) and every surface gets
// glossier; upward-facing surfaces collect puddles in low patches of world-space noise (flat, mirror-like water
// that hides the material's normal detail). Walls only darken a little (water runs off). Deterministic in world
// space, so puddles stay put across chunk seams and frames.
// `leaf`: foliage sheds the rain. It darkens and shines a little, but no pool lies on it.
void WetSurface(float3 wposRel, float3 Ngeo, float metal, bool leaf, inout float3 albedo, inout float rough, inout float3 N)
{
    float wet = g_Weather.x;
    float up = saturate(Ngeo.y * 2.0 - 0.6);
    float soak = wet * lerp(0.35, 1.0, up) * (1.0 - metal);
    albedo = lerp(albedo, albedo * albedo, soak * 0.55);
    rough = lerp(rough, rough * 0.55 + 0.06, wet * lerp(0.4, 1.0, up) * (leaf ? 0.3 : 1.0));     // a sheen, not a mirror
    if (leaf) return;
    float3 w = wposRel + g_CameraPos.xyz;
    float puddle = smoothstep(0.68, 0.74, VarFbm(w.xz * 0.21 + 33.0, 977u)) * up * saturate(wet * 1.6 - 0.4);
    albedo *= 1.0 - 0.25 * puddle;
    rough = lerp(rough, 0.02, puddle);
    N = normalize(lerp(N, Ngeo, puddle));
}

#if !TERRAIN
void SurfaceVariation(float3 wposRel, float3 Ngeo, inout float3 albedo, inout float rough, inout float3 N)
{
    float3 w = wposRel + g_CameraPos.xyz;
    float3 an = abs(Ngeo);
    float2 p;
    float3 ax0, ax1;   // world directions of p.x and p.y (for the detail normal)
    if (an.y >= an.x && an.y >= an.z) { p = w.xz; ax0 = float3(1, 0, 0); ax1 = float3(0, 0, 1); }
    else if (an.x >= an.z)            { p = w.zy; ax0 = float3(0, 0, 1); ax1 = float3(0, 1, 0); }
    else                              { p = w.xy; ax0 = float3(1, 0, 0); ax1 = float3(0, 1, 0); }
    uint seed = (uint)g_Var[1].y;
    float2 q = p * g_Var[1].x;
    // macro: broad patches of colour and roughness (patch repairs, aggregate and binder differences)
    float m = VarFbm(q, seed) - 0.5;
    albedo *= 1.0 + g_Var[0].x * m * 0.45;
    rough *= 1.0 + g_Var[0].x * m * 0.35;
    // wear: polished, lighter patches (worn binder, exposed aggregate)
    float wear = smoothstep(0.55, 0.8, VarNoise(q * 2.7 + 5.3, seed + 7u)) * g_Var[0].y;
    albedo = lerp(albedo, albedo * 1.15 + 0.015, wear);
    rough *= 1.0 - 0.35 * wear;
    // detail normal: fine bumps from the gradient of a small-scale noise (about 6 cm features)
    if (g_Var[0].w > 0.0)
    {
        float2 dp = p * 16.0;
        float h0 = VarNoise(dp, seed + 11u);
        float gx = VarNoise(dp + float2(0.25, 0.0), seed + 11u) - h0;
        float gy = VarNoise(dp + float2(0.0, 0.25), seed + 11u) - h0;
        N = normalize(N - (ax0 * gx + ax1 * gy) * (g_Var[0].w * 1.2));
    }
    // dampness: darker, glossier, smoother low patches (water fills the texture)
    float damp = smoothstep(0.58, 0.72, VarFbm(q * 0.7 + 91.0, seed + 13u)) * g_Var[0].z;
    albedo *= 1.0 - 0.45 * damp;
    rough = lerp(rough, 0.06, damp * 0.9);
    N = normalize(lerp(N, Ngeo, damp * 0.8));
    albedo = saturate(albedo);
    rough = clamp(rough, 0.045, 1.0);
}
#endif

float4 Shade(PSIn i, bool frontFace)
{
#if TERRAIN
    // V1.3 ADR-024 layered terrain: weights from the splat (mesh UV, R/G/B = layers 2..4, layer 1 = the rest),
    // each layer sampled at world-space UVs (u = x, v = z, metres / tile) so tiles join seamlessly.
    // Texel centres sit exactly on the tile's edges and corners (uv 0 and 1 -> first/last texel centre) and only
    // mip 0 is read, so two tiles whose splats were computed at the same edge positions blend identically there.
    float sw_w, sw_h;
    g_Base.GetDimensions(sw_w, sw_h);
    float2 suv = (saturate(i.UV) * (float2(sw_w, sw_h) - 1.0) + 0.5) / float2(sw_w, sw_h);
    float3 sw = g_Base.SampleLevel(g_Base_sampler, suv, 0).rgb;
    if (i.Extra.w < -.5) {
        // Instance data is perspective interpolated. Quantize the flags before testing.
        int mode=(int)round(i.Extra.z);
        if ((mode & 1)!=0) sw=float3(i.UV,saturate(i.Tan.w-1));
        if (mode>=8) clip(i.Extra.y+60.0-length(i.WPos.xz));  // the next ring goes on from here
        else if (mode>=2) {
            float2 patchDelta=abs((i.WPos+g_CameraPos.xyz).xz-i.Extra.xy);
            clip((max(patchDelta.x,patchDelta.y)-3.5)*(mode>=4?-1.:1.));
        }
    }
    int layers = (int)g_LayerInfo.x;
    float4 w = float4(saturate(1.0 - sw.r - sw.g - sw.b), sw.r, sw.g, sw.b);
    if (g_CameraPos.w < 0.5 && i.Extra.w < -0.5) {
        float2 groundXZ = (i.WPos + g_CameraPos.xyz).xz;
        float gravel = VarNoise(groundXZ*.47,846u)-.5;
        float margin = smoothstep(.025,.78,sw.b + gravel*.35*saturate(sw.b*5.0));
        // The fourth layer is the landing's photographed river stones. Blend it
        // over the excavated bed independently of the original wetland mask.
        float channel = g_GroundMap.SampleLevel(g_GroundMap_sampler,groundXZ/128.,0).a;
        if (channel<.98) margin=max(margin,smoothstep(.08,.63,channel+gravel*.14)
                                      *saturate((56.-length(i.WPos.xz))/12.));
        w.xyz *= 1.0 - margin*.85;
        w.w = margin;
    }
    if (layers < 4) w.w = 0.0;
    if (layers < 3) w.z = 0.0;
    if (layers < 2) w = float4(1, 0, 0, 0);
    w /= max(dot(w, 1.0.xxxx), 1e-4);
    float2 wuv = (i.WPos + g_CameraPos.xyz).xz;
    float3 albedoSum = 0, ormSum = 0;
    float2 nxySum = 0;
    float metalSum = 0;
    float4 base = float4(0, 0, 0, 1);
#define TERRAIN_LAYER(k, TB, TN, TO) \
    if (w[k] > 0.001) { \
        float2 uvk = wuv * g_LayerTile[k]; \
        albedoSum += w[k] * TB.Sample(TB##_sampler, uvk).rgb * g_LayerTint[k].rgb; \
        float3 o = TO.Sample(TO##_sampler, uvk).rgb; \
        ormSum += w[k] * float3(o.r, o.g * g_LayerTint[k].a, o.b * g_LayerMetal[k]); \
        nxySum += w[k] * (TN.Sample(TN##_sampler, uvk).rg * 2.0 - 1.0); \
    }
    TERRAIN_LAYER(0, g_L0Base, g_L0Normal, g_L0ORM)
    TERRAIN_LAYER(1, g_L1Base, g_L1Normal, g_L1ORM)
    TERRAIN_LAYER(2, g_L2Base, g_L2Normal, g_L2ORM)
    TERRAIN_LAYER(3, g_L3Base, g_L3Normal, g_L3ORM)
    base.rgb = albedoSum;
    if (i.Extra.w < -0.5) {
        float patch = VarFbm(wuv * 0.033, 427u);
        float dapple = VarNoise(wuv * 0.49, 319u);
        base.rgb *= lerp(float3(0.52,0.70,0.64), float3(1.34,1.12,0.76), patch)
                  * (0.82 + 0.36 * dapple);
        // Trees are drawn some four hundred metres out. Further away a wood is the colour of its crowns, and
        // open water the colour of the sky it carries.
        if (g_CameraPos.w < 0.5 && g_Weather.z > 0.5) {
            float away = length(i.WPos.xz);
            float crowns = VarNoise(wuv*.071,733u)*.6 + VarNoise(wuv*.019,734u)*.4;
            float wood = smoothstep(.22,.62,sw.r + .3*(crowns-.5)) * smoothstep(330.0,470.0,away);
            base.rgb = lerp(base.rgb, float3(.034,.056,.022)*(.55+crowns), wood*.92);
            base.rgb = lerp(base.rgb, float3(.02,.035,.045), smoothstep(.75,.95,sw.b)*smoothstep(470.0,620.0,away));
        }
    }
    float ao = ormSum.r;
    float rough = clamp(ormSum.g, 0.045, 1.0);
    if (g_CameraPos.w < 0.5 && i.Extra.w < -0.5) {
        if (g_Snow.z==1) base.rgb *= float3(.79,1.08,.86);
        if (g_Snow.z==2) base.rgb *= float3(1.36,.93,.66);
        if (g_Snow.z==3) base.rgb *= float3(.78,.91,.89);
        float bank = saturate(sw.b);
        base.rgb *= lerp(float3(1.04,.83,.91),float3(.54,.51,.46),bank);
        rough = lerp(rough,.38,bank);
        // Ground worked by hand. An alpha of 1 means there is no map.
        float4 worked = g_GroundMap.SampleLevel(g_GroundMap_sampler, wuv/128., 0);
        worked.rgb *= saturate((58.-length(i.WPos.xz))/10.);
        if (max(worked.r,max(worked.g,worked.b)) > .004) {
            float grain = VarNoise(wuv*9.,611u), crumb = VarNoise(wuv*31.,97u), broad = VarNoise(wuv*1.7,211u);
            // The material's own detail goes on through the edge, so no outline shows.
            float ragged = .34*(grain-.5)+.22*(crumb-.5);
            float soil = smoothstep(.22,.74,worked.r+ragged*step(.004,worked.r));
            float path = smoothstep(.20,.80,worked.g+ragged*step(.004,worked.g));
            float bare = smoothstep(.30,.95,worked.b+1.3*ragged*step(.004,worked.b))*(1.-max(soil,path));
            float detail = dot(albedoSum,float3(.3,.5,.2));
            detail = .72+.56*saturate(detail/(detail+.09));
            float3 earth = float3(.205,.140,.086)*detail;                    // dry loam, in linear light
            // Raked: some of the earth shows between what is left of the cover.
            base.rgb = lerp(base.rgb,lerp(base.rgb*.86,earth,.42+.3*(broad-.5)),bare);
            // The categorical surface comes from the same habitat query as
            // the rake. Never interpolate categories at the edge of a path.
            int2 cell = int2(floor(wuv*4.)) & 511;
            int surface = int(round(255.*g_GroundMap.Load(int3(cell,0)).a));
            float wet = max(bank, surface==4 ? .85 : 0.);
            float grit = smoothstep(.66,.84,crumb*.72+grain*.28);
            float3 trodden = lerp(base.rgb*.75,earth, .52+.42*path) * (.86+.22*broad+.21*grit);
            float polish = .81;
            if (surface==1) { // broken litter and exposed soil
                float leaves = smoothstep(.48,.66,grain*.68+crumb*.32);
                trodden = lerp(earth*.72,base.rgb*float3(1.14,.88,.59),.18+.47*leaves);
            } else if (surface==2) {
                trodden = lerp(base.rgb,detail*float3(.24,.222,.191),.32+.42*grit);
            } else if (surface==3) {
                trodden = lerp(base.rgb,float3(.44,.325,.18)*detail,.62)*(.90+.12*broad);
                polish = .90;
            } else if (surface==4) {
                trodden = lerp(earth*.42,base.rgb*.51,.35)*(.82+.25*grain);
                polish = .43;
            }
            base.rgb = lerp(base.rgb,trodden,path);
            rough = lerp(rough,polish,path);
            nxySum *= 1.-(surface==2?.32:surface==3?.81:.63)*path;
            // World-space rows continue through neighbouring strokes. The
            // slopes tilt the normal without displacing the collision surface.
            float row = wuv.y*24. + 2.1*VarNoise(wuv*1.15,57u) + .84*grain;
            float ridge = .5+.5*sin(row);
            float lift = saturate(.35*grain+.24*crumb+.41*ridge);
            float damp = saturate(.52*wet + .46*(1.-broad) + .28*(1.-ridge));
            float3 loam = earth*float3(1.08,.94,.82)*(.51+.63*lift+.25*grit)*(1.-.36*damp);
            base.rgb = lerp(base.rgb,loam,soil);
            rough = lerp(rough,.96-.26*damp,soil);
            float2 clod = float2(VarNoise(wuv*9.+float2(.35,0),611u)-grain,grain-VarNoise(wuv*9.+float2(0,.35),611u));
            float2 slope = float2(.035, .29)*cos(row)*(.63+.54*grain);
            nxySum = lerp(nxySum,clamp(clod*.94+slope+nxySum*.28,-.65,.65),soil);
            ao *= lerp(1.,.58+.42*lift,soil);
        }
        if (g_Snow.x > .001) {
            float drift = VarNoise(wuv*.69,313u);
            float dust = VarNoise(wuv*23.,821u);
            float cover = smoothstep(.39,.84,normalize(i.Nrm).y + .21*(drift-.5)) * g_Snow.x;
            float rim = 0.;
            if (dot(i.WPos,i.WPos)<900.) {
                [loop] for (int j=0;j<(int)g_Snow.y;++j) {
                    float4 mark = g_SnowMarks[j];
                    float2 delta = wuv-mark.xy;
                    if (dot(delta,delta) > 1.3) continue;
                    bool rake = dot(mark.zw,mark.zw) > 2.;
                    float2 forward = mark.zw*(rake?.5:1.);
                    float2 p = float2(dot(delta,float2(forward.y,-forward.x)),dot(delta,forward));
                    float2 q = abs(p) / (rake ? float2(.64,.53) : float2(.084,.178));
                    float outline = rake ? max(q.x,q.y) : length(q);
                    if (!rake) {
                        outline+=.16*smoothstep(.2,.0,abs(q.y-.31));
                        outline+=.08*sin(91*p.y);
                    }
                    float margin = outline + .19*(dust-.5);
                    cover *= lerp(rake?0.:.64,1.,smoothstep(.87,1.05,margin));
                    rim = max(rim,saturate(1.0-abs(margin-1.13)*5.));
                }
            }
            float3 powder = float3(.77,.84,.93)*(.80+.18*drift+.07*dust+.09*rim);
            base.rgb = lerp(base.rgb,powder,cover);
            rough = lerp(rough,.89,cover);
            nxySum *= 1.-.79*cover;
        }
    }
    float metal = saturate(ormSum.b);
    float2 nxy = nxySum;
    float3 nt = float3(nxy, sqrt(saturate(1.0 - dot(nxy, nxy))));
    float3 N = normalize(i.Nrm);
    if (!frontFace)
        N = -N;
    // World-aligned frame matching the world UVs: T along +X; B = cross(N, T) points to decreasing v (-Z).
    float3 T = normalize(float3(1, 0, 0) - N * N.x);
    float3 B = cross(N, T);
    N = normalize(T * nt.x + B * nt.y + N * nt.z);
#else
    float4 base = g_Base.Sample(g_Base_sampler, UVX(g_UVBase, i.UV)) * g_BaseColor;
#if ALPHA_MASK
    // The hair cards are smaller than a screen pixel at follow distance.
    // Filter opacity across the pixel before testing the silhouette. Keep
    // brows, lashes, foliage and the opaque character surfaces unchanged.
    float cardTag = i.Extra.w > 20.5 ? i.Extra.w-20 : i.Extra.w-10;
    if (cardTag>3.15 && cardTag<3.45) {
        float2 uv = UVX(g_UVBase, i.UV);
        float2 dx = ddx(uv), dy = ddy(uv);
        float2 a0 = (dx+dy)*.33, a1 = (dx-dy)*.33;
        float coverage = g_Base.SampleGrad(g_Base_sampler,uv+a0,dx,dy).a
                       + g_Base.SampleGrad(g_Base_sampler,uv-a0,dx,dy).a
                       + g_Base.SampleGrad(g_Base_sampler,uv+a1,dx,dy).a
                       + g_Base.SampleGrad(g_Base_sampler,uv-a1,dx,dy).a;
        base.a = base.a*.36 + coverage*.16*g_BaseColor.a;
    }
    if (base.a < g_Material.z)
        discard;
#endif
    float3 orm = g_ORM.Sample(g_ORM_sampler, UVX(g_UVORM, i.UV)).rgb;
    float ao = orm.r;
    float rough = clamp(orm.g * g_Material.y, 0.045, 1.0);
    float metal = saturate(orm.b * g_Material.x);
    float2 nxy = g_Normal.Sample(g_Normal_sampler, UVX(g_UVNormal, i.UV)).rg * 2.0 - 1.0;
    float3 nt = float3(nxy, sqrt(saturate(1.0 - dot(nxy, nxy))));
    float3 N = normalize(i.Nrm);
    // A leaf or blade is lit through both sides. Keep the authored growth normal.
    // Extra.w is interpolated, so use ranges even for a constant per-instance tag.
    bool foliage = i.Extra.w < -1.5;
    if (!frontFace && !foliage)
        N = -N;
    float3 T = normalize(i.Tan.xyz - N * dot(N, i.Tan.xyz));
    // Contract (ASSET_CONTRACT_V1 1.1): B = w * cross(N, T) points towards image-up (decreasing v),
    // so the +Y (OpenGL/glTF) green channel maps directly onto B, as in the glTF sample viewer.
    float3 B = cross(N, T) * i.Tan.w;
    float3 Ngeo = N;
    N = normalize(T * nt.x + B * nt.y + N * nt.z);
    // Character materials use tags 11-15. Add ten for the fitting-room preview.
    float surfaceID = i.Extra.w - (i.Extra.w > 20.5 ? 20.0 : 10.0);
    if (surfaceID > 3.15 && surfaceID < 3.45) {
        // Break the continuous highlight across the cap. Broad lobes follow
        // the fibre tangent while the irregular tips catch the back light.
        float split = VarNoise(i.UV*float2(215,93),71u)-.5;
        N = normalize(N + T * (.26*split));
        rough = .86;
        base.rgb *= 1.0+.18*split;
    } else if (surfaceID > 2.95 && surfaceID < 3.05) {
        // Keep brows from reading as solid black paint in the fitting room.
        base.rgb += float3(.024,.014,.009);
    }
    if (surfaceID > 1.05 && surfaceID < 1.15) {
        // MakeHuman specular intensity, on the same UV as the portrait.
        rough = lerp(.69,.36,orm.r);
        ao = 1;
        metal = 0;
    }
    if (surfaceID > 5.95 && surfaceID < 6.95) {
        // Sewn survival garments (survival_pack.py). UVs are pattern space, 2.4 m of cloth per unit,
        // so each real CC0 scan tiles at the size measured from its weave. The base texture holds the
        // scan's own colour, the seams and the stitching.
        float kind = round((surfaceID-6.0)*10);
        float tile = kind==1 ? .35 : kind==2 ? .25 : kind==5 ? .30 : .50;  // loden, canvas, tweed, buckskin, harness, linen
        bool leather = kind==3 || kind==4;
        float4 detail = g_ORM.Sample(g_ORM_sampler, i.UV*(2.4/tile));
        float2 fibre = (detail.rg*2-1)*(leather?.55:.62);
        float tint = clamp(detail.b*1.992,.45,1.6);
        base.rgb *= lerp(1,tint,.85);
        N = normalize(N+T*fibre.x+B*fibre.y);
        rough = leather ? .42+.40*detail.a : .74+.24*detail.a;
        ao = 1;
        metal = 0;
    }
    if (surfaceID > 4.45 && surfaceID < 5.15) {
        // The optional CC0 fabric pack uses the ORM slot for a linear tile.
        // The base texture retains the large-scale folds, seams and trim.
        float kind = round((surfaceID-4.5)*10);
        bool leather = kind >= 5;
        float scale = kind==6 ? 8.0 : leather ? 2.7 : kind==4 ? 3.0 : kind==2 ? 4.6 : 5.8;
        float4 detail = g_ORM.Sample(g_ORM_sampler,i.UV*scale);
        float2 fibre = (detail.rg*2-1)*(leather?.50:.39);
        float tint = clamp(detail.b*1.992,.53,1.45);
        base.rgb *= lerp(1,tint,kind==4?.76:.60);
        N = normalize(N+T*fibre.x+B*fibre.y);
        rough = leather ? .38+.40*detail.a : .67+.30*detail.a;
        ao = 1;
        metal = 0;
    } else if (surfaceID >= 3.95 && surfaceID < 4.45) {
        float weave = round(frac(surfaceID+.01)*10.0);
        float2 threads = i.UV * 420;
        float grain = VarNoise(threads, 87u)-.5;
        float fade = VarFbm(i.UV*29, 197u)-.5;
        float2 cut = i.UV*22;
        float course = weave==2 ? abs(frac(cut.x)*2-1)*4 : cut.x*7;
        float pattern = weave==4 ? .5*(cos(cut.x*6.283)+cos(cut.y*6.283)) :
            sin(course + cut.y*(weave==0?42:32)) * saturate(1-length(fwidth(threads))*.12);
        base.rgb *= max(.42,1.0 + .27*fade + .28*grain + pattern*(weave==4?.24:.09));
        N = normalize(N + T * (.15*grain) + B * (.09*pattern));
        rough = .91;
    }
    // Rain darkens absorbent fibres first. Character skin and hair get
    // a restrained sheen, without the puddle part of the terrain shader.
    if (g_Weather.x > 0 && i.Extra.w > 10.5 && i.Extra.w < 16.95) {
        float wet = saturate(g_Weather.x) * (.38+.62*saturate(Ngeo.y+.24));
        float soak = surfaceID > 3.9 ? .34 : surfaceID > 3.1 ? .25 : .055;
        base.rgb *= 1-soak*wet;
        rough = max(.18,rough*(1-.21*wet));
    }
    // The traveller's UVs follow the cloth through the gait and strike poses.
    if (g_CameraPos.w < 0.5 && i.Extra.w > 1.5 && i.Extra.w < 9.5) {
        float2 cloth = i.UV * float2(33.0, 56.0);
        float fibre = VarNoise(cloth * 3.5, 87u) - .5;
        float wear = VarFbm(cloth * .42, 113u);
        float crease = sin(i.UV.y * 96.0 + 4.3 * sin(i.UV.x * 19.0) + wear * 4.0);
        base.rgb *= (.83 + .39*wear + .42*fibre + .09*crease);
        rough = saturate(rough + fibre * .28);
        N = normalize(N + T * (.14*fibre) + B * (.11*crease));
    }
    if (i.Extra.w < -.5) {
        if (g_Snow.z==1) base.rgb *= float3(.76,1.13,.84);
        if (g_Snow.z==2) base.rgb *= float3(1.32,1.01,.64);
        if (g_Snow.z==3) base.rgb *= float3(.72,.83,.81);
    }
    if (g_Snow.x > .001 && i.Extra.w < -.5) {
        float dust = smoothstep(.41,.87,N.y)*g_Snow.x;
        base.rgb = lerp(base.rgb,float3(.68,.74,.82),dust*.89);
        rough = lerp(rough,.9,dust);
    }
    if (dot(g_Var[0], 1.0.xxxx) > 0.0)
        SurfaceVariation(i.WPos, Ngeo, base.rgb, rough, N);
#endif
    if (g_Weather.x > 0.0 && i.Extra.w < 10.5)
#if TERRAIN
        WetSurface(i.WPos, normalize(i.Nrm), metal, false, base.rgb, rough, N);
#elif ALPHA_MASK
        WetSurface(i.WPos, normalize(i.Nrm), metal, true, base.rgb, rough, N);
#else
        WetSurface(i.WPos, normalize(i.Nrm), metal, foliage, base.rgb, rough, N);
#endif

    float3 V = normalize(-i.WPos);
    float3 L = g_SunDir.xyz;
    float3 H = normalize(V + L);
    float NoV = max(dot(N, V), 1e-4), NoL = saturate(dot(N, L)), NoH = saturate(dot(N, H)), VoH = saturate(dot(V, H));
    float3 albedo = base.rgb;
    float3 f0 = lerp(0.04.xxx, albedo, metal);
    float a = rough * rough;
    float3 F = F_Schlick(f0, VoH);
    float3 spec = D_GGX(NoH, a) * V_SmithGGX(NoV, NoL, a) * F;
    float3 diff = (1.0 - F) * (1.0 - metal) * albedo / PI;
    float shadow = ShadowFactor(i.WPos, normalize(i.Nrm));
    float3 radiance = g_SunColor.rgb * g_SunDir.w;
    float3 color = (diff + spec) * radiance * NoL * shadow;

    // V1.2 point lights (street lamps at night): GGX + Lambert, smooth windowed inverse-square falloff, unshadowed.
    int lightCount = (int)g_LightCount.x;
    [loop]
    for (int li = 0; li < lightCount; ++li)
    {
        float3 Lv = g_LightPos[li].xyz - i.WPos;
        float d2 = dot(Lv, Lv);
        float d = sqrt(d2);
        float3 Ld = Lv / max(d, 1e-3);
        float w = saturate(1.0 - pow(d / g_LightPos[li].w, 4.0));
        float fall = w * w / (d2 + 1.0);
        if (g_LightDir[li].w > -1.5)  // spot (headlights): soft-edged cone
            fall *= smoothstep(g_LightDir[li].w, g_LightDir[li].w + 0.08, dot(-Ld, g_LightDir[li].xyz));
        float nl = saturate(dot(N, Ld));
        float3 Hl = normalize(V + Ld);
        float3 Fl = F_Schlick(f0, saturate(dot(V, Hl)));
        float3 specl = D_GGX(saturate(dot(N, Hl)), a) * V_SmithGGX(NoV, nl, a) * Fl;
        float3 diffl = (1.0 - Fl) * (1.0 - metal) * albedo / PI;
        color += (diffl + specl) * g_LightColor[li].rgb * fall * nl;
    }

    // Ambient: hemisphere irradiance plus a blurred sky reflection (no baked IBL in V1).
    float3 up = float3(0, 1, 0);
    float hemi = dot(N, up) * 0.5 + 0.5;
    float3 irradiance = lerp(g_Ground.rgb, lerp(g_SkyHorizon.rgb, g_SkyZenith.rgb, 0.5), hemi);
    float3 R = reflect(-V, N);
    float3 envSpec = lerp(SkyColor(R), irradiance, rough);
    float3 Fa = f0 + (max((1.0 - rough).xxx, f0) - f0) * pow(1.0 - NoV, 5.0);
    float3 ambient = ((1.0 - Fa) * (1.0 - metal) * albedo * irradiance + Fa * envSpec * (1.0 - rough * 0.7)) * ao * g_Params2.x;
    color += ambient;
#if !TERRAIN
    if (surfaceID > .5 && surfaceID < 6.95) {
        bool studio = i.Extra.w > 20.5;
        // The preview has a fixed portrait light. World highlights and warm
        // diffusion follow actual incident light, including a dark horizon.
        float sun = saturate(dot(radiance,float3(.2126,.7152,.0722))) * (1-saturate(g_SunColor.w));
        float sky = saturate(dot(irradiance,float3(.2126,.7152,.0722))*g_Params2.x);
        float available = studio ? 1 : saturate(sun*shadow + sky);
        float3 vertical = float3(0,1,0);
        float3 side = normalize(cross(g_ViewForward.xyz,vertical)+float3(.00001,0,0));
        float3 key = normalize(-g_ViewForward.xyz + .67*vertical - .78*side);
        float3 kick = normalize(g_ViewForward.xyz + .58*vertical + .92*side);
        float nl = dot(N,key);
        float rim = saturate(dot(N,kick));
        float3 lit = albedo*(float3(.30,.35,.42) + float3(1.16,1.05,.91)*saturate(nl)
            + float3(.68,.75,.92)*rim);
        if (surfaceID < 1.5) {
            // Warm wrap on the terminator and a broad specular lobe for skin.
            float wrap = saturate((nl+.32)/1.32)-saturate(nl);
            lit += albedo*float3(.83,.34,.22)*wrap;
            lit += .026*pow(saturate(dot(N,normalize(key+V))),28);
            lit = lit*.80+color*.20;
            color += albedo*float3(.20,.085,.05)*saturate(.25-NoL)*shadow*sun;
        } else if (surfaceID < 2.5) {
            float glint=pow(saturate(dot(N,normalize(key+V))),160);
            // Top lid occlusion on both islands of the MakeHuman eye atlas.
            float lid = smoothstep(-.115,.055,i.UV.y-(i.UV.x<.5?.701:.297));
            float shade = lerp(.42,.94,lid);
            lit = albedo * (.42+.57*saturate(nl))*shade;
            color *= shade;
            lit += .85*glint;
            color += .34*glint*available;
        } else if (surfaceID > 3.15 && surfaceID < 3.45) {
            float sheen = pow(saturate(1-abs(dot(T,H))),6);
            float3 fibreLight = albedo * (.18*sheen+.26*rim);
            lit = lit*.70 + color*.22 + fibreLight;
            color = color*.88 + fibreLight*.45*available;
        } else if (surfaceID < 3.5) {
            lit += .035*pow(saturate(dot(N,normalize(key+V))),16);
        }
        if (studio) color = lit;
    }
#endif
#if ALPHA_MASK
    if (foliage) {
        float sunThrough = saturate(dot(-V,L));
        float3 transmitted = albedo * g_SunColor.rgb * g_SunDir.w * (0.06 + 0.12 * sunThrough * sunThrough);
        color += transmitted;
        if (i.Extra.w < -2.5)
            color *= lerp(float3(0.38,0.42,0.31), float3(1.32,1.18,0.97), saturate(1.0-i.UV.y));
    }
#endif
    if (g_CameraPos.w < 0.5 && i.Extra.w < -1.5) {
        float moss = dot(color,float3(.27,.62,.11));
        color = lerp(color,moss.xxx,.17) * float3(1.02,.89,.84);
    }
    if (g_CameraPos.w < 0.5 && i.Extra.w > 1.5 && i.Extra.w < 9.5) {
        float rim = pow(1.0 - saturate(dot(N,V)), 3.0);
        color += (.09*albedo + .055*rim*g_SkyHorizon.rgb) * (1.0 - g_SunColor.w);
    }
    color += albedo * g_Material.w * g_SunColor.w;  // emissive (street lamps, lit windows): on at night
#if TERRAIN
    if (i.Extra.w > -.5) color += i.Extra.rgb; // landscape carries snow origin and survey flags
#else
    color += i.Extra.rgb;  // editor/debug highlight
#endif
    color = i.Extra.w < -0.5 ? LandscapeFog(color, i.WPos) : ApplyFog(color, i.WPos);
    if (g_Params2.y == 1.0)
        return float4(N * 0.5 + 0.5, 1.0);
    if (g_Params2.y == 2.0)
        return float4(albedo, 1.0);
    return float4(Tonemap(color), base.a);
}

#if WINDOW
// V1.5 native interior-mapped window (ported from holoduke/vibe shaders/interior_window.glsl @fe8c16c, MIT;
// ray-box room after van Dongen 2008; layered decoration idea from Gaxil/Unity-InteriorMapping @7819425, MIT).
// A flat window pane shows a room behind it: back wall, side walls, floor, ceiling and furniture planes are
// met by the eye ray in the room's own box, by arithmetic - no geometry, no textures. Room identity comes from
// the window's world position (stable for a placement), so neighbouring windows differ.
// g_Window[0] = (1, depth m, width m, height m); g_Window[1] = (type, lit fraction, seed, mapping 0 uv / 1 world)
// type: 0 residential mix, 1 living, 2 bedroom, 3 kitchen, 4 office, 5 shop, 6 cafe, 7 commercial mix.
float IwHash(float2 p)
{
    float3 q = frac(float3(p.xyx) * float3(0.1031, 0.1030, 0.0973));
    q += dot(q, q.yzx + 33.33);
    return frac((q.x + q.y) * q.z);
}
float3 IwDayLight(float3 Ng)
{
    float sunIn = 0.15 + 0.85 * saturate(dot(Ng, g_SunDir.xyz));
    return g_SunColor.rgb * g_SunDir.w * sunIn * 0.35 + 0.5 * lerp(g_SkyHorizon.rgb, g_SkyZenith.rgb, 0.5);
}
float IwBox(float2 q, float2 c, float2 h) { return step(abs(q.x - c.x), h.x) * step(abs(q.y - c.y), h.y); }
// One furniture plane parallel to the glass at depth z (0..1). Returns 1 where it covers, colour in c.
float IwPlane(float3 ro, float3 rd, float z, float t, out float3 fh) { float tf = z / rd.z; fh = ro + rd * tf; return step(tf, t); }

float3 InteriorRoom(float3 ro, float3 rd, float4 h, int type, float night, float3 dayLight, float lit, out float blindOut)
{
    float tx = rd.x > 0.0 ? (1.0 - ro.x) / rd.x : (rd.x < 0.0 ? -ro.x / rd.x : 1e9);
    float ty = rd.y > 0.0 ? (1.0 - ro.y) / rd.y : (rd.y < 0.0 ? -ro.y / rd.y : 1e9);
    float tz = 1.0 / rd.z;
    float t = min(tz, min(tx, ty));
    float3 hit = ro + rd * t;
    // palettes per interior type: wall, floor, accent
    float3 wall, floorC, accent;
    if (type == 1)      { wall = lerp(float3(0.72, 0.66, 0.56), float3(0.55, 0.62, 0.58), h.y); floorC = float3(0.30, 0.20, 0.12); accent = lerp(float3(0.45, 0.18, 0.14), float3(0.20, 0.30, 0.45), h.z); }
    else if (type == 2) { wall = lerp(float3(0.70, 0.68, 0.74), float3(0.78, 0.70, 0.62), h.y); floorC = float3(0.42, 0.36, 0.32); accent = lerp(float3(0.85, 0.83, 0.80), float3(0.40, 0.50, 0.62), h.z); }
    else if (type == 3) { wall = float3(0.80, 0.80, 0.76); floorC = float3(0.36, 0.36, 0.38); accent = lerp(float3(0.30, 0.42, 0.40), float3(0.62, 0.55, 0.42), h.z); }
    else if (type == 4) { wall = lerp(float3(0.62, 0.60, 0.56), float3(0.50, 0.56, 0.62), h.y * 0.6); floorC = float3(0.18, 0.19, 0.22); accent = float3(0.20, 0.14, 0.10); }
    else if (type == 5) { wall = float3(0.86, 0.86, 0.84); floorC = float3(0.55, 0.55, 0.55); accent = lerp(float3(0.80, 0.25, 0.20), float3(0.20, 0.45, 0.75), h.z); }
    else                { wall = lerp(float3(0.55, 0.42, 0.30), float3(0.30, 0.34, 0.30), h.y); floorC = float3(0.34, 0.24, 0.16); accent = float3(0.12, 0.12, 0.12); }
    float3 col; float lamp = 0.0;
    float2 q = hit.xy;
    if (t == tz) {                                   // back wall: per-type decoration
        col = wall;
        if (type == 1) { if (IwBox(q, float2(0.30 + 0.4 * h.w, 0.55), float2(0.16, 0.10)) > 0.5) col = accent; }                 // picture
        else if (type == 2) { if (IwBox(q, float2(0.5, 0.30), float2(0.32, 0.10)) > 0.5) col = float3(0.35, 0.25, 0.18); }     // headboard
        else if (type == 3) {                                                                                                    // units + splashback
            if (q.y < 0.30) col = accent * (0.8 + 0.2 * step(0.08, frac(q.x * 4.0)));
            else if (q.y < 0.33) col = float3(0.75, 0.72, 0.68);
            else if (q.y > 0.55 && q.y < 0.82) col = accent * (0.85 + 0.15 * step(0.06, frac(q.x * 4.0)));
            else col = wall * (0.85 + 0.15 * step(0.1, frac(q.x * 12.0)) * step(0.1, frac(q.y * 12.0)));
        }
        else if (type == 4) { if (h.z < 0.45 && abs(q.x - (0.25 + 0.5 * h.w)) < 0.085 && q.y < 0.56) col = float3(0.20, 0.13, 0.08); }  // door
        else if (type == 5) {                                                                                                    // shelves of goods
            float band = frac(q.y * 5.0);
            if (q.y < 0.9) col = band < 0.12 ? float3(0.85, 0.85, 0.85) : lerp(accent, wall, step(0.5, frac(q.x * 7.0 + floor(q.y * 5.0) * 0.37)) * 0.6);
        }
        else { if (IwBox(q, float2(0.5, 0.58), float2(0.22, 0.13)) > 0.5) col = float3(0.08, 0.10, 0.09); }                      // cafe board
    } else if (t == ty) {
        if (rd.y > 0.0) {                                                                                                         // ceiling
            col = float3(0.78, 0.78, 0.76);
            float2 g = frac(hit.xz * float2(4.0, 5.0)), c = floor(hit.xz * float2(4.0, 5.0));
            if ((type == 4 || type == 5) && fmod(c.x + c.y, 2.0) < 0.5 && g.x > 0.12 && g.x < 0.88 && g.y > 0.2 && g.y < 0.8) lamp = 1.0;
            if ((type == 6 || type <= 3) && length((hit.xz - float2(0.5, 0.5)) * float2(1.0, 1.4)) < 0.07) lamp = 1.0;      // pendant
        } else col = floorC * (type == 1 || type == 2 ? (0.9 + 0.1 * step(0.5, frac(hit.x * 6.0))) : 1.0);                    // floor
    } else col = wall * 0.88;                                                                                                     // side wall
    col *= lerp(1.0, 0.55, saturate(hit.z)) * (0.75 + 0.25 * smoothstep(0.0, 0.12, min(min(hit.x, 1.0 - hit.x), min(hit.y, 1.0 - hit.y))));
    // furniture planes, in front of whatever lies behind them
    float3 fh;
    if (type == 4) {                                                                                                              // desks + screens
        if (IwPlane(ro, rd, 0.45, t, fh) > 0.5 && fh.x > 0.02 && fh.x < 0.98) {
            float desk = step(fh.y, 0.20 + 0.06 * step(0.5, frac(fh.x * 3.0 + h.w))) * step(0.12, frac(fh.x * 3.0 + h.x));
            float screen = step(abs(frac(fh.x * 3.0 + h.x) - 0.55), 0.10) * step(0.20, fh.y) * step(fh.y, 0.29);
            if (desk > 0.5) col = lerp(float3(0.10, 0.08, 0.07), float3(0.30, 0.24, 0.18), h.z) * 0.8;
            if (screen > 0.5) { col = float3(0.05, 0.05, 0.06); lamp = max(lamp, 0.35 * step(0.4, h.y)); }
        }
    } else if (type == 1) {                                                                                                       // sofa + lamp
        if (IwPlane(ro, rd, 0.62, t, fh) > 0.5 && abs(fh.x - 0.5) < 0.34) {
            if (fh.y < 0.20) col = accent * (0.7 + 0.3 * step(0.06, frac(fh.x * 3.0)));                                  // seat
            else if (fh.y < 0.27 && abs(fh.x - 0.5) > 0.27) col = accent * 0.6;                                          // arms
        }
        if (IwPlane(ro, rd, 0.80, t, fh) > 0.5 && abs(fh.x - 0.9) < 0.05 && fh.y > 0.45 && fh.y < 0.58) { col = float3(1.0, 0.85, 0.6); lamp = max(lamp, 0.6); }
    } else if (type == 2) {                                                                                                       // bed
        if (IwPlane(ro, rd, 0.55, t, fh) > 0.5 && abs(fh.x - 0.5) < 0.30 && fh.y < 0.14) col = accent * (fh.y > 0.11 ? 1.05 : 0.85);
    } else if (type == 3) {                                                                                                       // table
        if (IwPlane(ro, rd, 0.50, t, fh) > 0.5 && abs(fh.x - 0.45) < 0.18 && fh.y < 0.19 && (fh.y > 0.16 || abs(abs(fh.x - 0.45) - 0.16) < 0.015)) col = float3(0.45, 0.32, 0.20);
    } else if (type == 5) {                                                                                                       // counter + gondolas
        if (IwPlane(ro, rd, 0.30, t, fh) > 0.5 && fh.x > 0.62 && fh.y < 0.26) col = float3(0.30, 0.30, 0.32);
        if (IwPlane(ro, rd, 0.60, t, fh) > 0.5 && abs(fh.x - 0.35) < 0.14 && fh.y < 0.38) col = lerp(accent, float3(0.9, 0.9, 0.85), step(0.5, frac(fh.y * 9.0)) * 0.6);
    } else {                                                                                                                      // cafe tables + chairs
        if (IwPlane(ro, rd, 0.35, t, fh) > 0.5) {
            float k = frac(fh.x * 2.5 + h.x);
            if (fh.y < 0.19 && (abs(k - 0.5) < 0.16 && fh.y > 0.17 || abs(k - 0.5) < 0.02)) col = float3(0.40, 0.28, 0.17);
            if (fh.y < 0.23 && abs(k - 0.15) < 0.05 && (fh.y < 0.12 || abs(k - 0.11) < 0.012)) col = float3(0.15, 0.12, 0.10);
        }
    }
    // lighting: residential lights warm and lit by the hash, shops and cafes lit by day as well
    float litNight = step(h.x, lit);
    float3 tone = (type == 4) ? float3(0.82, 0.90, 1.0) : (type == 5 ? float3(0.95, 0.97, 1.0) : float3(1.0, 0.82, 0.60));
    float level = lerp(0.45, 1.0, h.z);
    float dayLamp = (type == 5 || type == 6) ? 1.0 : (type == 4 ? 0.6 : 0.0);
    float3 roomDay = col * dayLight * 0.45 + col * tone * dayLamp * 0.35 + lamp * tone * 0.3 * step(h.w, 0.6 + 0.4 * dayLamp);
    float3 roomNight = (litNight + dayLamp * (1.0 - litNight) * 0.6) * (col * tone * level * 0.55 + lamp * tone * level * 1.9)
                     + col * g_SkyZenith.rgb * 0.25;                    // unlit rooms: a little of the night sky

    blindOut = 0;
    return lerp(roomDay, roomNight, night);
}

// An ordinary square picture of a room, shown on a half-sphere behind the glass so it gains depth as you move. The
// dome is DOME_RADIUS window half-widths across and g_Window[2].z deep; the picture is projected onto it straight on.
float3 PictureRoom(float2 f, float2 fx, float2 fy, float3 v, float2 halfSize, float2 pick)
{
    static const float DOME_RADIUS = 1.5;
    float2 cells = g_Window[2].xy;
    uint tw, th;
    g_Base.GetDimensions(tw, th);
    float2 cellPx = float2(tw, th) / cells;
    float2 cell = min(floor(pick * cells), cells - 1.0);
    float depth = g_Window[2].z;
    float2 p = f * 2.0 - 1.0;                                           // -1..1 across the window
    // where the eye ray leaves the half-ellipsoid (it starts inside it)
    float R2 = DOME_RADIUS * DOME_RADIUS;
    float a = dot(v.xy, v.xy) / R2 + v.z * v.z / (depth * depth);
    float b = dot(p, v.xy) / R2;
    float c = dot(p, p) / R2 - 1.0;
    float t = (-b + sqrt(max(b * b - a * c, 0.0))) / a;
    float2 q = p + v.xy * t;
    // never stretch the picture: a wide or tall window crops it
    float shape = (halfSize.x / halfSize.y) / (cellPx.x / cellPx.y);
    float2 fit = shape > 1.0 ? float2(1.0, 1.0 / shape) : float2(shape, 1.0);
    q *= fit;
    // Straight on (|q| <= 1) you see the middle 80% undistorted. Stepping aside reveals the rest, squeezed softly into
    // the margin: nothing is mirrored or repeated, and it never samples past the picture.
    float2 s = abs(q);
    float2 uv = 0.5 + sign(q) * (min(s, 1.0) * 0.40 + 0.10 * tanh(max(s - 1.0, 0.0) * 4.0));
    float2 gx = fx * fit * 0.9, gy = fy * fit * 0.9;                     // from the window, not from the parallax
    float texels = max(max(length(gx * cellPx), length(gy * cellPx)), 1.0);
    float2 inset = min(0.5 * texels / cellPx, 0.5);
    uv = clamp(uv, inset, 1.0 - inset);                                  // never bleed into the next picture
    float2 flip = float2(1.0, -1.0) / cells;
    return g_Base.SampleGrad(g_Base_sampler, (cell + float2(uv.x, 1.0 - uv.y)) / cells, gx * flip, gy * flip).rgb;
}

float4 WindowShade(PSIn i, bool frontFace)
{
    float3 Ng = normalize(i.Nrm);
    if (!frontFace) Ng = -Ng;
    float3 d = normalize(i.WPos);
    float3 Pw = i.WPos + g_CameraPos.xyz;
    float3 up = float3(0, 1, 0);
    float3 T = cross(up, Ng);
    T = dot(T, T) > 1e-4 ? normalize(T) : float3(1, 0, 0);
    float3 room = max(g_Window[0].yzw, float3(1.0, 1.0, 1.0)).yzx;      // (width, height, depth)
    float2 f;      // the pixel in its pane, 0..1 (x along the facade, y up)
    float2 id;
    float3 ro;     // where the pane's pixel lies on the room's front wall (room box 0..1)
    float2 pane = room.xy;     // metres the 0..1 square covers
    float2 fx, fy;             // screen derivatives of f, taken before frac() so window edges do not seam
    bool picture = g_Window[2].x > 0.5;
    if (g_Window[1].w > 0.5) {                                          // world grid: rooms tile the facade
        float2 rc = float2(dot(Pw, T), Pw.y) / room.xy;
        fx = ddx(rc); fy = ddy(rc);
        f = frac(rc); id = floor(rc) + floor(dot(Pw, Ng) * 0.5) * 17.0;
        ro = float3(f, 0.0);
    } else {
        // Each 0..1 UV square is one pane. Its real size and corner come from the screen-space derivatives of the
        // (affine) UVs, so a pane smaller than the room is a window in the room's front wall, with a sill below.
        float2 dUx = ddx(i.UV), dUy = ddy(i.UV);
        float3 dPx = ddx(i.WPos), dPy = ddy(i.WPos);
        float det = dUx.x * dUy.y - dUy.x * dUx.y;
        det = abs(det) < 1e-12 ? 1e-12 : det;
        float3 dPdu = (dPx * dUy.y - dPy * dUx.y) / det;                // metres per UV unit, along u
        float3 dPdv = (dPy * dUx.x - dPx * dUy.x) / det;                // along v (glTF v runs down)
        float2 size = float2(length(dPdu), length(dPdv));
        pane = picture ? size : min(size, room.xy);                     // a picture fills its window, whatever its size
        fx = float2(dUx.x, -dUx.y); fy = float2(dUy.x, -dUy.y);
        f = float2(frac(i.UV.x), 1.0 - frac(i.UV.y));
        float3 corner = Pw - dPdu * frac(i.UV.x) - dPdv * frac(i.UV.y);  // the pane's UV origin, stable per pane
        float3 q = floor(corner * 2.0 + 0.5);
        id = float2(q.x + q.y * 0.37, q.z + q.y * 1.91);
        if (picture) {
            // A room is always upright and unmirrored for whoever looks at it, however the plane was stood up, turned or
            // mapped: take right and up from the world, not from which way the UVs happen to run.
            float3 du = dPdu / max(size.x, 1e-6), dv = dPdv / max(size.y, 1e-6);
            bool sideways = abs(dot(du, up)) > abs(dot(du, T));          // u runs up the wall and v across it
            float3 across = sideways ? dv : du, upward = sideways ? du : dv;
            float2 uv01 = frac(i.UV);
            float2 c = sideways ? uv01.yx : uv01;
            float2 s = float2(dot(across, T) < 0.0 ? -1.0 : 1.0, dot(upward, up) < 0.0 ? -1.0 : 1.0);
            f = float2(s.x > 0.0 ? c.x : 1.0 - c.x, s.y > 0.0 ? c.y : 1.0 - c.y);
            fx = (sideways ? dUx.yx : dUx) * s;
            fy = (sideways ? dUy.yx : dUy) * s;
            pane = sideways ? size.yx : size;
        }
        float sill = (room.y - pane.y) * 0.7;
        ro = float3(0.5 + (f.x - 0.5) * pane.x / room.x, (sill + f.y * pane.y) / room.y, 0.0);
    }
    id += g_Window[1].z * 13.1;
    float night = saturate(g_SunColor.w);
    float3 rd = float3(dot(d, T), dot(d, up), dot(d, -Ng)) / room;
    rd.z = max(rd.z, 1e-4);
    float4 h = float4(IwHash(id), IwHash(id + 17.3), IwHash(id + 41.9), IwHash(id * 1.7 + 5.1));
    int type = int(g_Window[1].x + 0.5);
    if (type == 0) type = 1 + int(h.y * 2.999);                         // residential mix
    if (type == 7) type = 4 + int(h.w * 2.999);                         // commercial mix
    float3 dayLight = IwDayLight(Ng);
    float3 col;
    float farK = 0.0;
    if (picture) {
        float2 halfSize = max(pane * 0.5, 1e-3);
        float3 v = float3(dot(d, T) / halfSize.x, dot(d, up) / halfSize.y,
                          max(dot(d, -Ng), 1e-4) / min(halfSize.x, halfSize.y));
        float3 art = PictureRoom(f, fx, fy, v, halfSize, h.yz);          // mips average it out at distance
        float3 nightArt = art * (step(h.x, g_Window[1].y) * float3(0.90, 0.77, 0.61) + 0.03);
        col = lerp(art * (0.20 + 0.34 * dayLight), nightArt, night);    // indoors reads darker than the street
    } else {
    float blind;
    col = InteriorRoom(ro, rd, h, type, night, dayLight, g_Window[1].y, blind);
    // window dressing: curtains in homes, blinds in offices
    float3 fabric = lerp(float3(0.70, 0.66, 0.58), lerp(float3(0.50, 0.20, 0.18), float3(0.25, 0.35, 0.50), h.z), step(0.5, h.w));
    float litNight = step(h.x, g_Window[1].y);
    float3 back = lerp(dayLight * 0.35, float3(1.0, 0.82, 0.60) * litNight * 0.7, night);
    if (type <= 3) {
        float w = 0.10 + 0.22 * h.z * step(0.35, h.w);
        float cover = max(step(f.x, w), step(1.0 - w, f.x)) + step(0.7, h.x) * step(0.75, h.w) * 1.0;  // a few closed
        float folds = 0.82 + 0.18 * sin(f.x * 70.0 + h.y * 6.0);
        col = lerp(col, fabric * back * folds, saturate(cover));
    } else if (type == 4) {
        float drop = step(0.62, h.w) * step(1.0 - 0.75 * (0.25 + 0.75 * h.z), f.y);
        col = lerp(col, float3(0.70, 0.68, 0.62) * back * (0.85 + 0.15 * step(0.5, frac(f.y * 40.0))), drop);
    }
    // from afar: rooms average out (as smaller mips would), no crawling speckle
    farK = smoothstep(0.12, 0.5, max(fwidth(f.x) * 0.5, fwidth(f.y)));
    float3 meanRoom = lerp(float3(0.50, 0.48, 0.44) * dayLight * 0.22, float3(1.0, 0.85, 0.65) * g_Window[1].y * 0.28, night);
    col = lerp(col, meanRoom, farK);
    }
    // glass: tint (base colour = transmission), Fresnel mirror of the sky, sun glint
    float cosv = saturate(dot(-d, Ng));
    float F = 0.06 + 0.94 * pow(1.0 - cosv, 5.0);
    float3 r = reflect(d, Ng);
    float3 env = SkyColor(float3(r.x, max(r.y, -0.2), r.z)) * lerp(0.35, 1.0, smoothstep(-0.12, 0.08, r.y));  // soft horizon
    env += g_SunColor.rgb * g_SunDir.w * pow(saturate(dot(r, g_SunDir.xyz)), 600.0) * 6.0 * (1.0 - farK);
    float3 glassT = g_BaseColor.rgb;
    float3 color = col * pow(max(glassT, 1e-3), 2.0 - night) * (1.0 - F) + env * F * lerp(1.0, 0.25, night);
    color += i.Extra.rgb * 0.08;  // selection tint, kept faint so a window's picture can be judged while choosing
    color = ApplyFog(color, i.WPos);
    if (g_Params2.y == 1.0) return float4(Ng * 0.5 + 0.5, 1.0);
    if (g_Params2.y == 2.0) return float4(col, 1.0);
    return float4(Tonemap(color), 1.0);
}
#endif

float4 main(in PSIn i, bool frontFace : SV_IsFrontFace) : SV_TARGET
{
#if WINDOW
    return WindowShade(i, frontFace);
#else
    return Shade(i, frontFace);
#endif
}
)";

inline constexpr const char* kShadowVS = R"(
cbuffer cbShadowPass
{
    float4x4 g_LightViewProj;
    float4   g_ShadowCamera;  // xyz camera position in metres
};
struct VSIn
{
    float3 Pos   : ATTRIB0;
    float3 Nrm   : ATTRIB1;
    float4 Tan   : ATTRIB2;
    float2 UV    : ATTRIB3;
    float4 R0    : ATTRIB4;
    float4 R1    : ATTRIB5;
    float4 R2    : ATTRIB6;
    float4 Extra : ATTRIB7;
};
struct PSIn
{
    float4 Pos : SV_POSITION;
    float2 UV  : TEXCOORD;
};
void main(in VSIn i, out PSIn o)
{
    float4 p = float4(i.Pos, 1.0);
    float3 w = float3(dot(i.R0, p), dot(i.R1, p), dot(i.R2, p)) + WindOffset(i.Pos, i.Extra);
    w = Rooted(w, i.Tan, i.R0, i.R1, i.R2, i.Extra, g_ShadowCamera.xyz);
    o.Pos = mul(float4(w, 1.0), g_LightViewProj);
    o.UV = i.UV;
}
)";

inline constexpr const char* kShadowMaskPS = R"(
cbuffer cbMaterial
{
    float4 g_BaseColor;
    float4 g_Material;
    float4 g_UVBase[2];    // V1.4: same layout as the mesh shader's cbMaterial
};
Texture2D g_Base;
SamplerState g_Base_sampler;
struct PSIn
{
    float4 Pos : SV_POSITION;
    float2 UV  : TEXCOORD;
};
void main(in PSIn i)
{
    float2 uv = float2(dot(g_UVBase[0].xyz, float3(i.UV, 1.0)), dot(g_UVBase[1].xyz, float3(i.UV, 1.0)));
    if (g_Base.Sample(g_Base_sampler, uv).a * g_BaseColor.a < g_Material.z)
        discard;
}
)";

inline constexpr const char* kSkyVS = R"(
struct PSIn
{
    float4 Pos : SV_POSITION;
    float2 NDC : NDC;
};
void main(in uint id : SV_VertexID, out PSIn o)
{
    float2 uv = float2((id << 1) & 2, id & 2);
    o.NDC = uv * float2(2.0, -2.0) + float2(-1.0, 1.0);
    o.Pos = float4(o.NDC, 0.0, 1.0);
}
)";

inline constexpr const char* kSkyPS = R"(
cbuffer cbSky
{
    float4x4 g_InvViewProj;
};
struct PSIn
{
    float4 Pos : SV_POSITION;
    float2 NDC : NDC;
};
float CloudHash(float3 p)
{
    p = frac(p * 0.1031);
    p += dot(p, p.yzx + 33.33);
    return frac((p.x + p.y) * p.z);
}
float CloudNoise(float3 p)
{
    float3 cell = floor(p), f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    return lerp(lerp(lerp(CloudHash(cell), CloudHash(cell + float3(1,0,0)), f.x),
                     lerp(CloudHash(cell + float3(0,1,0)), CloudHash(cell + float3(1,1,0)), f.x), f.y),
                lerp(lerp(CloudHash(cell + float3(0,0,1)), CloudHash(cell + float3(1,0,1)), f.x),
                     lerp(CloudHash(cell + float3(0,1,1)), CloudHash(cell + float3(1,1,1)), f.x), f.y), f.z);
}
float CloudDensity(float3 p)
{
    float h = (p.y - 1100.0) / 650.0;
    float shape = smoothstep(0.0, 0.15, h) * (1.0 - smoothstep(0.65, 1.0, h));
    float3 q = p * 0.0018;
    float n = CloudNoise(q) * 0.65 + CloudNoise(q * 2.03 + 17.0) * 0.25
            + CloudNoise(q * 4.07 + 39.0) * 0.10;
    return saturate((n - 0.55) * 5.0) * shape;  // fair-weather cover: mostly blue sky
}
float3 CloudSky(float3 dir)
{
    float3 background = SkyRadiance(dir,true);
    // County-world opt-in: legacy Castlefield and V1.4 lighting are unchanged.
    if (g_Weather.w < 0.5 || dir.y <= 0.025) return background;
    float start = max(0.0, (1100.0 - g_CameraPos.y) / dir.y);
    float finish = min(25000.0, (1750.0 - g_CameraPos.y) / dir.y);
    if (finish <= start) return background;
    // Low over the horizon the way through the layer is many kilometres long. With a fixed 24 steps each one is
    // longer than the smaller cloud shapes, and the samples fall in bands of equal distance: the striped ring round
    // the horizon. Steps of at most 110 m there, up to 64 of them.
    int steps = clamp(int(ceil((finish - start) / 110.0)), 24, 64);
    float stepM = (finish - start) / float(steps);
    float transmission = 1.0;
    float3 scattered = 0.0;
    float day = 1.0 - g_SunColor.w;
    // Bounded, deterministic volume integration; no temporal accumulation or screen noise.
    [loop] for (int k = 0; k < steps; ++k)
    {
        float3 p = g_CameraPos.xyz + dir * (start + (float(k) + 0.5) * stepM);
        float density = CloudDensity(p);
        if (density > 0.001)
        {
            float sunDensity = CloudDensity(p + g_SunDir.xyz * 180.0);
            float direct = exp(-sunDensity * 2.5);
            float3 light = lerp(float3(0.035,0.045,0.075), float3(0.35,0.42,0.53), day)
                         + g_SunColor.rgb * g_SunDir.w * direct * 0.65;
            float opacity = 1.0 - exp(-density * stepM * 0.008);
            scattered += transmission * opacity * light;
            transmission *= 1.0 - opacity;
            if (transmission < 0.015) break;
        }
    }
    // Aerial perspective keeps distant cloud banks from becoming a hard horizon strip.
    float haze = exp(-start / 24000.0) * smoothstep(0.025, 0.12, dir.y);
    return lerp(background, scattered + transmission * background, haze);
}
float4 main(in PSIn i) : SV_TARGET
{
    float4 far = mul(float4(i.NDC, 0.0001, 1.0), g_InvViewProj);
    float3 dir = normalize(far.xyz / far.w);
    return float4(Tonemap(WaterPath(CloudSky(dir),dir*10000.)), 1.0);
}
)";

// V1.5 screen-space ambient occlusion (county worlds): corners, kerbs, building feet and the ground under things
// darken a little, as they would under sky light. Occlusion is found at half resolution from the scene's depth by
// testing points in a hemisphere above each surface (normal-oriented, after Crytek/Mittring 2007 and the range check
// of Chapman's SSAO tutorial), then multiplied into the opaque scene with a small blur before sky and water.
inline constexpr const char* kAoCB = R"(
cbuffer cbAO
{
    float4x4 g_AOInvViewProj;
    float4x4 g_AOViewProj;
    float4   g_AOForward;   // xyz camera forward
    float4   g_AOParams;    // x radius m, y strength, z fade start m, w fade end m
    float4   g_AOSize;      // xy scene size px, zw occlusion size px
};
struct PSIn
{
    float4 Pos : SV_POSITION;
    float2 NDC : NDC;
};
)";
inline constexpr const char* kAoPS = R"(
Texture2DMS<float> g_Depth;
float LoadDepth(int2 p)
{
    p = clamp(p, int2(0, 0), int2(g_AOSize.xy) - 1);
    return g_Depth.Load(p, 0);
}
float3 AoPosition(float2 pixel, float depth)
{
    float2 ndc = float2(pixel.x / g_AOSize.x * 2.0 - 1.0, 1.0 - pixel.y / g_AOSize.y * 2.0);
    float4 p = mul(float4(ndc, depth, 1.0), g_AOInvViewProj);
    return p.xyz / p.w;
}
static const float kBayer[16] = {0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5};
float AoPattern(int2 p) { return (kBayer[(p.y & 3) * 4 + (p.x & 3)] + 0.5) / 16.0; }  // the 4x4 blur cancels it
float3 Side(float2 full, float centre, int2 at, int2 o)
{
    float d = LoadDepth(at + o);
    return AoPosition(full + float2(o), d > 0.0 ? d : centre);  // sky beside an edge: treat as flat
}
float main(in PSIn i) : SV_TARGET
{
    float2 full = floor(i.Pos.xy) * (g_AOSize.xy / g_AOSize.zw) + 0.5;
    int2 at = int2(full);
    float d = LoadDepth(at);
    if (d <= 0.0) return 1.0;  // sky (reversed Z)
    float3 P = AoPosition(full, d);
    float3 F = g_AOForward.xyz;
    float viewZ = dot(P, F);
    if (viewZ > g_AOParams.w) return 1.0;
    float3 px1 = Side(full, d, at, int2(1, 0)) - P, px0 = P - Side(full, d, at, int2(-1, 0));
    float3 py1 = Side(full, d, at, int2(0, 1)) - P, py0 = P - Side(full, d, at, int2(0, -1));
    float3 dx = abs(dot(px1, F)) < abs(dot(px0, F)) ? px1 : px0;  // the nearer side, so edges do not smear
    float3 dy = abs(dot(py1, F)) < abs(dot(py0, F)) ? py1 : py0;
    float3 N = normalize(cross(dy, dx));
    if (dot(N, -P) < 0.0) N = -N;
    float3 T = normalize(abs(N.y) < 0.99 ? cross(N, float3(0, 1, 0)) : cross(N, float3(1, 0, 0)));
    float3 B = cross(N, T);
    float radius = g_AOParams.x;
    float pattern = AoPattern(int2(i.Pos.xy));
    float spin = pattern * 6.2831853, jitter = frac(pattern * 5.0 + 0.37);
    float occlusion = 0.0;
    [unroll] for (int k = 0; k < 12; ++k)
    {
        float t = (float(k) + 0.5) / 12.0;
        float a = spin + float(k) * 2.39996323;  // golden angle
        float r = sqrt(t);
        float3 dir = T * (cos(a) * r) + B * (sin(a) * r) + N * sqrt(saturate(1.0 - t));
        float reach = lerp(0.15, 1.0, frac(t * 7.31 + jitter));
        float3 Q = P + dir * (reach * radius);
        float4 c = mul(float4(Q, 1.0), g_AOViewProj);
        if (c.w <= 0.0) continue;
        float2 pix = float2((c.x / c.w * 0.5 + 0.5) * g_AOSize.x, (0.5 - c.y / c.w * 0.5) * g_AOSize.y);
        if (any(pix < 0.0) || any(pix >= g_AOSize.xy)) continue;
        float sd = LoadDepth(int2(pix));
        if (sd <= 0.0) continue;
        float sceneZ = dot(AoPosition(pix, sd), F);
        float range = saturate(radius / max(abs(viewZ - sceneZ), 1e-3));
        occlusion += sceneZ < dot(Q, F) - (0.03 + 0.002 * viewZ) ? range : 0.0;
    }
    float ao = pow(saturate(1.0 - occlusion / 12.0), g_AOParams.y);
    return lerp(ao, 1.0, saturate((viewZ - g_AOParams.z) / max(g_AOParams.w - g_AOParams.z, 1.0)));
}
)";
inline constexpr const char* kAoApplyPS = R"(
Texture2D g_AO;
SamplerState g_AO_sampler;
float4 main(in PSIn i) : SV_TARGET
{
    float2 uv = i.Pos.xy / g_AOSize.xy, texel = 1.0 / g_AOSize.zw;
    float ao = 0.25 * (g_AO.Sample(g_AO_sampler, uv + texel * float2(-1.0, -1.0)).r
                     + g_AO.Sample(g_AO_sampler, uv + texel * float2( 1.0, -1.0)).r
                     + g_AO.Sample(g_AO_sampler, uv + texel * float2(-1.0,  1.0)).r
                     + g_AO.Sample(g_AO_sampler, uv + texel * float2( 1.0,  1.0)).r);
    return float4(ao.xxx, 1.0);
}
)";
inline constexpr const char* kWaterPS = R"(
cbuffer cbMaterial
{
    float4 g_BaseColor;
    float4 g_Material;
};
struct PSIn
{
    float4 Pos   : SV_POSITION;
    float3 WPos  : WORLD_POS;
    float3 Nrm   : NORMAL;
    float4 Tan   : TANGENT;
    float2 UV    : TEXCOORD;
    float4 Extra : EXTRA;
};
float2 Hash2(float2 p)
{
    p = float2(dot(p, float2(127.1, 311.7)), dot(p, float2(269.5, 183.3)));
    return frac(sin(p) * 43758.5453) * 2.0 - 1.0;
}
float Noise(float2 p)
{
    float2 i = floor(p), f = frac(p);
    float2 u = f * f * (3.0 - 2.0 * f);
    return lerp(lerp(dot(Hash2(i), f), dot(Hash2(i + float2(1, 0)), f - float2(1, 0)), u.x),
                lerp(dot(Hash2(i + float2(0, 1)), f - float2(0, 1)), dot(Hash2(i + float2(1, 1)), f - float2(1, 1)), u.x), u.y);
}
float4 main(in PSIn i) : SV_TARGET
{
    // Absolute world XZ for stable ripples: Extra.xy carries the camera world XZ modulo 1024.
    float2 p = i.WPos.xz + i.Extra.xy;
    if (g_WaterOrigin.z!=0 && i.Extra.w<-.5 && i.Extra.w>-1.5) {
        int2 cell=int2(floor(p*4.0))-g_WaterOrigin.xy;
        if (all(cell>=0) && all(cell<64)) {
            uint bit=uint(cell.y*64+cell.x);
            if ((g_WaterMask[bit>>7][(bit>>5)&3u] & (1u<<(bit&31u)))!=0u) discard;
        }
    }
    float t = g_Params2.z;
    float2 g = float2(Noise(p * 0.35 + t * 0.12) - Noise(p * 0.35 + float2(3.1, 7.7) - t * 0.09),
                      Noise(p * 0.8 + float2(5.2, 1.3) + t * 0.2) - Noise(p * 0.8 - t * 0.17));
    bool expedition = g_CameraPos.w < 0.5 && i.Extra.w < -0.5;
    bool coastal=expedition && i.Extra.w < -4.5;
    float shoreDepth=0, crest=0;
    float2 seaSlope=0;
    if (coastal) {
        if (i.Extra.w< -5.5 && i.Extra.w> -6.5 &&
            all(abs(p-16.*floor(i.Extra.xy/16.+.5))<48.)) discard;
        float d=i.Tan.w,phase=i.Tan.y;
        float column=i.Extra.z-i.UV.x;
        crest=CoastWave(d,phase,p,column);
        float stage=i.Extra.z+crest;
        shoreDepth=stage-i.UV.x;
        if (stage<i.UV.y || shoreDepth<=0) discard;
        seaSlope=2.*(float2(CoastWave(d+i.Tan.x*.5,phase,p+float2(.5,0),column),
                             CoastWave(d+i.Tan.z*.5,phase,p+float2(0,.5),column))-crest);
    }
    if (expedition && !coastal && i.Extra.w < -3.5) {
        float3 view = normalize(-i.WPos);
        float3 normal = normalize(i.Nrm + float3(g.x,0,g.y)*.18);
        float edge = pow(1-saturate(abs(dot(view,normal))),2);
        float3 sky = SkyRadiance(reflect(-view,normal),true);
        float3 jet = lerp(float3(.105,.23,.27)*saturate(g_SunDir.w),sky,.45+.5*edge);
        return float4(Tonemap(jet),.32+.41*edge);
    }
    bool puddle = expedition && !coastal && i.Extra.w < -2.5;
    float shallow = expedition ? 1.0 - smoothstep(0.0,puddle ? .12 : 1.0,i.UV.x) : 0.0;
    if (coastal) shallow=1.-smoothstep(.0,4.,shoreDepth);
    if (expedition) {
        float wave = sin(dot(p,float2(1.8,.72)) - t*1.2 + g.x*1.5);
        float ripple = Noise(p*float2(1.3,5.0) + float2(t*.4,-t*.52));
        // Short wavelets ride longer wind bands. Filter high frequencies at distance.
        float detail=1.0-smoothstep(12.0,76.0,length(i.WPos));
        float swell=sin(dot(p,float2(.39,-.52))+t*.86+g.y);
        g = (g*.76 + float2(.24*wave+.21*swell,.23*wave-.16*swell)
            + detail*float2(.32*ripple,.54*ripple)) * (1.0+.55*g_Weather.x) * (1.0-.42*shallow);
    }
    bool stream = expedition && !coastal && i.Extra.z > .5;
    if (stream) {
        // Follow drainage, blending offset phases so gradients never stretch indefinitely.
        float phase = frac(t*.31);
        float other = frac(phase+.5);
        float2 flow = i.Tan.xz;
        float drift = lerp(Noise((p-flow*phase*1.5)*5.0), Noise((p-flow*other*1.5)*5.0), abs(2*phase-1));
        float2 crossFlow=float2(-flow.y,flow.x);
        // Do not multiply a varying tangent by absolute world position at bends.
        float ridges=Noise(p*2.7-flow*tanh(sin(t*.9))*.32+drift*.48)*.43;
        g = .57*g + (drift+ridges)*flow*(1.1-.75*shallow)+crossFlow*drift*.28;
    }
    // Capillary slopes in metres. Fade before subpixel waves alias at grazing angles.
    if (expedition && !puddle) {
        float footprint=max(length(ddx(p)),length(ddy(p)));
        float band=1.-smoothstep(.025,.19,footprint);
        // Rotate and warp independent noise octaves. No repeating wave lattice.
        float2 q=p+g*.38;
        float2 r=float2(.83*q.x+.557*q.y,.83*q.y-.557*q.x);
        float2 wind=float2(.52,-.27)*t;
        float2 chop=float2(Noise(r*float2(3.3,1.8)+wind),Noise(q*float2(2.7,4.1)-wind.yx));
        float2 fine=float2(Noise(q*7.9+chop-wind),Noise(r*11.3+chop+wind.yx));
        float strength=coastal?1.:(stream?.58:.38);
        g+=strength*(chop*1.45*(1.-smoothstep(.07,.45,footprint))+fine*band*1.12);
    }
    float3 N = normalize(float3(g.x * 0.12, 1.0, g.y * 0.12));
    if (coastal) {
        N=normalize(N-float3(seaSlope.x,0,seaSlope.y));
    }
    float3 V = normalize(-i.WPos);
    if (expedition && g_WaterOrigin.w>0 && i.WPos.y>0 && !puddle) {
        float3 ray=-V;
        float facing=saturate(dot(ray,N));
        float window=smoothstep(.63,.71,facing);
        float3 above=refract(ray,-N,1.333);
        float3 light=SkyRadiance(lerp(float3(0,1,0),above,window),true);
        float3 underside=float3(.008,.076,.097)*(.12+saturate(g_SunDir.w))*(.86+.38*g.x);
        return float4(Tonemap(WaterPath(lerp(underside,light,window),i.WPos)),.99-.08*window);
    }
    float fres = 0.02 + 0.98 * pow(1.0 - saturate(dot(N, V)), 5.0);
    float3 refl = SkyRadiance(reflect(-V, N),true);
    float3 H = normalize(V + g_SunDir.xyz);
    float spec = pow(saturate(dot(N, H)), 400.0) * 6.0 * g_SunDir.w;
    float3 deep = lerp(g_BaseColor.rgb,float3(.091,.157,.111),shallow);
    if (expedition) {
        float grazing=pow(1.0-saturate(dot(N,V)),4.2);
        fres=.035+.82*grazing;
        // Keep some body colour under grazing reflections and break up the sun path.
        deep=lerp(float3(.009,.086,.128),float3(.075,.235,.182),shallow);
        refl*=float3(.70,.85,.98);
        spec*=.39;
    }
    float illumination = stream ? .003 + .997*saturate(g_SunDir.w*.45) : .3 + .7*saturate(g_SunDir.y);
    float3 color = lerp(deep * illumination, refl, fres) + g_SunColor.rgb * spec;
    if (expedition && !puddle) {
        float sun=saturate(g_SunDir.w*.34);
        float back=saturate(dot(-V,g_SunDir.xyz));
        // Transmission depends on a short optical path, with a green-blue
        // shift in the shallows and a darker floor where the view passes through more water.
        float ridge=coastal?smoothstep(-.28,.86,crest+.14*g.x):saturate(.42+.52*g.y);
        float face=saturate(dot(N,V)*3.);
        float openSea=coastal?smoothstep(1.4,5.2,shoreDepth-crest):0.;
        float lip=saturate(.18+2.8*dot(N.xz,-g_SunDir.xz)+.31*g.y);
        float transmission=ridge*(.18+.82*back*back)*sun*(.42+.58*face);
        transmission*=lerp(1.,.08+.68*lip*ridge,openSea);
        float3 body=deep*illumination*(coastal?lerp(.34+.74*ridge,.71+.18*ridge,openSea):.89);
        body+=float3(.012,.38,.31)*transmission*(coastal?1.:.26);
        float optical=coastal?shoreDepth:max(0.,i.UV.x);
        body=lerp(body,float3(.034,.29,.24)*illumination,
                  (1.-smoothstep(.24,3.4,optical))*.52);
        // Separate sky from the solar disk so the latter resolves as warm glints.
        float h=saturate(reflect(-V,N).y);
        float3 sky=lerp(g_SkyHorizon.rgb,g_SkyZenith.rgb,sqrt(h));
        float rough=saturate(g_Weather.x+.25*shallow);
        float mirror=fres*(coastal?lerp(.36+.28*ridge,.57,openSea):.63)*(1.-.23*rough);
        float alignment=saturate(dot(N,H));
        float glint=pow(alignment,lerp(1850.,820.,rough))*(1.-.57*rough);
        color=lerp(body,sky*float3(.68,.88,.99),mirror)
             +g_SunColor.rgb*float3(1.,.87,.62)*sun*(glint*4.2+.16*pow(alignment,90.));
    }
    color = i.Extra.w < -0.5 ? LandscapeFog(color, i.WPos) : ApplyFog(color, i.WPos);
    float opacity = lerp(g_BaseColor.a - shallow*.54, 1.0, fres);
    if (expedition && !stream)
        opacity=lerp(.095,.89,smoothstep(.04,.96,i.UV.x))+fres*.19;
    // A thin film still reflects the sky. Never apply the river shoreline cutoff to a pour.
    if (puddle) {
        // Fixed ground detail breaks up the meniscus without making a resting pool crawl.
        float edge = i.UV.y + .16*Noise(p*13.0) + .08*Noise(p*38.0);
        float film = smoothstep(.10,.52,edge);
        float pool = smoothstep(.25,.75,edge)*smoothstep(.0003,.012,i.UV.x);
        float3 wet = float3(.016,.025,.020)*illumination;
        color = lerp(wet,lerp(color,refl,.32),saturate(pool+.6*fres));
        opacity = film*(.29+.21*pool+.4*fres);
    }
    opacity=saturate(opacity);
    if (stream) opacity *= smoothstep(.16,.42,i.UV.x)*lerp(.63,.96,fres);
    if (coastal) {
        float2 churn=p+i.Tan.xz*(crest*.72+.16*sin(i.Tan.w*.6+t*1.2));
        float lace=Noise(churn*1.7+t*.28)+.51*Noise(churn*6.5-t*.41)+.27*Noise(p*18.+t*.78);
        float edge=shoreDepth+.11*lace+.11*Noise(p*.54);
        float wash=1.-smoothstep(.05,.46,edge);
        float breaker=(1.-smoothstep(.0,.14,abs(edge-.32-.08*g.x)))*.86;
        float spilling=smoothstep(.13,.42,crest)*(1.-smoothstep(.45,2.4,shoreDepth));
        // A porous advancing fringe. Filter the smallest bubbles down to mean coverage.
        float2 cells=churn*9.+float2(.23,-.31)*t+g*.56+lace*1.7;
        float2 bubble=frac(cells)-.5;
        float ring=1.-smoothstep(.04,.135,abs(length(bubble)-.29));
        float resolved=1.-smoothstep(.18,.68,length(fwidth(cells)));
        float froth=lerp(.31,ring,resolved);
        float fringe=smoothstep(.025,.24,shoreDepth+.16*lace+.075*g.y);
        float whitecap=smoothstep(.59,1.14,crest)*smoothstep(.13,.48,length(seaSlope)+.26*lace);
        float foam=saturate(.82*wash+breaker+spilling+.59*whitecap)*smoothstep(-.32,.32,lace+.24*froth)
                   *lerp(.22+.48*froth,1.,fringe);
        color=lerp(color,float3(.77,.88,.88)*illumination,.91*foam);
        float path=shoreDepth/max(.24,abs(dot(N,V)));
        opacity=saturate(.08+.87*(1.-exp(-.56*path))+fres*.23+foam*.74)*smoothstep(.0,.13,shoreDepth)*(.19+.81*fringe);
    }
    return float4(Tonemap(color), opacity);
}
)";

inline constexpr const char* kLineVS = R"(
struct VSIn
{
    float3 Pos : ATTRIB0;
    float4 Col : ATTRIB1;
};
struct PSIn
{
    float4 Pos : SV_POSITION;
    float4 Col : COLOR;
};
void main(in VSIn i, out PSIn o)
{
    o.Pos = mul(float4(i.Pos, 1.0), g_ViewProj);
    o.Col = i.Col;
}
)";

inline constexpr const char* kLinePS = R"(
struct PSIn
{
    float4 Pos : SV_POSITION;
    float4 Col : COLOR;
};
float4 main(in PSIn i) : SV_TARGET
{
    return i.Col;
}
)";

inline constexpr const char* kImGuiVS = R"(
cbuffer cbUI
{
    float4x4 g_Proj;
};
struct VSIn
{
    float2 Pos : ATTRIB0;
    float2 UV  : ATTRIB1;
    float4 Col : ATTRIB2;
};
struct PSIn
{
    float4 Pos : SV_POSITION;
    float4 Col : COLOR;
    float2 UV  : TEXCOORD;
};
void main(in VSIn i, out PSIn o)
{
    o.Pos = mul(float4(i.Pos, 0.0, 1.0), g_Proj);
    o.Col = i.Col;
    o.UV = i.UV;
}
)";

inline constexpr const char* kImGuiPS = R"(
Texture2D g_Texture;
SamplerState g_Texture_sampler;
struct PSIn
{
    float4 Pos : SV_POSITION;
    float4 Col : COLOR;
    float2 UV  : TEXCOORD;
};
float4 main(in PSIn i) : SV_TARGET
{
    float4 c = i.Col * g_Texture.Sample(g_Texture_sampler, i.UV);
    return c;
}
)";

}  // namespace bm::shaders
