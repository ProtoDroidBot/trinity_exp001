#ifndef CARBON_PORTAL_HULL_CLIP_FXH
#define CARBON_PORTAL_HULL_CLIP_FXH

// Supply one plane per draw in authored hull space, before the instance transform.
// A nonnegative result survives clipping. With this default every vertex survives.
float4 PortalHullClipPlane = float4(0.0, 0.0, 0.0, 1.0);

// Emit this value with SV_ClipDistance0 in each pass that writes color or depth.
// A distance linear in position also clips triangles whose vertices straddle the plane.
float PortalHullClipDistance(float3 localPosition)
{
    return dot(float4(localPosition, 1.0), PortalHullClipPlane);
}

#endif
