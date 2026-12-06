#include "FixedPortal.fxh"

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
        VertexShader = compile vs_5_0 FixedPortalVS();
        PixelShader = compile ps_5_0 FixedPortalPS();
    }
}
