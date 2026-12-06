// Optional read-only diagnostic for the native Blue portal fixture on Windows.
#include <d3d12.h>
#include <d3d12sdklayers.h>
#include <dxgi1_2.h>
#include <wrl/client.h>
#include <algorithm>
#include <array>
#include <cstdio>
#include <cwchar>
#include <vector>
using Microsoft::WRL::ComPtr;

struct QueueStats {
    UINT64 luid, stored, visible, denied, discarded;
    UINT storageMatches, retrievalMatches;
};
using OnMessage = void(*)(UINT severity, UINT id, const char* text, SIZE_T length);
constexpr D3D12_MESSAGE_ID ignoreIds[] = {
    D3D12_MESSAGE_ID_COPY_DESCRIPTORS_INVALID_RANGES,
    D3D12_MESSAGE_ID_CLEARRENDERTARGETVIEW_MISMATCHINGCLEARVALUE,
    D3D12_MESSAGE_ID_CLEARDEPTHSTENCILVIEW_MISMATCHINGCLEARVALUE
};
constexpr D3D12_MESSAGE_SEVERITY levels[] = {
    D3D12_MESSAGE_SEVERITY_CORRUPTION, D3D12_MESSAGE_SEVERITY_ERROR
};

// Tr2PrimaryRenderContextAL::SetupInfoQueue installs these on the active
// device. A fresh device or an uninstrumented device cannot pass this check.
bool matches(ID3D12InfoQueue* q, bool storage) {
    SIZE_T bytes = 0;
    auto get = [&](D3D12_INFO_QUEUE_FILTER* f) {
        return storage ? q->GetStorageFilter(f, &bytes) : q->GetRetrievalFilter(f, &bytes);
    };
    if (FAILED(get(nullptr)) || bytes < sizeof(D3D12_INFO_QUEUE_FILTER)) return false;
    std::vector<BYTE> mem(bytes);
    auto f = reinterpret_cast<D3D12_INFO_QUEUE_FILTER*>(mem.data());
    if (FAILED(get(f))) return false;
    auto& a = f->AllowList;
    auto& d = f->DenyList;
    return a.NumCategories == 0 && a.NumIDs == 0 && a.NumSeverities == 2 &&
        d.NumCategories == 0 && d.NumSeverities == 0 && d.NumIDs == 3 &&
        std::is_permutation(std::begin(levels), std::end(levels), a.pSeverityList) &&
        std::is_permutation(std::begin(ignoreIds), std::end(ignoreIds), d.pIDList);
}

extern "C" __declspec(dllexport) HRESULT InspectPortalQueue(UINT vendor, UINT deviceId,
    const wchar_t* description, const wchar_t* display, QueueStats* out, OnMessage onMessage) {
    if (!description || !display || !out || !onMessage) return E_INVALIDARG;
    *out = {};
    ComPtr<IDXGIFactory1> factory;
    HRESULT hr = CreateDXGIFactory1(IID_PPV_ARGS(&factory));
    if (FAILED(hr)) return hr;
    // Trinity indexes adapter/output pairs. Match its actual display instead
    // of assuming the Blue index is identical to a DXGI adapter index.
    for (UINT i=0;;++i) {
        ComPtr<IDXGIAdapter1> adapter;
        hr = factory->EnumAdapters1(i, &adapter);
        if (FAILED(hr)) return hr;
        DXGI_ADAPTER_DESC1 desc{};
        if (FAILED(hr=adapter->GetDesc1(&desc))) return hr;
        if (vendor != desc.VendorId || deviceId != desc.DeviceId ||
            _wcsicmp(description, desc.Description) != 0) continue;
        for (UINT j=0;;++j) {
            ComPtr<IDXGIOutput> output;
            hr = adapter->EnumOutputs(j, &output);
            if (hr == DXGI_ERROR_NOT_FOUND) break;
            if (FAILED(hr)) return hr;
            DXGI_OUTPUT_DESC d{};
            if (FAILED(hr=output->GetDesc(&d))) return hr;
            if (_wcsicmp(display, d.DeviceName) != 0) continue;
            ComPtr<ID3D12Device> device;
            if (FAILED(hr=D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&device)))) return hr;
            auto luid = device->GetAdapterLuid();
            if (luid.HighPart != desc.AdapterLuid.HighPart || luid.LowPart != desc.AdapterLuid.LowPart) return E_UNEXPECTED;
            out->luid = (UINT64(UINT(luid.HighPart)) << 32) | luid.LowPart;
            ComPtr<ID3D12InfoQueue> q;
            if (FAILED(hr=device.As(&q))) return hr;
            out->storageMatches = matches(q.Get(), true);
            out->retrievalMatches = matches(q.Get(), false);
            if (!out->storageMatches || !out->retrievalMatches) return E_UNEXPECTED;
            out->stored = q->GetNumStoredMessages();
            out->visible = q->GetNumStoredMessagesAllowedByRetrievalFilter();
            out->denied = q->GetNumMessagesDeniedByStorageFilter();
            out->discarded = q->GetNumMessagesDiscardedByMessageCountLimit();
            for (UINT64 k=0;k<out->visible;++k) {
                SIZE_T n=0;
                if (FAILED(hr=q->GetMessage(k, nullptr, &n))) return hr;
                if (n < sizeof(D3D12_MESSAGE)) return E_UNEXPECTED;
                std::vector<BYTE> data(n);
                auto msg = reinterpret_cast<D3D12_MESSAGE*>(data.data());
                if (FAILED(hr=q->GetMessage(k, msg, &n))) return hr;
                onMessage(msg->Severity, msg->ID, msg->pDescription, msg->DescriptionByteLength);
            }
            return S_OK;
        }
    }
}

#ifdef PORTAL_QUEUE_SELF_TEST
// Runs in a separate process. Only this test populates a queue or emits
// messages. The DLL used in the Blue host never enables or alters the layer.
bool sawMessage = false;
int main() {
    ComPtr<ID3D12Debug> debug;
    if (FAILED(D3D12GetDebugInterface(IID_PPV_ARGS(&debug)))) return 1;
    debug->EnableDebugLayer();
    ComPtr<IDXGIFactory1> factory;
    ComPtr<IDXGIAdapter1> adapter;
    ComPtr<IDXGIOutput> output;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory))) ||
        FAILED(factory->EnumAdapters1(0, &adapter)) || FAILED(adapter->EnumOutputs(0, &output))) return 2;
    DXGI_ADAPTER_DESC1 desc{};
    DXGI_OUTPUT_DESC d{};
    if (FAILED(adapter->GetDesc1(&desc)) || FAILED(output->GetDesc(&d))) return 3;
    ComPtr<ID3D12Device> device;
    ComPtr<ID3D12InfoQueue> q;
    if (FAILED(D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&device))) ||
        FAILED(device.As(&q))) return 4;
    QueueStats stats{};
    auto callback = [](UINT, UINT, const char* text, SIZE_T) {
        if (strstr(text, "Portal diagnostic self-test")) sawMessage = true;
    };
    if (InspectPortalQueue(desc.VendorId, desc.DeviceId, desc.Description, d.DeviceName, &stats, callback) != E_UNEXPECTED) return 5;
    D3D12_INFO_QUEUE_FILTER f{};
    D3D12_MESSAGE_SEVERITY severity[] = {levels[0], levels[1]};
    D3D12_MESSAGE_ID ids[] = {ignoreIds[0], ignoreIds[1], ignoreIds[2]};
    f.AllowList.NumSeverities = 2; f.AllowList.pSeverityList = severity;
    f.DenyList.NumIDs = 3; f.DenyList.pIDList = ids;
    if (FAILED(q->PushStorageFilter(&f)) || FAILED(q->PushRetrievalFilter(&f))) return 6;
    if (FAILED(q->AddApplicationMessage(D3D12_MESSAGE_SEVERITY_ERROR, "Portal diagnostic self-test"))) return 7;
    if (FAILED(InspectPortalQueue(desc.VendorId, desc.DeviceId, desc.Description, d.DeviceName, &stats, callback)) || !sawMessage) return 8;
    std::wprintf(L"PASS on %ls (%ls): rejected unconfigured queue, observed message from original device.\n", desc.Description, d.DeviceName);
    return 0;
}
#endif
