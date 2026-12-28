#include "StdAfx.h"
#include "EveFixedPortalComposite.h"
#include "EveFixedPortalDisk.h"
#include "../Tr2Renderer.h"
#include "../Shader/Tr2Effect.h"
#include "../Shader/Tr2Shader.h"
#include <array>
#include <cmath>

namespace
{
// Conservative triangle shell. Inflate by more than the chord error of a
// 32 by 16 lat/long mesh. The shader resolves the exact silhouette and depth.
const auto& SphereVertices()
{
	static const auto mesh = [] {
		constexpr unsigned slices = 32, rings = 16;
		std::array<Vector4, slices * rings * 6> vertices;
		auto point = []( unsigned i, unsigned j ) {
			constexpr float pi = 3.14159265359f;
			const float u = ( i % slices ) * ( 2.f * pi / slices );
			const float v = j * ( pi / rings );
			const float r = 1.011f * std::sin( v );
			return Vector4( r * std::cos( u ), 1.011f * std::cos( v ), r * std::sin( u ), 1.f );
		};
		auto it = vertices.begin();
		for( unsigned j = 0; j < rings; ++j )
			for( unsigned i = 0; i < slices; ++i )
			{
				const auto a = point( i, j ), b = point( i+1, j ), c = point( i, j+1 ), d = point( i+1, j+1 );
				*it++ = a; *it++ = b; *it++ = c;
				*it++ = c; *it++ = b; *it++ = d;
			}
		return vertices;
	}();
	return mesh;
}

bool DrawSphere( Tr2RenderContext& context, Tr2Effect* effect, const Tr2TextureAL* const* faces )
{
	auto shader = effect->GetShaderStateInterface();
	const char* names[] = { "PortalExitColor", "PortalNX", "PortalPY", "PortalNY", "PortalPZ", "PortalNZ" };
	for( unsigned i = 0; i < 6; ++i )
		effect->SetParameter( BlueSharedString( names[i] ), *faces[i] );
	Tr2VertexDefinition vd;
	vd.Add( vd.FLOAT32_4, vd.POSITION );
	context.m_esm.ApplyVertexDeclaration( Tr2EffectStateManager::GetVertexDeclarationHandle( vd ) );
	shader->ApplyAllStateForPass( 0, 0, context );
	effect->ApplyMaterialDataForPass( 0, 0, context );
	context.SetTopology( Tr2RenderContextEnum::TOP_TRIANGLES );
	const auto& mesh = SphereVertices();
	const auto result = context.DrawPrimitiveUP( uint32_t( mesh.size() / 3 ), mesh.data(), sizeof( Vector4 ) );
	for( auto name : names )
		effect->SetParameter( BlueSharedString( name ), Tr2TextureAL{} );
	return SUCCEEDED( result );
}
}

bool DrawEveFixedPortalAperture( Tr2RenderContext& context, Tr2Effect* effect, const Tr2TextureAL& destinationColor, const Vector3& entryCenter, float radius, const Tr2TextureAL* const* faces, const Matrix& mainViewProjection )
{
	if( !effect || !destinationColor.IsValid() )
		return false;
	auto shader = effect->GetShaderStateInterface();
	if( !shader || !shader->GetPassCount( 0 ) )
		return false;

	// The blitter supplies a [-1,1] quad. Transform its center and two
	// homogeneous directions separately so tilted views retain perspective.
	context.m_esm.ApplyStandardStates( Tr2EffectStateManager::RM_OPAQUE );
	const auto disk = EveFixedPortal::ProjectDisk( entryCenter, radius, mainViewProjection );
	effect->SetParameter( BlueSharedString( "PortalCenterClip" ), disk.center );
	effect->SetParameter( BlueSharedString( "PortalXClip" ), disk.x );
	effect->SetParameter( BlueSharedString( "PortalYClip" ), disk.y );
	if( faces )
	{
		effect->SetParameter( BlueSharedString( "PortalZClip" ), Transform( Vector4( 0, 0, radius, 0 ), mainViewProjection ) );
		effect->SetParameter( BlueSharedString( "PortalSphere" ), Vector4( entryCenter - Tr2Renderer::GetViewPosition(), radius ) );
		return DrawSphere( context, effect, faces );
	}
	effect->SetParameter( BlueSharedString( "PortalSphere" ), Vector4( 0, 0, 0, 0 ) );
	effect->SetParameter( BlueSharedString( "PortalExitColor" ), destinationColor );
	const bool drawn = Tr2Renderer::DrawFullScreenWithShader( context, effect );
	effect->SetParameter( BlueSharedString( "PortalExitColor" ), Tr2TextureAL{} );
	return drawn;
}
