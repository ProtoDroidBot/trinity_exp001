#pragma once

#include <CcpMath.h>

class Tr2RenderContext;
class Tr2Effect;
class Tr2TextureAL;

constexpr const char* EveFixedPortalEffectPath = "res:/Graphics/Effect/Managed/Space/System/FixedPortal.fx";

// Call with the main HDR target and writable local depth bound. The destination
// must already be rendered, detached, and the same pixel dimensions as the main view.
void DrawEveFixedPortalAperture( Tr2RenderContext& context, Tr2Effect* effect, const Tr2TextureAL& destinationColor, const Vector3& entryCenter, float radius, const Matrix& mainViewProjection );
