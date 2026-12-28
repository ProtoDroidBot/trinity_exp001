// Copyright © 2026 CCP ehf.
#pragma once

#include <CcpMath.h>
#include "../Utilities/Vector3d.h"
#include "../Utilities/PerspectiveDepth.h"
#include <cmath>

namespace EveFixedPortal
{
struct Apertures
{
	Vector3d ends[2];
	unsigned first;
	unsigned count;
};

// Destiny supplied both absolute coordinates. A detached destination has its own
// local frame centered at B, and only A can be entered from the current system.
inline Apertures CameraApertures( const Vector3d& a, const Vector3d& b, const Vector3d& origin, const Vector3d& eye, bool separateSystems )
{
	const Vector3d entry = a - origin;
	if( separateSystems )
		return { { entry, Vector3d( 0, 0, 0 ) }, 0, 1 };
	const Vector3d exit = b - origin;
	return { { entry, exit }, LengthSq( exit - eye ) < LengthSq( entry - eye ) ? 1u : 0u, 2 };
}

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

// The eye can approach any point on the shell. Omit the near plane so
// geometry between the eye and the lens is still visible during handoff.
inline bool SphereVisible( const Vector3& center, float r, const Matrix& vp )
{
	const Vector4 c = Transform( Vector4( center, 1.f ), vp );
	auto reaches = [r]( float d, float x, float y, float z ) {
		return d >= -r * std::sqrt( x*x + y*y + z*z );
	};
	for( float sign : { -1.f, 1.f } )
	{
		if( !reaches( c.w + sign*c.x, vp._14 + sign*vp._11, vp._24 + sign*vp._21, vp._34 + sign*vp._31 ) ||
		    !reaches( c.w + sign*c.y, vp._14 + sign*vp._12, vp._24 + sign*vp._22, vp._34 + sign*vp._32 ) )
			return false;
	}
	return reaches( c.w - c.z, vp._14 - vp._13, vp._24 - vp._23, vp._34 - vp._33 );
}

// Right handed, in +X,-X,+Y,-Y,+Z,-Z order. Construct the orthogonal
// basis at zero so adding a unit direction to a distant exit loses no bits.
inline Matrix FaceView( const Vector3& exit, unsigned face )
{
	static const Vector3 axes[] = { { 1,0,0 }, { -1,0,0 }, { 0,1,0 }, { 0,-1,0 }, { 0,0,1 }, { 0,0,-1 } };
	const Vector3 up = face == 2 ? Vector3( 0,0,-1 ) : face == 3 ? Vector3( 0,0,1 ) : Vector3( 0,1,0 );
	return TranslationMatrix( -exit.x, -exit.y, -exit.z ) * LookAtMatrix( Vector3( 0,0,0 ), axes[face], up );
}

inline Matrix FaceLens( const Matrix& mainLens, float radius )
{
	// A 90-degree face corner reaches the shell at R/sqrt(3). Keep the
	// original far distance, including the infinite-far case.
	Matrix lens = mainLens;
	lens._11 = lens._22 = 1.f;
	lens._31 = lens._32 = 0.f;
	const float nearZ = radius * 0.577350269f;
	const float invFar = ( mainLens._33 + 1.f ) / mainLens._43;
	lens._33 = -1.f / ( 1.f - nearZ * invFar );
	lens._43 = nearZ * lens._33;
	return lens;
}

using Tr2Projection::ReversePerspectiveDepth;
}
