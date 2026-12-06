#pragma once

#include <CcpMath.h>

namespace EveFixedPortal
{
// Three float4 shader constants for the entrance plane. The projected X and Y
// directions can change W when the viewer is looking across the aperture.
struct DiskClip
{
	Vector4 center, x, y;
};
inline DiskClip ProjectDisk( const Vector3& center, float radius, const Matrix& viewProjection )
{
	return { Transform( Vector4( center, 1.f ), viewProjection ), Transform( Vector4( radius, 0, 0, 0 ), viewProjection ), Transform( Vector4( 0, radius, 0, 0 ), viewProjection ) };
}
}
