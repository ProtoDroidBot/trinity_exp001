#pragma once

#include <CcpMath.h>

class Tr2RenderContext;
class Tr2Effect;
class Tr2TextureAL;

constexpr const char* EveFixedPortalEffectPath = "res:/Graphics/Effect/Managed/Space/System/FixedPortal.fx";

// Call with the main HDR target and writable local depth bound. The destination
// must already be detached. Pass null faces for a full-resolution disk or
// six square scene captures in FaceView order for a spherical opening.
void DrawEveFixedPortalAperture( Tr2RenderContext& context, Tr2Effect* effect, const Tr2TextureAL& destinationColor, const Vector3& entryCenter, float radius, const Tr2TextureAL* const* faces, const Matrix& mainViewProjection );
