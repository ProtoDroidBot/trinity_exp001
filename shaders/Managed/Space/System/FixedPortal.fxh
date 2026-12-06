float4 PortalCenterClip;
float4 PortalXClip;
float4 PortalYClip;
Texture2D<float4> PortalExitColor;

struct FixedPortalVertex
{
    float4 position : SV_Position;
    float2 disk : TEXCOORD0;
    float2 depthZW : TEXCOORD1;
};

FixedPortalVertex FixedPortalVS(float4 quad : POSITION)
{
    FixedPortalVertex v;
    v.disk = quad.xy;
    v.position = PortalCenterClip + quad.x * PortalXClip + quad.y * PortalYClip;
    v.depthZW = v.position.zw;
    // Keep the entrance visible up to the instant the eye crosses it. Clip
    // X/Y/W normally. The pixel shader supplies the true local depth.
    v.position.z = 0.5 * v.position.w;
    return v;
}

struct FixedPortalPixel
{
    float4 color : SV_Target;
    float depth : SV_Depth;
};

FixedPortalPixel FixedPortalPS(FixedPortalVertex v)
{
    clip(1.0 - dot(v.disk, v.disk));
    clip(v.depthZW.x);  // Original reversed-Z far plane.
    // Both cameras share clip X/Y/W. Sampling the same pixel keeps parallax
    // correct for any viewpoint and avoids stretching the image over disk UVs.
    FixedPortalPixel p;
    p.color = PortalExitColor.Load(int3(int2(v.position.xy), 0));
    p.depth = min(v.depthZW.x / v.depthZW.y, 1.0);
    return p;
}
