// D3D12 backend for the shared portal rasterization fixture. Every readback
// drains the queue so resources and mapped upload data remain valid across draws.
struct Target
{
	ComPtr<ID3D12Resource> color, depth;
	D3D12_CPU_DESCRIPTOR_HANDLE rtv{}, dsv{};
	D3D12_RESOURCE_STATES state = D3D12_RESOURCE_STATE_RENDER_TARGET;
};

struct Renderer
{
	ComPtr<ID3D12Device> device;
	ComPtr<ID3D12CommandQueue> queue;
	ComPtr<ID3D12CommandAllocator> allocator;
	ComPtr<ID3D12GraphicsCommandList> list;
	ComPtr<ID3D12Fence> fence;
	UINT64 fenceValue = 0;
	ComPtr<ID3D12DescriptorHeap> rtvs, dsvs, srvs;
	ComPtr<ID3D12RootSignature> signature;
	ComPtr<ID3D12PipelineState> scenePso, aperturePso;
	ComPtr<ID3D12Resource> staging;
	D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint{};
	ComPtr<ID3D12InfoQueue> info;
	std::vector<ComPtr<ID3D12Resource>> uploads;
	Target main, child;
	Target* current = nullptr;

	static ComPtr<ID3DBlob> compile( const std::string& source, const char* entry, const char* profile )
	{
		ComPtr<ID3DBlob> code, err;
		const HRESULT hr = D3DCompile( source.data(), source.size(), nullptr, nullptr, nullptr, entry, profile, D3DCOMPILE_ENABLE_STRICTNESS, 0, &code, &err );
		if( FAILED( hr ) && err )
			std::cerr << static_cast<const char*>( err->GetBufferPointer() );
		check( hr );
		return code;
	}

	ComPtr<ID3D12Resource> resource( D3D12_HEAP_TYPE type, const D3D12_RESOURCE_DESC& desc, D3D12_RESOURCE_STATES state, const D3D12_CLEAR_VALUE* clear = nullptr )
	{
		D3D12_HEAP_PROPERTIES heap{};
		heap.Type = type;
		heap.CreationNodeMask = heap.VisibleNodeMask = 1;
		ComPtr<ID3D12Resource> res;
		check( device->CreateCommittedResource( &heap, D3D12_HEAP_FLAG_NONE, &desc, state, clear, IID_PPV_ARGS( &res ) ) );
		return res;
	}
	ComPtr<ID3D12Resource> buffer( D3D12_HEAP_TYPE heap, UINT64 bytes, D3D12_RESOURCE_STATES state )
	{
		D3D12_RESOURCE_DESC desc{};
		desc.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
		desc.Width = bytes;
		desc.Height = desc.DepthOrArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
		desc.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
		return resource( heap, desc, state );
	}
	ComPtr<ID3D12DescriptorHeap> descriptors( D3D12_DESCRIPTOR_HEAP_TYPE type, UINT count, bool visible = false )
	{
		D3D12_DESCRIPTOR_HEAP_DESC desc{};
		desc.Type = type;
		desc.NumDescriptors = count;
		desc.Flags = visible ? D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE : D3D12_DESCRIPTOR_HEAP_FLAG_NONE;
		ComPtr<ID3D12DescriptorHeap> heap;
		check( device->CreateDescriptorHeap( &desc, IID_PPV_ARGS( &heap ) ) );
		return heap;
	}
	Renderer( const std::string& hlsl )
	{
		ComPtr<ID3D12Debug> debug;
		if( SUCCEEDED( D3D12GetDebugInterface( IID_PPV_ARGS( &debug ) ) ) )
			debug->EnableDebugLayer();
		ComPtr<IDXGIFactory4> factory;
		check( CreateDXGIFactory1( IID_PPV_ARGS( &factory ) ) );
		ComPtr<IDXGIAdapter1> adapter;
		DXGI_ADAPTER_DESC1 adapterDesc{};
		for( UINT i = 0; ; ++i )
		{
			const HRESULT hr = factory->EnumAdapters1( i, adapter.ReleaseAndGetAddressOf() );
			if( hr == DXGI_ERROR_NOT_FOUND )
				break;
			check( hr );
			check( adapter->GetDesc1( &adapterDesc ) );
			if( !( adapterDesc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE ) &&
			    SUCCEEDED( D3D12CreateDevice( adapter.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS( &device ) ) ) )
				break;
		}
		if( !device )
		{
			check( factory->EnumWarpAdapter( IID_PPV_ARGS( adapter.ReleaseAndGetAddressOf() ) ) );
			check( adapter->GetDesc1( &adapterDesc ) );
			check( D3D12CreateDevice( adapter.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS( &device ) ) );
		}
		char name[512]{};
		WideCharToMultiByte( CP_UTF8, 0, adapterDesc.Description, -1, name, sizeof( name ), nullptr, nullptr );
		std::cout << "D3D12 adapter: " << name << " (" << ( adapterDesc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE ? "software" : "hardware" )
		          << "); debug layer: " << ( debug ? "enabled" : "unavailable" ) << "\n";
		if( debug )
			check( device.As( &info ) );
		D3D12_COMMAND_QUEUE_DESC queueDesc{};
		queueDesc.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
		check( device->CreateCommandQueue( &queueDesc, IID_PPV_ARGS( &queue ) ) );
		check( device->CreateCommandAllocator( D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS( &allocator ) ) );
		check( device->CreateCommandList( 0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator.Get(), nullptr, IID_PPV_ARGS( &list ) ) );
		check( device->CreateFence( 0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS( &fence ) ) );
		rtvs = descriptors( D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 2 );
		dsvs = descriptors( D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 2 );
		srvs = descriptors( D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 1, true );
		UINT index = 0;
		for( auto* target : { &main, &child } )
		{
			D3D12_RESOURCE_DESC desc{};
			desc.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
			desc.Width = W;
			desc.Height = H;
			desc.DepthOrArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
			desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
			desc.Flags = D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;
			const auto background = target == &child ? exitClear : localClear;
			D3D12_CLEAR_VALUE clear{};
			clear.Format = desc.Format;
			clear.Color[0] = background.x;
			clear.Color[1] = background.y;
			clear.Color[2] = background.z;
			clear.Color[3] = 1;
			target->color = resource( D3D12_HEAP_TYPE_DEFAULT, desc, target->state, &clear );
			target->rtv = rtvs->GetCPUDescriptorHandleForHeapStart();
			target->rtv.ptr += index * device->GetDescriptorHandleIncrementSize( D3D12_DESCRIPTOR_HEAP_TYPE_RTV );
			device->CreateRenderTargetView( target->color.Get(), nullptr, target->rtv );
			desc.Format = DXGI_FORMAT_D32_FLOAT;
			desc.Flags = D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL;
			clear = {};
			clear.Format = desc.Format;
			target->depth = resource( D3D12_HEAP_TYPE_DEFAULT, desc, D3D12_RESOURCE_STATE_DEPTH_WRITE, &clear );
			target->dsv = dsvs->GetCPUDescriptorHandleForHeapStart();
			target->dsv.ptr += index * device->GetDescriptorHandleIncrementSize( D3D12_DESCRIPTOR_HEAP_TYPE_DSV );
			device->CreateDepthStencilView( target->depth.Get(), nullptr, target->dsv );
			++index;
		}
		device->CreateShaderResourceView( child.color.Get(), nullptr, srvs->GetCPUDescriptorHandleForHeapStart() );
		const auto textureDesc = main.color->GetDesc();
		UINT64 bytes;
		device->GetCopyableFootprints( &textureDesc, 0, 1, 0, &footprint, nullptr, nullptr, &bytes );
		staging = buffer( D3D12_HEAP_TYPE_READBACK, bytes, D3D12_RESOURCE_STATE_COPY_DEST );

		D3D12_DESCRIPTOR_RANGE range{};
		range.RangeType = D3D12_DESCRIPTOR_RANGE_TYPE_SRV;
		range.NumDescriptors = 1;
		D3D12_ROOT_PARAMETER params[2]{};
		params[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
		params[0].Constants.Num32BitValues = 12;
		params[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_VERTEX;
		params[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
		params[1].DescriptorTable = { 1, &range };
		params[1].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
		D3D12_ROOT_SIGNATURE_DESC root{};
		root.NumParameters = 2;
		root.pParameters = params;
		root.Flags = D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT;
		ComPtr<ID3DBlob> blob, error;
		check( D3D12SerializeRootSignature( &root, D3D_ROOT_SIGNATURE_VERSION_1, &blob, &error ) );
		check( device->CreateRootSignature( 0, blob->GetBufferPointer(), blob->GetBufferSize(), IID_PPV_ARGS( &signature ) ) );
		const std::string scene = "struct V{float4 p:SV_Position;float3 color:COLOR;};V vs(float4 p:POSITION,float3 color:COLOR){V o;o.p=p;o.color=color;return o;}float4 ps(V i):SV_Target{return float4(i.color,1);}";
		scenePso = pipeline( scene, "vs", "ps", 2 );
		aperturePso = pipeline( hlsl, "FixedPortalVS", "FixedPortalPS", 1 );
	}

	ComPtr<ID3D12PipelineState> pipeline( const std::string& hlsl, const char* vs, const char* ps, UINT elements )
	{
		auto vertex = compile( hlsl, vs, "vs_5_1" ), pixel = compile( hlsl, ps, "ps_5_1" );
		D3D12_INPUT_ELEMENT_DESC layout[] = { { "POSITION", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0 },
			{ "COLOR", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 16, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0 } };
		D3D12_GRAPHICS_PIPELINE_STATE_DESC p{};
		p.pRootSignature = signature.Get();
		p.VS = { vertex->GetBufferPointer(), vertex->GetBufferSize() };
		p.PS = { pixel->GetBufferPointer(), pixel->GetBufferSize() };
		p.InputLayout = { layout, elements };
		p.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
		p.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
		p.RasterizerState.DepthClipEnable = TRUE;
		p.DepthStencilState.DepthEnable = TRUE;
		p.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
		p.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_GREATER_EQUAL;
		p.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
		p.SampleMask = UINT_MAX;
		p.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
		p.NumRenderTargets = p.SampleDesc.Count = 1;
		p.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
		p.DSVFormat = DXGI_FORMAT_D32_FLOAT;
		ComPtr<ID3D12PipelineState> out;
		check( device->CreateGraphicsPipelineState( &p, IID_PPV_ARGS( &out ) ) );
		return out;
	}

	void transition( Target& target, D3D12_RESOURCE_STATES state )
	{
		if( target.state == state )
			return;
		D3D12_RESOURCE_BARRIER b{};
		b.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
		b.Transition = { target.color.Get(), D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, target.state, state };
		list->ResourceBarrier( 1, &b );
		target.state = state;
	}
	void begin( Target& target, Vector3 clear )
	{
		current = &target;
		transition( target, D3D12_RESOURCE_STATE_RENDER_TARGET );
		float col[] = { clear.x, clear.y, clear.z, 1 };
		list->ClearRenderTargetView( target.rtv, col, 0, nullptr );
		list->ClearDepthStencilView( target.dsv, D3D12_CLEAR_FLAG_DEPTH, 0, 0, 0, nullptr );
	}
	void bind( ID3D12PipelineState* pso, const void* data, UINT stride, UINT n, D3D_PRIMITIVE_TOPOLOGY topology )
	{
		transition( *current, D3D12_RESOURCE_STATE_RENDER_TARGET );
		list->OMSetRenderTargets( 1, &current->rtv, FALSE, &current->dsv );
		const D3D12_VIEWPORT vp{ 0, 0, float( W ), float( H ), 0, 1 };
		const D3D12_RECT rect{ 0, 0, W, H };
		list->RSSetViewports( 1, &vp );
		list->RSSetScissorRects( 1, &rect );
		list->SetPipelineState( pso );
		list->SetGraphicsRootSignature( signature.Get() );
		auto vb = buffer( D3D12_HEAP_TYPE_UPLOAD, stride * n, D3D12_RESOURCE_STATE_GENERIC_READ );
		void* mapped;
		const D3D12_RANGE noRead{ 0, 0 };
		check( vb->Map( 0, &noRead, &mapped ) );
		memcpy( mapped, data, stride * n );
		vb->Unmap( 0, nullptr );
		const D3D12_VERTEX_BUFFER_VIEW view{ vb->GetGPUVirtualAddress(), stride * n, stride };
		list->IASetVertexBuffers( 0, 1, &view );
		list->IASetPrimitiveTopology( topology );
		uploads.push_back( vb );
	}
	void draw( const Shape& shape, const Matrix& vp )
	{
		std::vector<GPUV> vertices;
		for( const auto& v : shape )
			vertices.push_back( { Transform( Vector4( v.p, 1.f ), vp ), v.color } );
		bind( scenePso.Get(), vertices.data(), sizeof( GPUV ), UINT( vertices.size() ), D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST );
		list->DrawInstanced( UINT( vertices.size() ), 1, 0, 0 );
	}
	void disk( Vector3 a, float radius, const Matrix& vp )
	{
		const auto k = EveFixedPortal::ProjectDisk( a, radius, vp );
		static_assert( sizeof( k ) == 12 * sizeof( float ) );
		transition( child, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE );
		Vector4 corners[] = { { -1, 1, 0, 1 }, { 1, 1, 0, 1 }, { -1, -1, 0, 1 }, { 1, -1, 0, 1 } };
		bind( aperturePso.Get(), corners, sizeof( Vector4 ), 4, D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP );
		auto* heap = srvs.Get();
		list->SetDescriptorHeaps( 1, &heap );
		list->SetGraphicsRoot32BitConstants( 0, 12, &k, 0 );
		list->SetGraphicsRootDescriptorTable( 1, srvs->GetGPUDescriptorHandleForHeapStart() );
		list->DrawInstanced( 4, 1, 0, 0 );
	}
	Image read( Target& target )
	{
		auto prior = target.state;
		transition( target, D3D12_RESOURCE_STATE_COPY_SOURCE );
		D3D12_TEXTURE_COPY_LOCATION src{}, dst{};
		src.pResource = target.color.Get();
		src.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
		dst.pResource = staging.Get();
		dst.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
		dst.PlacedFootprint = footprint;
		list->CopyTextureRegion( &dst, 0, 0, 0, &src, nullptr );
		transition( target, prior );
		check( list->Close() );
		ID3D12CommandList* lists[] = { list.Get() };
		queue->ExecuteCommandLists( 1, lists );
		check( queue->Signal( fence.Get(), ++fenceValue ) );
		check( fence->SetEventOnCompletion( fenceValue, nullptr ) );
		check( device->GetDeviceRemovedReason() );
		if( info )
		{
			bool valid = true;
			for( UINT64 i = 0; i < info->GetNumStoredMessages(); ++i )
			{
				SIZE_T size = 0;
				check( info->GetMessage( i, nullptr, &size ) );
				std::vector<char> message( size );
				auto* m = reinterpret_cast<D3D12_MESSAGE*>( message.data() );
				check( info->GetMessage( i, m, &size ) );
				if( m->Severity <= D3D12_MESSAGE_SEVERITY_WARNING )
					std::cerr << "D3D12: " << m->pDescription << "\n";
				valid &= m->Severity > D3D12_MESSAGE_SEVERITY_ERROR;
			}
			info->ClearStoredMessages();
			require( valid, "D3D12 debug layer reported an error" );
		}
		void* mapped;
		check( staging->Map( 0, nullptr, &mapped ) );
		Image result( W * H );
		for( unsigned y = 0; y < H; ++y )
			memcpy( result.data() + y * W, static_cast<const char*>( mapped ) + footprint.Offset + footprint.Footprint.RowPitch * y, W * sizeof( Pixel ) );
		const D3D12_RANGE noWrite{ 0, 0 };
		staging->Unmap( 0, &noWrite );
		uploads.clear();
		check( allocator->Reset() );
		check( list->Reset( allocator.Get(), nullptr ) );
		return result;
	}
};
