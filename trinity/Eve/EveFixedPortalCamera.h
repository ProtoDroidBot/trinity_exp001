// Copyright © 2026 CCP ehf.
#pragma once

#include <CcpMath.h>
#include "../Utilities/Vector3d.h"
#include "../Utilities/PerspectiveDepth.h"
#include <cmath>

namespace EveFixedPortal
{
// Reject a disk outside any homogeneous clip plane. A sphere test alone can
// choose an offscreen disk over the other visible endpoint at oblique angles.
inline bool DiskMayIntersectFrustum( const Vector3& center, float radius, const Matrix& viewProjection )
{
	const Vector4 c = Vector4( center.x, center.y, center.z, 1.f ) * viewProjection;
	const Vector4 x = Vector4( radius, 0.f, 0.f, 0.f ) * viewProjection;
	const Vector4 y = Vector4( 0.f, radius, 0.f, 0.f ) * viewProjection;
	auto reaches = []( float d, float dx, float dy ) { return d >= -std::hypot( dx, dy ); };
	// A disk between the eye and ordinary near plane still reveals the exit.
	// The aperture shader pins its depth there. Keep the eye and far tests.
	return c.w + std::hypot( x.w, y.w ) > 0.f &&
	       reaches( c.w + c.x, x.w + x.x, y.w + y.x ) && reaches( c.w - c.x, x.w - x.x, y.w - y.x ) &&
	       reaches( c.w + c.y, x.w + x.y, y.w + y.y ) && reaches( c.w - c.y, x.w - x.y, y.w - y.y ) &&
	       reaches( c.w - c.z, x.w - x.z, y.w - y.z );
}

// The engine uses row vectors. Map the camera's world basis and position through
// the same rigid half-turn as Destiny. Both endpoints are already origin-relative.
inline bool BuildCamera( const Matrix& mainView, const Matrix& projection, const Vector3d& entry, const Vector3d& exit,
                         Matrix& linkedView, Matrix& clippedProjection )
{
	// Only an ordinary right-handed perspective lens is supported. Off-center lenses
	// are fine. The clip origin, orthographic views and already clipped lenses are not.
	if( projection._34 != -1.f || projection._44 != 0.f || projection._14 != 0.f || projection._24 != 0.f ||
	    projection._13 != 0.f || projection._23 != 0.f || !( projection._11 > 0.f && projection._22 > 0.f && projection._43 < 0.f ) )
		return false;
	Matrix cameraWorld, inverseProjection;
	if( !Inverse( cameraWorld, mainView ) || !Inverse( inverseProjection, projection ) )
		return false;
	const double eyeDistance = double( cameraWorld._43 ) - entry.z;
	if( !( eyeDistance > 0.0 ) )
		return false;
	Matrix linkedWorld = cameraWorld * ScalingMatrix( -1.f, 1.f, -1.f );
	linkedWorld._41 = float( exit.x - ( double( cameraWorld._41 ) - entry.x ) );
	linkedWorld._42 = float( exit.y + ( double( cameraWorld._42 ) - entry.y ) );
	linkedWorld._43 = float( exit.z - eyeDistance );
	if( !std::isfinite( linkedWorld._41 ) || !std::isfinite( linkedWorld._42 ) || !std::isfinite( linkedWorld._43 ) ||
	    !Inverse( linkedView, linkedWorld ) )
		return false;

	// Camera-space equation of the positive-Z halfspace at the exit. D3D clips
	// against Z >= 0, so replace only the projection's Z column. Map the opposite
	// far corner back onto Z=W, keeping X/Y/W pixel registration with the main view.
	const Vector4 plane( linkedWorld._13, linkedWorld._23, linkedWorld._33, float( -eyeDistance ) );
	const Vector4 corner = Vector4( plane.x >= 0.f ? 1.f : -1.f, plane.y >= 0.f ? 1.f : -1.f, 1.f, 1.f ) * inverseProjection;
	const float scale = plane.x * corner.x + plane.y * corner.y + plane.z * corner.z + plane.w * corner.w;
	if( !( scale > 1.e-6f ) || !std::isfinite( scale ) )
		return false;
	clippedProjection = projection;
	clippedProjection._13 = plane.x / scale;
	clippedProjection._23 = plane.y / scale;
	clippedProjection._33 = plane.z / scale;
	clippedProjection._43 = plane.w / scale;
	return std::isfinite( clippedProjection._43 );
}

using Tr2Projection::ReversePerspectiveDepth;
}
