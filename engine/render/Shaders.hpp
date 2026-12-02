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
    float4   g_CameraPos;       // V1.3: camera world position (runtime axes, m) - world-space terrain tiling
    float4   g_Weather;         // V1.4: x wetness 0..1, y shadow cascade blend band (fraction of a cascade, 0 = off)
};

static const float PI = 3.14159265;

float3 SkyColor(float3 dir)
{
    float h = dir.y;
    float3 sky = lerp(g_SkyHorizon.rgb, g_SkyZenith.rgb, pow(saturate(h), 0.45));
    float3 below = lerp(g_SkyHorizon.rgb, g_Ground.rgb, saturate(-h * 4.0));
    float3 c = h >= 0.0 ? sky : below;
    float sun = saturate(dot(dir, g_SunDir.xyz));
    c += g_SunColor.rgb * (pow(sun, 900.0) * 30.0 + pow(sun, 8.0) * 0.25) * g_SunDir.w * 0.25;
    return c;
}

float3 Tonemap(float3 x)
{
    x *= g_Params.y;
    const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;  // ACES (Narkowicz)
    return saturate((x * (a * x + b)) / (x * (c * x + d) + e));
}

float3 ApplyFog(float3 color, float3 wpos)
{
    float dist = length(wpos);
    float3 dir = wpos / max(dist, 1e-3);
    float heightFalloff = exp(-max(wpos.y + g_ViewForward.w, 0.0) * 0.02);
    float f = 1.0 - exp(-dist * g_Params.w * heightFalloff);
    return lerp(color, SkyColor(float3(dir.x, max(dir.y, 0.02), dir.z)), saturate(f));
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
    float3 n = float3(dot(i.R0.xyz, i.Nrm), dot(i.R1.xyz, i.Nrm), dot(i.R2.xyz, i.Nrm));
    float3 t = float3(dot(i.R0.xyz, i.Tan.xyz), dot(i.R1.xyz, i.Tan.xyz), dot(i.R2.xyz, i.Tan.xyz));
    o.Pos = mul(float4(w, 1.0), g_ViewProj);
    o.WPos = w;
    o.Nrm = normalize(n);
    o.Tan = float4(normalize(t), i.Tan.w);
    o.UV = i.UV;
    o.Extra = i.Extra;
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
void WetSurface(float3 wposRel, float3 Ngeo, float metal, inout float3 albedo, inout float rough, inout float3 N)
{
    float wet = g_Weather.x;
    float up = saturate(Ngeo.y * 2.0 - 0.6);
    float soak = wet * lerp(0.35, 1.0, up) * (1.0 - metal);
    albedo = lerp(albedo, albedo * albedo, soak * 0.55);
    rough = lerp(rough, rough * 0.55 + 0.06, wet * lerp(0.4, 1.0, up));     // a sheen, not a mirror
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
    int layers = (int)g_LayerInfo.x;
    float4 w = float4(saturate(1.0 - sw.r - sw.g - sw.b), sw.r, sw.g, sw.b);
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
    float ao = ormSum.r;
    float rough = clamp(ormSum.g, 0.045, 1.0);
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
    if (!frontFace)
        N = -N;
    float3 T = normalize(i.Tan.xyz - N * dot(N, i.Tan.xyz));
    // Contract (ASSET_CONTRACT_V1 1.1): B = w * cross(N, T) points towards image-up (decreasing v),
    // so the +Y (OpenGL/glTF) green channel maps directly onto B, as in the glTF sample viewer.
    float3 B = cross(N, T) * i.Tan.w;
    float3 Ngeo = N;
    N = normalize(T * nt.x + B * nt.y + N * nt.z);
    if (dot(g_Var[0], 1.0.xxxx) > 0.0)
        SurfaceVariation(i.WPos, Ngeo, base.rgb, rough, N);
#endif
    if (g_Weather.x > 0.0)
        WetSurface(i.WPos, normalize(i.Nrm), metal, base.rgb, rough, N);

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
    color += albedo * g_Material.w * g_SunColor.w;  // emissive (street lamps, lit windows): on at night
    color += i.Extra.rgb;  // editor/debug highlight
    color = ApplyFog(color, i.WPos);
    if (g_Params2.y == 1.0)
        return float4(N * 0.5 + 0.5, 1.0);
    if (g_Params2.y == 2.0)
        return float4(albedo, 1.0);
    return float4(Tonemap(color), base.a);
}

float4 main(in PSIn i, bool frontFace : SV_IsFrontFace) : SV_TARGET
{
    return Shade(i, frontFace);
}
)";

inline constexpr const char* kShadowVS = R"(
cbuffer cbShadowPass
{
    float4x4 g_LightViewProj;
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
    float3 w = float3(dot(i.R0, p), dot(i.R1, p), dot(i.R2, p));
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
float4 main(in PSIn i) : SV_TARGET
{
    float4 far = mul(float4(i.NDC, 0.0001, 1.0), g_InvViewProj);
    float3 dir = normalize(far.xyz / far.w);
    return float4(Tonemap(SkyColor(dir)), 1.0);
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
    float t = g_Params2.z;
    float2 g = float2(Noise(p * 0.35 + t * 0.12) - Noise(p * 0.35 + float2(3.1, 7.7) - t * 0.09),
                      Noise(p * 0.8 + float2(5.2, 1.3) + t * 0.2) - Noise(p * 0.8 - t * 0.17));
    float3 N = normalize(float3(g.x * 0.12, 1.0, g.y * 0.12));
    float3 V = normalize(-i.WPos);
    float fres = 0.02 + 0.98 * pow(1.0 - saturate(dot(N, V)), 5.0);
    float3 refl = SkyColor(reflect(-V, N));
    float3 H = normalize(V + g_SunDir.xyz);
    float spec = pow(saturate(dot(N, H)), 400.0) * 6.0 * g_SunDir.w;
    float3 deep = g_BaseColor.rgb;
    float3 color = lerp(deep * (0.3 + 0.7 * saturate(g_SunDir.y)), refl, fres) + g_SunColor.rgb * spec;
    color = ApplyFog(color, i.WPos);
    return float4(Tonemap(color), lerp(g_BaseColor.a, 1.0, fres));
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
