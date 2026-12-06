// Test material for static EveRootTransform geometry in the follow-camera capture.
#include "../../../shaders/include/Carbon/SpaceScene/PerSceneData.fxh"

EveSpaceSceneDataVS PerFrameVS : register(PERFRAME_VS_STARTREGISTER);

struct ObjectTransforms
{
    float4x4 WorldMat : World;
} PerObjectVS : register(PEROBJECT_VS_STARTREGISTER);

float4 FixtureColor = float4(0.35, 0.50, 0.62, 1.0);

struct FixtureVertex
{
    float4 position : SV_Position;
    float3 world : TEXCOORD0;
};

FixtureVertex FixtureVS(float3 position : POSITION)
{
    FixtureVertex v;
    float4 world = mul(float4(position, 1), PerObjectVS.WorldMat);
    v.position = mul(world, PerFrameVS.ViewProjectionMat);
    v.world = world.xyz;
    return v;
}

float4 FixturePS(FixtureVertex v) : SV_Target
{
    // A fixed world-space light gives each face shape without a packed normal input.
    float3 n = normalize(cross(ddx(v.world), ddy(v.world)));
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


