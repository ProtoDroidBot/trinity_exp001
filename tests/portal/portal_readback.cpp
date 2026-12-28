// Native raster/readback fixture. Uses the space driver's camera and disk projection,
// its actual two HLSL entry points, and absolute positions emitted by a native Destiny tick.
#include "Eve/EveFixedPortalCamera.h"
#include "Eve/EveFixedPortalDisk.h"
#ifdef PORTAL_TEST_DX12
#include <d3d12.h>
#include <d3d12sdklayers.h>
#include <dxgi1_4.h>
#else
#include <d3d11.h>
#endif
#include <d3dcompiler.h>
#include <wrl/client.h>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using Microsoft::WRL::ComPtr;
namespace fs = std::filesystem;
constexpr unsigned W = 576, H = 384;
void require( bool ok, const char* msg )
{
	if( !ok )
		throw std::runtime_error( msg );
}
void check( HRESULT hr )
{
	if( FAILED( hr ) )
	{
		char s[48];
		sprintf_s( s, "DirectX HRESULT 0x%08lx", static_cast<unsigned long>( hr ) );
		throw std::runtime_error( s );
	}
}
using Pixel = std::array<unsigned char, 4>;
using Image = std::vector<Pixel>;
struct V
{
	Vector3 p, color;
};
using Shape = std::vector<V>;
struct GPUV
{
	Vector4 clip;
	Vector3 color;
};
#ifndef PORTAL_TEST_DX12
struct Target
{
	ComPtr<ID3D11Texture2D> texture;
	ComPtr<ID3D11RenderTargetView> rtv;
	ComPtr<ID3D11ShaderResourceView> srv;
};
#endif
const Vector3 exitClear( .025f, .105f, .15f ), localClear( .036f, .044f, .078f );
const Vector3 shipColor( 1, .75f, .12f ), frameColor( .14f, .23f, .34f ), edgeColor( .41f, .86f, .91f ), localColor( .79f, .35f, .22f );
void tri( Shape& s, V a, V b, V c )
{
	s.insert( s.end(), { a, b, c } );
}
void quad( Shape& s, Vector3 a, Vector3 b, Vector3 c, Vector3 d, Vector3 color )
{
	tri( s, { a, color }, { b, color }, { c, color } );
	tri( s, { a, color }, { c, color }, { d, color } );
}
void box( Shape& s, Vector3 p, float x, float y, float z, Vector3 col )
{
	Vector3 v[8];
	for( int i = 0; i < 8; ++i )
		v[i] = p + Vector3( i & 1 ? x : -x, i & 2 ? y : -y, i & 4 ? z : -z );
	quad( s, v[0], v[1], v[3], v[2], col );
	quad( s, v[4], v[6], v[7], v[5], col * .83f );
	quad( s, v[0], v[2], v[6], v[4], col * .65f );
	quad( s, v[1], v[5], v[7], v[3], col * .75f );
	quad( s, v[2], v[3], v[7], v[6], col * 1.12f );
	quad( s, v[0], v[4], v[5], v[1], col * .48f );
}
void ring( Shape& s, Vector3 p, float r0, float r1, Vector3 c, int n = 96 )
{
	auto pt = [&]( int i, float r ) {float a=6.283185307f*i/n;return p+Vector3(r*cosf(a),r*sinf(a),0); };
	for( int i = 0; i < n; ++i )
		quad( s, pt( i, r0 ), pt( i + 1, r0 ), pt( i + 1, r1 ), pt( i, r1 ), c );
}
void writePPM( const fs::path& path, const Image& pixels )
{
	std::ofstream f( path, std::ios::binary );
	f << "P6\n"
	  << W << " " << H << "\n255\n";
	for( auto& p : pixels )
		f.write( reinterpret_cast<const char*>( p.data() ), 3 );
	require( f.good(), "Failed writing GPU capture" );
}
#ifdef PORTAL_TEST_DX12
#include "dx12/renderer.inl"
#else
struct Renderer
{
	ComPtr<ID3D11Device> d;
	ComPtr<ID3D11DeviceContext> c;
	ComPtr<ID3D11VertexShader> vs, pvs;
	ComPtr<ID3D11PixelShader> ps, pps;
	ComPtr<ID3D11InputLayout> layout, pl;
	ComPtr<ID3D11DepthStencilView> depth;
	Target child, main;
	ComPtr<ID3D11Texture2D> staging;
	static ComPtr<ID3DBlob> compile( const std::string& src, const char* entry, const char* profile )
	{
		ComPtr<ID3DBlob> code, err;
		auto hr = D3DCompile( src.data(), src.size(), nullptr, nullptr, nullptr, entry, profile, D3DCOMPILE_ENABLE_STRICTNESS, 0, &code, &err );
		if( FAILED( hr ) && err )
			std::cerr << static_cast<const char*>( err->GetBufferPointer() );
		check( hr );
		return code;
	}
	ComPtr<ID3D11Buffer> buffer( UINT bind, const void* data, UINT bytes )
	{
		D3D11_BUFFER_DESC desc{};
		desc.ByteWidth = bytes;
		desc.Usage = D3D11_USAGE_IMMUTABLE;
		desc.BindFlags = bind;
		D3D11_SUBRESOURCE_DATA init{ data, 0, 0 };
		ComPtr<ID3D11Buffer> b;
		check( d->CreateBuffer( &desc, &init, &b ) );
		return b;
	}
	Renderer( const std::string& hlsl )
	{
		D3D_FEATURE_LEVEL level;
		check( D3D11CreateDevice( nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &d, &level, &c ) );
		require( level >= D3D_FEATURE_LEVEL_11_0, "Shader model 5 required" );
		std::string scene = "struct V{float4 p:SV_Position;float3 color:COLOR;};V vs(float4 p:POSITION,float3 color:COLOR){V o;o.p=p;o.color=color;return o;}float4 ps(V i):SV_Target{return float4(i.color,1);}";
		auto a = compile( scene, "vs", "vs_5_0" ), b = compile( scene, "ps", "ps_5_0" ), g = compile( hlsl, "FixedPortalVS", "vs_5_0" ), h = compile( hlsl, "FixedPortalPS", "ps_5_0" );
		check( d->CreateVertexShader( a->GetBufferPointer(), a->GetBufferSize(), nullptr, &vs ) );
		check( d->CreatePixelShader( b->GetBufferPointer(), b->GetBufferSize(), nullptr, &ps ) );
		check( d->CreateVertexShader( g->GetBufferPointer(), g->GetBufferSize(), nullptr, &pvs ) );
		check( d->CreatePixelShader( h->GetBufferPointer(), h->GetBufferSize(), nullptr, &pps ) );
		D3D11_INPUT_ELEMENT_DESC elems[] = { { "POSITION", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0 }, { "COLOR", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 16, D3D11_INPUT_PER_VERTEX_DATA, 0 } };
		check( d->CreateInputLayout( elems, 2, a->GetBufferPointer(), a->GetBufferSize(), &layout ) );
		check( d->CreateInputLayout( elems, 1, g->GetBufferPointer(), g->GetBufferSize(), &pl ) );
		D3D11_TEXTURE2D_DESC t{};
		t.Width = W;
		t.Height = H;
		t.ArraySize = t.MipLevels = t.SampleDesc.Count = 1;
		t.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
		t.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
		for( auto target : { &main, &child } )
		{
			check( d->CreateTexture2D( &t, nullptr, &target->texture ) );
			check( d->CreateRenderTargetView( target->texture.Get(), nullptr, &target->rtv ) );
			check( d->CreateShaderResourceView( target->texture.Get(), nullptr, &target->srv ) );
		}
		t.BindFlags = 0;
		t.Usage = D3D11_USAGE_STAGING;
		t.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
		check( d->CreateTexture2D( &t, nullptr, &staging ) );
		t.CPUAccessFlags = 0;
		t.Usage = D3D11_USAGE_DEFAULT;
		t.Format = DXGI_FORMAT_D32_FLOAT;
		t.BindFlags = D3D11_BIND_DEPTH_STENCIL;
		ComPtr<ID3D11Texture2D> z;
		check( d->CreateTexture2D( &t, nullptr, &z ) );
		check( d->CreateDepthStencilView( z.Get(), nullptr, &depth ) );
		D3D11_DEPTH_STENCIL_DESC zd{};
		zd.DepthEnable = TRUE;
		zd.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ALL;
		zd.DepthFunc = D3D11_COMPARISON_GREATER_EQUAL;
		ComPtr<ID3D11DepthStencilState> ds;
		check( d->CreateDepthStencilState( &zd, &ds ) );
		c->OMSetDepthStencilState( ds.Get(), 0 );
		D3D11_RASTERIZER_DESC rd{};
		rd.FillMode = D3D11_FILL_SOLID;
		rd.CullMode = D3D11_CULL_NONE;
		rd.DepthClipEnable = TRUE;
		ComPtr<ID3D11RasterizerState> rs;
		check( d->CreateRasterizerState( &rd, &rs ) );
		c->RSSetState( rs.Get() );
		D3D11_VIEWPORT viewport{ 0, 0, float( W ), float( H ), 0, 1 };
		c->RSSetViewports( 1, &viewport );
	}
	void begin( Target& t, Vector3 clear )
	{
		float col[] = { clear.x, clear.y, clear.z, 1 };
		c->OMSetRenderTargets( 1, t.rtv.GetAddressOf(), depth.Get() );
		c->ClearRenderTargetView( t.rtv.Get(), col );
		c->ClearDepthStencilView( depth.Get(), D3D11_CLEAR_DEPTH, 0, 0 );
	}
	void draw( const Shape& s, const Matrix& vp )
	{
		std::vector<GPUV> gpu;
		for( auto& v : s )
			gpu.push_back( { Transform( Vector4( v.p, 1.f ), vp ), v.color } );
		auto vb = buffer( D3D11_BIND_VERTEX_BUFFER, gpu.data(), UINT( gpu.size() * sizeof( GPUV ) ) );
		UINT stride = sizeof( GPUV ), offset = 0;
		c->IASetVertexBuffers( 0, 1, vb.GetAddressOf(), &stride, &offset );
		c->IASetInputLayout( layout.Get() );
		c->IASetPrimitiveTopology( D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST );
		c->VSSetShader( vs.Get(), nullptr, 0 );
		c->PSSetShader( ps.Get(), nullptr, 0 );
		c->Draw( UINT( gpu.size() ), 0 );
	}
	void disk( Vector3 a, float r, const Matrix& vp )
	{
		auto k = EveFixedPortal::ProjectDisk( a, r, vp );
		auto cb = buffer( D3D11_BIND_CONSTANT_BUFFER, &k, sizeof( k ) );
		Vector4 corners[] = { { -1, 1, 0, 1 }, { 1, 1, 0, 1 }, { -1, -1, 0, 1 }, { 1, -1, 0, 1 } };
		auto vb = buffer( D3D11_BIND_VERTEX_BUFFER, corners, sizeof( corners ) );
		UINT stride = sizeof( Vector4 ), offset = 0;
		c->IASetVertexBuffers( 0, 1, vb.GetAddressOf(), &stride, &offset );
		c->IASetInputLayout( pl.Get() );
		c->IASetPrimitiveTopology( D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP );
		c->VSSetShader( pvs.Get(), nullptr, 0 );
		c->VSSetConstantBuffers( 0, 1, cb.GetAddressOf() );
		c->PSSetShader( pps.Get(), nullptr, 0 );
		c->PSSetShaderResources( 0, 1, child.srv.GetAddressOf() );
		c->Draw( 4, 0 );
		ID3D11ShaderResourceView* none = nullptr;
		c->PSSetShaderResources( 0, 1, &none );
	}
	Image read( Target& t )
	{
		c->CopyResource( staging.Get(), t.texture.Get() );
		D3D11_MAPPED_SUBRESOURCE m{};
		check( c->Map( staging.Get(), 0, D3D11_MAP_READ, 0, &m ) );
		Image result( W * H );
		for( unsigned y = 0; y < H; ++y )
			memcpy( &result[y * W], static_cast<char*>( m.pData ) + m.RowPitch * y, W * sizeof( Pixel ) );
		c->Unmap( staging.Get(), 0 );
		return result;
	}
};
#endif
std::pair<float, float> pixelOf( Vector3 pt, const Matrix& vp )
{
	auto q = Transform( Vector4( pt, 1.f ), vp );
	require( q.w > 0, "Expected marker in front of camera" );
	return { ( 1 + q.x / q.w ) * W / 2, ( 1 - q.y / q.w ) * H / 2 };
}
float markerError( const Image& image, std::pair<float, float> predicted )
{
	double sx = 0, sy = 0, n = 0;
	for( unsigned y = 0; y < H; ++y )
		for( unsigned x = 0; x < W; ++x )
		{
			auto p = image[y * W + x];
			if( p[0] == 255 && p[1] == 191 && p[2] == 31 )
			{
				++n;
				sx += x + .5;
				sy += y + .5;
			}
		}
	require( n > 10, "Transported ship locator missing" );
	return float( std::hypot( sx / n - predicted.first, sy / n - predicted.second ) );
}
int main( int argc, char** argv )
try
{
	require( argc == 4, "Usage: portal_readback <native crossing.txt> <FixedPortal.fxh> <capture directory>" );
	const Vector3d origin( 1.e15, -2.e15, 3.e14 ), localEye( 0, 0, 10 );
	const Vector3d absoluteA = origin + Vector3d( 1, -2, 0 );
	for( const auto& absoluteB : { absoluteA, Vector3d( -1.e15, 2.e15, 0 ) } )
	{
		const auto linked = EveFixedPortal::CameraApertures( absoluteA, absoluteB, origin, localEye, true );
		require( linked.first == 0 && linked.count == 1, "A remote exit was eligible as a local entrance" );
		require( LengthSq( linked.ends[0] - Vector3d( 1, -2, 0 ) ) == 0 && LengthSq( linked.ends[1] ) == 0, "Mixed system origins" );
	}
	const auto local = EveFixedPortal::CameraApertures( absoluteA, origin + localEye, origin, localEye, false );
	require( local.first == 1 && local.count == 2 && LengthSq( local.ends[1] - localEye ) == 0, "Local pair lost its nearer endpoint" );
	std::ifstream f( argv[1] );
	Vector3 a, b, control, ship;
	float r = 0;
	f >> a.x >> a.y >> a.z >> b.x >> b.y >> b.z >> r >> control.x >> control.y >> control.z >> ship.x >> ship.y >> ship.z;
	require( bool( f ) && r > 0, "Bad native Destiny fixture" );
	struct Curve
	{
		int ms;
		Vector3 control, actual;
	};
	Curve bracket[2];
	for( auto& s : bracket )
		f >> s.ms >> s.control.x >> s.control.y >> s.control.z >> s.actual.x >> s.actual.y >> s.actual.z;
	require( bool( f ) && bracket[1].ms == bracket[0].ms + 1 && bracket[0].actual.z > a.z && bracket[1].actual.z >= b.z, "Missing 1 ms native crossing bracket" );
	std::ifstream sh( argv[2] );
	require( sh.is_open(), "Missing production shader" );
	Renderer gpu( std::string( ( std::istreambuf_iterator<char>( sh ) ), {} ) );
	fs::path dir = argv[3];
	fs::create_directories( dir );
	Shape scene;
	// The two sides occupy one scene. Cyan rings and pylons are opaque exit-side
	// geometry. The gold locator marks the ship position from the simulated tick.
	ring( scene, a, r, r + .19f, frameColor );
	ring( scene, a, r + .13f, r + .18f, edgeColor );
	ring( scene, b + Vector3( 0, 0, 18 ), 5.1f, 5.35f, Vector3( .12f, .63f, .70f ) );
	ring( scene, b + Vector3( 0, 0, 28 ), 6.1f, 6.34f, Vector3( .15f, .39f, .51f ) );
	for( int n = -4; n <= 4; ++n )
	{
		float z = 11.f + 1.8f * std::abs( n );
		float x = n * 2.3f;
		box( scene, b + Vector3( x, -2.8f, z ), .31f, 1.9f + .2f * std::abs( n ), .49f, Vector3( .20f, .49f, .58f ) );
		box( scene, b + Vector3( x, -.88f + .2f * std::abs( n ), z ), .38f, .10f, .55f, edgeColor );
	}
	for( int i = 0; i < 15; ++i )
	{
		float z = 4.f + i * 2.f;
		box( scene, b + Vector3( 0, -4.7f, z ), 15, .018f, .025f, Vector3( .085f, .29f, .39f ) );
	}
	for( int i = -7; i <= 7; ++i )
		box( scene, b + Vector3( i * 2.f, -4.7f, 20 ), .018f, .018f, 18, Vector3( .085f, .29f, .39f ) );
	// Opaque source-side geometry overlaps the disk and must remain visible.
	Vector3 blocker = a + Vector3( -1.95f, -1.4f, 2.f );
	box( scene, blocker, .28f, .95f, .21f, localColor );
	box( scene, blocker + Vector3( 0, .74f, .01f ), .34f, .07f, .24f, Vector3( .95f, .69f, .45f ) );
	// A test hull and two wings show the orientation of the transported object.
	// The symmetric gold locator is centered on the exact simulated position.
	Vector3 nose = ship + Vector3( 0.f, .32f, 1.05f ), keel = ship + Vector3( 0.f, -.24f, .25f );
	for( float side : { -1.f, 1.f } )
	{
		auto root = ship + Vector3( side * .26f, .15f, .21f );
		auto tip = ship + Vector3( side * 1.08f, -.19f, .16f );
		auto fin = ship + Vector3( side * .79f, .09f, .71f );
		tri( scene, { nose, edgeColor }, { fin, frameColor }, { root, edgeColor } );
		tri( scene, { root, edgeColor }, { tip, frameColor }, { fin, edgeColor } );
		tri( scene, { keel, frameColor }, { tip, edgeColor }, { root, frameColor } );
	}
	quad( scene, ship + Vector3( -.31f, 0, 0 ), ship + Vector3( 0, .31f, 0 ), ship + Vector3( .31f, 0, 0 ), ship + Vector3( 0, -.31f, 0 ), shipColor );
	Shape invalid;
	box( invalid, b + Vector3( 0, 0, -2 ), 6, 5, .12f, Vector3( 1, 0, 1 ) );
	std::pair<float, float> prior{};
	for( int shot = 0; shot < 2; ++shot )
	{
		Matrix view = LookAtMatrix( a + ( shot ? Vector3( 3.2f, 1.1f, 9.f ) : Vector3( .15f, .35f, 9.f ) ), a, Vector3( 0, 1, 0 ) );
		Matrix projection = PerspectiveFovMatrix( 1.02f, float( W ) / H, .05f, 160.f ), linked, clipped;
		require( EveFixedPortal::BuildCamera( view, projection, Vector3d( a ), Vector3d( b ), linked, clipped ), "Destination camera rejected" );
		Matrix vp = view * EveFixedPortal::ReversePerspectiveDepth( projection );
		Matrix cvp = linked * EveFixedPortal::ReversePerspectiveDepth( clipped );
		const auto expected = pixelOf( control, vp ), actual = pixelOf( ship, cvp );
		require( std::hypot( expected.first - actual.first, expected.second - actual.second ) < .05, "Destiny crossing and linked projection disagree" );
		if( shot )
			require( std::hypot( expected.first - prior.first, expected.second - prior.second ) > 15, "Fixture must exhibit parallax" );
		prior = expected;
		// Follow the same marker through the actual client-side discontinuity.
		// Before entry the local depth wins; after emergence its only pixels
		// come from the destination view through the disk.
		for( int i = 0; i < 2; ++i )
		{
			const auto& sample = bracket[i];
			Shape marker;
			const auto p = sample.actual;
			quad( marker, p + Vector3( -.18f, 0, 0 ), p + Vector3( 0, .18f, 0 ), p + Vector3( .18f, 0, 0 ), p + Vector3( 0, -.18f, 0 ), shipColor );
			gpu.begin( gpu.child, exitClear );
			if( i == 1 )
				gpu.draw( marker, cvp );
			gpu.begin( gpu.main, localClear );
			if( i == 0 )
				gpu.draw( marker, vp );
			gpu.disk( a, r, vp );
			auto e = markerError( gpu.read( gpu.main ), pixelOf( sample.control, vp ) );
			require( e < 1, "Sub-tick transition broke pixel continuity" );
			std::cout << ( shot ? "strafe" : "front" ) << " crossing " << sample.ms << " ms: " << e << " px\n";
		}
		// Check actual raster clipping on a triangle that crosses the exit plane.
		// Independently cut its two incident edges and rasterize that polygon.
		const Vector3 v0 = b + Vector3( -3, 0, -1 ), v1 = b + Vector3( 2, -1, 3 ), v2 = b + Vector3( 1, 2, 2 );
		const Vector3 cut1 = v0 + ( v1 - v0 ) * .25f, cut2 = v0 + ( v2 - v0 ) * ( 1.f / 3.f ), pink( 1, 0, 1 );
		Shape straddling, reference;
		tri( straddling, { v0, pink }, { v1, pink }, { v2, pink } );
		quad( reference, cut1, v1, v2, cut2, pink );
		gpu.begin( gpu.child, exitClear );
		gpu.draw( straddling, cvp );
		auto clippedPixels = gpu.read( gpu.child );
		gpu.begin( gpu.child, exitClear );
		gpu.draw( reference, linked * EveFixedPortal::ReversePerspectiveDepth( projection ) );
		auto analytic = gpu.read( gpu.child );
		unsigned covered = 0, mismatches = 0;
		for( size_t i = 0; i < analytic.size(); ++i )
		{
			covered += analytic[i][0] == 255;
			mismatches += analytic[i] != clippedPixels[i];
		}
		require( covered > 500 && mismatches <= 4, "Straddling triangle does not match geometric exit clipping" );
		std::cout << ( shot ? "strafe" : "front" ) << " exit clip: " << covered << " reference pixels, "
		          << mismatches << " differing pixels\n";
		gpu.begin( gpu.child, exitClear );
		gpu.draw( scene, cvp );
		Image remote = gpu.read( gpu.child );
		gpu.draw( invalid, cvp );
		require( remote == gpu.read( gpu.child ), "Wrong-side geometry leaked past the exit plane" );
		require( markerError( remote, expected ) < 1, "Exit marker is displaced from predicted ship position" );
		gpu.begin( gpu.main, localClear );
		gpu.draw( scene, vp );
		Image before = gpu.read( gpu.main );
		gpu.disk( a, r, vp );
		Image after = gpu.read( gpu.main );
		float err = markerError( after, expected );
		require( err < 1, "Aperture pixels do not line up with Destiny crossing" );
		auto occluderPixel = pixelOf( blocker, vp );
		int bi = int( occluderPixel.second ) * W + int( occluderPixel.first );
		require( before[bi] == after[bi] && before[bi][0] > 100, "Local foreground incorrectly occluded by portal" );
		int changed = 0;
		for( size_t k = 0; k < after.size(); ++k )
		{
			if( after[k] != before[k] )
			{
				++changed;
				require( after[k] == remote[k], "Portal has incorrect projective sampling" );
			}
		}
		require( changed > 15000 && before.front() == after.front(), "Aperture missing or screen-filling" );
		const std::string label = shot ? "strafe" : "front";
		writePPM( dir / ( label + "-portal.ppm" ), after );
		writePPM( dir / ( label + "-destination.ppm" ), remote );
		writePPM( dir / ( label + "-disabled.ppm" ), before );
		std::cout << label << " predicted center (" << expected.first << ", " << expected.second << "), measured error " << err << " px; " << changed << " remote pixels\n";
	}
	// A following camera must see the exit even inside its conventional near
	// distance. The disk fills the viewport until the eye crosses the plane.
	const Matrix lens = PerspectiveFovMatrix( 1.02f, float( W ) / H, .05f, 160.f );
	const Matrix closeView = LookAtMatrix( a + Vector3( 0, 0, .0125f ), a, Vector3( 0, 1, 0 ) );
	Matrix linked, clipped;
	require( EveFixedPortal::DiskMayIntersectFrustum( a, r, closeView * lens ), "Entrance culled early at the near plane" );
	require( EveFixedPortal::BuildCamera( closeView, lens, Vector3d( a ), Vector3d( b ), linked, clipped ), "No exit camera on final approach" );
	gpu.begin( gpu.child, exitClear );
	gpu.draw( scene, linked * EveFixedPortal::ReversePerspectiveDepth( clipped ) );
	const auto closeExit = gpu.read( gpu.child );
	gpu.begin( gpu.main, localClear );
	gpu.disk( a, r, closeView * EveFixedPortal::ReversePerspectiveDepth( lens ) );
	require( gpu.read( gpu.main ) == closeExit, "Near-clipped aperture left a gap before crossing" );
	const Matrix back = LookAtMatrix( a - Vector3( 0, 0, .0125f ), a, Vector3( 0, 1, 0 ) );
	require( !EveFixedPortal::BuildCamera( back, lens, Vector3d( a ), Vector3d( b ), linked, clipped ), "Back-facing aperture remained open" );
	std::cout << "Near-eye image matched the exit on all " << W * H << " pixels at 0.0125 units (near=0.05).\n";
	return 0;
}
catch( const std::exception& ex )
{
	std::cerr << ex.what() << "\n";
	return 1;
}
