// Copyright © 2026 CCP ehf.
#pragma once

#include <CcpMath.h>

namespace Tr2Projection
{
// Row-vector D3D perspective clip coordinates. Replacing Z with W-Z
// reverses the depth interval, including the X/Y terms of an oblique near plane.
inline Matrix ReversePerspectiveDepth( const Matrix& p )
{
	Matrix r = p;
	r._13 = p._14 - p._13;
	r._23 = p._24 - p._23;
	r._33 = p._34 - p._33;
	r._43 = p._44 - p._43;
	return r;
}
}
