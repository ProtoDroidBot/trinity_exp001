#include "FixedPortal.fxh"

// Preserve the standalone disk shader's bindings. The managed effect also
// accepts a conservative sphere mesh and six live perspective captures.
float4 PortalSphere; // center relative to the eye, radius (zero for disks)
float4 PortalZClip;
Texture2D<float4> PortalNX;
Texture2D<float4> PortalPY;
Texture2D<float4> PortalNY;
Texture2D<float4> PortalPZ;
Texture2D<float4> PortalNZ;

struct ApertureVertex
{
    float4 position : SV_Position;
    float2 disk : TEXCOORD0;
    float2 depthZW : TEXCOORD1;
    float3 ray : TEXCOORD2;
};

ApertureVertex ApertureVS(float4 vertex : POSITION)
{
    FixedPortalVertex flat = FixedPortalVS(vertex);
    ApertureVertex v;
    v.position = flat.position;
    v.disk = flat.disk;
    v.depthZW = flat.depthZW;
    v.ray = 0;
    if (PortalSphere.w > 0)
    {
        v.position += vertex.z * PortalZClip;
        v.position.z = 0.5 * v.position.w;
        v.ray = PortalSphere.xyz + vertex.xyz * PortalSphere.w;
    }
    return v;
}

// FaceView uses right-handed cameras. Resolve ties consistently along
// diagonals, then clamp to the last texel on the shared edge.
float4 LiveExit(float3 d)
{
    uint width, height;
    PortalExitColor.GetDimensions(width, height);
    float3 a = abs(d);
    float2 uv;
    uint face;
    if (a.x >= max(a.y, a.z))
    {
        face = d.x > 0 ? 0 : 1;
        uv = float2(sign(d.x) * d.z, -d.y) / a.x;
    }
    else if (a.y >= a.z)
    {
        face = d.y > 0 ? 2 : 3;
        uv = float2(-d.x, sign(d.y) * d.z) / a.y;
    }
    else
    {
        face = d.z > 0 ? 4 : 5;
        uv = float2(-sign(d.z) * d.x, -d.y) / a.z;
    }
    int2 size = int2(width, height);
    int3 pixel = int3(clamp(int2((0.5 + 0.5 * uv) * size), 0, size - 1), 0);
    // Keep the six returns in one exhaustive chain for FXC's SM5 flow analysis.
    if (face == 0) return PortalExitColor.Load(pixel);
    else if (face == 1) return PortalNX.Load(pixel);
    else if (face == 2) return PortalPY.Load(pixel);
    else if (face == 3) return PortalNY.Load(pixel);
    else if (face == 4) return PortalPZ.Load(pixel);
    else return PortalNZ.Load(pixel);
}

FixedPortalPixel AperturePS(ApertureVertex v)
{
    if (PortalSphere.w <= 0)
    {
        FixedPortalVertex flat;
        flat.position = v.position;
        flat.disk = v.disk;
        flat.depthZW = v.depthZW;
        return FixedPortalPS(flat);
    }
    float3 ray = normalize(v.ray);
    float3 center = PortalSphere.xyz / PortalSphere.w;
    float along = dot(center, ray);
    float3 perpendicular = cross(ray, center);
    float h2 = 1.0 - dot(perpendicular, perpendicular);
    clip(min(along, h2));
    float3 n = normalize(cross(ray, perpendicular) - ray * sqrt(max(0.0, h2)));
    float2 zw = PortalCenterClip.zw + n.x * PortalXClip.zw + n.y * PortalYClip.zw + n.z * PortalZClip.zw;
    clip(min(zw.x, zw.y));
    // Same proper rotation as the server, M (I - 2 n n^T), M flips X.
    float3 outgoing = reflect(ray, n) * float3(-1, 1, 1);
    FixedPortalPixel p;
    p.color = LiveExit(outgoing);
    // Keep the boundary legible even when both skies are almost black.
    float rim = 1.0 - smoothstep(0.0, 0.24, sqrt(max(0.0, h2)));
    p.color.rgb += rim * float3(0.08, 0.32, 0.48);
    p.depth = saturate(zw.x / zw.y);
    return p;
}

technique Main
{
    pass P0
    {
        CullMode = NONE;
        ZEnable = TRUE;
        ZWriteEnable = TRUE;
        // Trinity inverts this comparison for the space scene's reversed Z.
        ZFunc = LessEqual;
        AlphaTestEnable = FALSE;
        AlphaBlendEnable = FALSE;
        VertexShader = compile vs_5_0 ApertureVS();
        PixelShader = compile ps_5_0 AperturePS();
    }
}
