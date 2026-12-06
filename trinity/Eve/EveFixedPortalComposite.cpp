#include "StdAfx.h"
#include "EveFixedPortalComposite.h"
#include "EveFixedPortalDisk.h"
#include "../Tr2Renderer.h"
#include "../Shader/Tr2Effect.h"

void DrawEveFixedPortalAperture( Tr2RenderContext& context, Tr2Effect* effect, const Tr2TextureAL& destinationColor, const Vector3& entryCenter, float radius, const Matrix& mainViewProjection )
{
	if( !effect || !destinationColor.IsValid() )
		return;

	// The blitter supplies a [-1,1] quad. Transform its center and two
	// homogeneous directions separately so tilted views retain perspective.
	context.m_esm.ApplyStandardStates( Tr2EffectStateManager::RM_OPAQUE );
	const auto disk = EveFixedPortal::ProjectDisk( entryCenter, radius, mainViewProjection );
	effect->SetParameter( BlueSharedString( "PortalCenterClip" ), disk.center );
	effect->SetParameter( BlueSharedString( "PortalXClip" ), disk.x );
	effect->SetParameter( BlueSharedString( "PortalYClip" ), disk.y );
	effect->SetParameter( BlueSharedString( "PortalExitColor" ), destinationColor );
	Tr2Renderer::DrawFullScreenWithShader( context, effect );
	effect->SetParameter( BlueSharedString( "PortalExitColor" ), Tr2TextureAL{} );
}
