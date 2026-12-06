// Pass an arbitrary planar triangle or quad to the normal EveSpaceScene pipeline.
// The unit CMF supplies reusable quad indices. Only its -Z square survives.
#include "../../shaders/include/Carbon/SpaceScene/PerSceneData.fxh"

EveSpaceSceneDataVS PerFrameVS : register(PERFRAME_VS_STARTREGISTER);
struct ObjectTransforms { float4x4 WorldMat : World; } PerObjectVS : register(PEROBJECT_VS_STARTREGISTER);
float4 Corner0, Corner1, Corner2, Corner3;
float4 Uv01, Uv23;
float4 PatchColor;
struct Vertex { float4 position : SV_Position; float2 uv : TEXCOORD0; float2 keep : SV_ClipDistance0; };

Vertex VS(float3 corner : POSITION)
{
    // Fold both indexed squares onto the patch. All connecting triangles have
    // zero area. Repeating the last corner turns the patch into one triangle.
    bool right = corner.x > 0;
    float4 p = corner.y > 0 ? (right ? Corner2 : Corner3) : (right ? Corner1 : Corner0);
    float4 world = mul(float4(p.xyz,1),PerObjectVS.WorldMat);
    Vertex o;
    o.uv = corner.y > 0 ? (right ? Uv23.xy : Uv23.zw) : (right ? Uv01.zw : Uv01.xy);
    o.position = mul(world,PerFrameVS.ViewProjectionMat);
    // p.w is 1 only for the uncut parent's two open-mouth views.
    o.keep = float2(-corner.z, lerp(1,world.z,p.w));
    return o;
}

float4 Surface(Vertex v) : SV_Target
{
    bool cut = PatchColor.w > 0;
    float halfWidth = cut ? PatchColor.w : .5;
    float edge = max(abs(v.uv.x)-halfWidth,abs(v.uv.y)-.5);
    float fw = max(fwidth(edge), .001);
    float seam = smoothstep(-.028-fw,-.028+fw,edge);
    float3 color = PatchColor.rgb * lerp(1,.36,seam);
    if (cut) color *= .90 + .10*cos(38*(v.uv.x-v.uv.y));
    return float4(color,1);
}
technique Main
{
    pass P0
    {
        ZEnable=TRUE; ZWriteEnable=TRUE; ZFunc=LESSEQUAL; CullMode=NONE; AlphaBlendEnable=FALSE;
        VertexShader=compile vs_5_0 VS(); PixelShader=compile ps_5_0 Surface();
    }
}
technique Depth
{
    pass P0
    {
        ZEnable=TRUE; ZWriteEnable=TRUE; ZFunc=LESSEQUAL; CullMode=NONE;
        VertexShader=compile vs_5_0 VS(); PixelShader=NULL;
    }
}
