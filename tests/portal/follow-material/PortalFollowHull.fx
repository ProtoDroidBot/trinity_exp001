// Ship material for the two independently clipped instances in the follow-camera capture.
#include "../../../shaders/include/Carbon/SpaceScene/PerSceneData.fxh"
#include "../../../shaders/include/Carbon/SpaceScene/PortalHullClip.fxh"

EveSpaceSceneDataVS PerFrameVS : register(PERFRAME_VS_STARTREGISTER);

struct ObjectTransforms
{
    float4x4 WorldMat : World;
} PerObjectVS : register(PEROBJECT_VS_STARTREGISTER);

float4 FixtureColor = float4(0.35, 0.50, 0.62, 1.0);

struct FixtureVertex
{
    float4 position : SV_Position;
    float3 localPosition : TEXCOORD0;
    float clipDistance : SV_ClipDistance0;
};

FixtureVertex FixtureVS(float3 position : POSITION)
{
    FixtureVertex v;
    float4 world = mul(float4(position, 1), PerObjectVS.WorldMat);
    v.position = mul(world, PerFrameVS.ViewProjectionMat);
    v.localPosition = position;
    v.clipDistance = PortalHullClipDistance(position);
    return v;
}

float4 FixturePS(FixtureVertex v) : SV_Target
{
    // Both halves use the same hull-space light as they pass through the portal half-turn.
    float3 n = normalize(cross(ddx(v.localPosition), ddy(v.localPosition)));
    float shade = 0.42 + 0.58 * abs(dot(n, normalize(float3(-0.32, 0.73, -0.64))));
    return float4(FixtureColor.rgb * shade, 1);
}

technique Main
{
    pass P0
    {
        ZEnable = TRUE;
        ZWriteEnable = TRUE;
        ZFunc = LESSEQUAL;
        CullMode = NONE;
        AlphaBlendEnable = FALSE;
        VertexShader = compile vs_5_0 FixtureVS();
        PixelShader = compile ps_5_0 FixturePS();
    }
}

technique Depth
{
    pass P0
    {
        ZEnable = TRUE;
        ZWriteEnable = TRUE;
        ZFunc = LESSEQUAL;
        CullMode = NONE;
        VertexShader = compile vs_5_0 FixtureVS();
        PixelShader = NULL;
    }
}



