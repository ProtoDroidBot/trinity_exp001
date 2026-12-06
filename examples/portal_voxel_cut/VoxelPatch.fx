// Pass an arbitrary planar triangle or quad to the normal EveSpaceScene pipeline.
// The unit CMF supplies reusable quad indices. Only its -Z square survives.
#include "../../shaders/include/Carbon/SpaceScene/PerSceneData.fxh"

EveSpaceSceneDataVS PerFrameVS : register(PERFRAME_VS_STARTREGISTER);
struct ObjectTransforms { float4x4 WorldMat : World; } PerObjectVS : register(PEROBJECT_VS_STARTREGISTER);
float4 Corner0, Corner1, Corner2, Corner3;
float4 Uv01, Uv23;
float4 CellZ = float4(0,0,0,0);
float4 PatchColor;
struct Vertex { float4 position : SV_Position; float3 uv : TEXCOORD0; float2 keep : SV_ClipDistance0; };

Vertex VS(float3 corner : POSITION)
{
    // Fold both indexed squares onto the patch. All connecting triangles have
    // zero area. Repeating the last corner turns the patch into one triangle.
    bool right = corner.x > 0;
    float4 p = corner.y > 0 ? (right ? Corner2 : Corner3) : (right ? Corner1 : Corner0);
    float4 world = mul(float4(p.xyz,1),PerObjectVS.WorldMat);
    Vertex o;
    o.uv.xy = corner.y > 0 ? (right ? Uv23.xy : Uv23.zw) : (right ? Uv01.zw : Uv01.xy);
    o.uv.z = corner.y > 0 ? (right ? CellZ.z : CellZ.w) : (right ? CellZ.y : CellZ.x);
    o.position = mul(world,PerFrameVS.ViewProjectionMat);
    // p.w is 1 only for the uncut parent's two open-mouth views.
    o.keep = float2(-corner.z, lerp(1,world.z,p.w));
    return o;
}

float4 Surface(Vertex v) : SV_Target
{
    // The U inspection bay has one large reference plane, sampled in metres.
    // Filter line coverage in screen space so a distant grid stays continuous.
    if (PatchColor.w < 0)
    {
        float2 cell = v.uv.xy * .5;
        float2 distance = abs(frac(cell + .5) - .5) / max(fwidth(cell),.0001);
        float coverage = 1 - smoothstep(.05, .92, min(distance.x,distance.y));
        return float4(PatchColor.rgb * (1 + .46*coverage),1);
    }
    bool cut = PatchColor.w > 0;
    float halfWidth = cut ? PatchColor.w : .5;
    float edge = max(abs(v.uv.x)-halfWidth,abs(v.uv.y)-.5);
    // A cut polygon can have up to six edges. A boundary is where any of
    // the three original cell coordinates reaches ±.5. Internal triangle
    // diagonals share all coordinates and never leave lines on the cap.
    edge = max(edge,abs(v.uv.z)-.5);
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
