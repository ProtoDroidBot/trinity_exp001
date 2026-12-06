// One authored unit cube per occupied cell. Face flags come from six-neighbour occupancy.
#include "../../shaders/include/Carbon/SpaceScene/PerSceneData.fxh"

EveSpaceSceneDataVS PerFrameVS : register(PERFRAME_VS_STARTREGISTER);
struct ObjectTransforms { float4x4 WorldMat : World; } PerObjectVS : register(PEROBJECT_VS_STARTREGISTER);
float4 FacePlus = float4(1,1,1,0);
float4 FaceMinus = float4(1,1,1,0);
float4 KeepPlane = float4(0,0,0,1);
float4 CellTint = float4(.04,.55,.65,1);
float4 PieceSize = float4(1,1,1,0);
float4 MaterialOffset = float4(0,0,0,0);

struct Vertex { float4 position : SV_Position; float3 local : TEXCOORD0; float distance : SV_ClipDistance0; };
Vertex VS(float3 pos : POSITION)
{
    Vertex o;
    o.local = pos;
    o.position = mul(mul(float4(pos,1),PerObjectVS.WorldMat),PerFrameVS.ViewProjectionMat);
    o.distance = dot(float4(pos,1), KeepPlane);
    return o;
}

float4 Surface(Vertex v) : SV_Target
{
    // The local face normal is axis-aligned. Use derivatives to avoid an ambiguous
    // axis at corners or clipped vertices. The authored cube ranges from -.5 to .5.
    float3 n = abs(cross(ddx(v.local),ddy(v.local)));
    int axis = (n.x > n.y && n.x > n.z) ? 0 : (n.y > n.z ? 1 : 2);
    float flag = v.local[axis] > 0 ? FacePlus[axis] : FaceMinus[axis];
    clip(flag - .5);
    // Units are metres from the source voxel center in endpoint axes. A half
    // cell keeps the corresponding half of its old texture and grid spacing.
    float3 cell = v.local * PieceSize.xyz + MaterialOffset.xyz;
    float2 uv = axis == 0 ? cell.yz : (axis == 1 ? cell.xz : cell.xy);
    float edge = max(abs(uv.x),abs(uv.y));
    float fw = max(fwidth(edge), .001);
    float seam = smoothstep(.472-fw,.472+fw,edge);
    float shade = axis == 1 ? 1. : (axis == 0 ? .64 : .82);
    float3 color = CellTint.rgb * shade * lerp(1,.36,seam);
    if (flag > 1.5)
    {
        // Exposed interior of this cell. Closely spaced diagonal tooling marks.
        float stripe = .5 + .5 * cos(38*(uv.x-uv.y));
        color = float3(.98,.30,.045) * (.80+.20*stripe) * lerp(1,.36,seam);
    }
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
        VertexShader=compile vs_5_0 VS(); PixelShader=compile ps_5_0 Surface();
    }
}
