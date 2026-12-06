# How the fixed portal renders on DirectX 12

Trinity renders the far end of a Destiny portal into a full-size color texture, then draws that texture through a depth-tested disk at the entrance. The EVE space scene owns the linked camera and draw order. TrinityAL translates those draws into D3D12 resource transitions, shader bindings and pipeline state. Destiny owns the ship crossing in the same ballpark. The [setup guide](fixed-portal.md#enable-it-in-a-space-scene-job) connects the two.

**Verified on DirectX 12 on December 6, 2026.** A Windows Blue host loaded the source-built `_trinity_dx12_internal.pyd` on an NVIDIA GeForce RTX 5090. The scene used a real Destiny ballpark and prepared `res:/graphics/effect.dx12/managed/space/system/fixedportal.sm_hi`. The render job passed the same pixel assertions used by the [DX11 scene test](fixed-portal.md#verify-the-alignment).

![Native DX12 render target showing the exit grid through the circular entrance and a green column in front](images/fixed-portal-dx12-on.png)

The white cube marks the ship's post-crossing position. The white grid is at the exit. Compare the [unaltered portal-off frame](images/fixed-portal-dx12-off.png) from the same camera. Both PNGs are 384 × 256 render-target readbacks from Trinity.

| Native scene check | Measured result |
| --- | --- |
| Ship alignment, head-on | 132 newly bright pixels. The centroid was 0.342 pixels from the predicted center. |
| Ship alignment, camera moved sideways | 132 newly bright pixels. The centroid error was 0.278 pixels. |
| Aperture boundary | Zero changed pixels outside the disk tolerance in either marker view or the grid scene. |
| Foreground depth | All 2,514 interior column pixels retained their exact RGB values. The column hid 184 interior grid pixels. |
| Two renders in one simulation tick | Both camera poses reproduced their reference silhouettes. |

The [native measurement report](validation/fixed-portal-dx12.json) includes camera positions, predicted and measured centroids, and the loaded module and effect. This test covers one-hop opaque rendering in the fixture scene. It does not measure game-client frame time.

A second run with D3D12 GPU-based validation produced a byte-identical portal-on PNG and measurement report. The [device queue](validation/fixed-portal-dx12-debug-queue.json) returned zero messages through Trinity's error and corruption filter. Its storage filter denied 1,241 messages and the count limit discarded none. This check covers diagnostics visible under those filters. The PNGs record the rendered output. No PIX command-stream capture was taken.

## One frame, from ballpark to screen

1. **Select an entrance.** Immediately before the space driver runs, the [Python binding](../python/fixed_portal_bridge.py) copies the current park's two absolute centers and radius to the driver. After the scene update, [`PreparePortal`](../trinity/Eve/EveSpaceSceneRenderDriver.cpp) subtracts the scene origin in double precision. Both disks face world +Z. Of the front-facing disks intersecting the camera frustum, the driver tries the nearer one first. An active TAA or upscaling context, debug visualization, an unresolved aperture at the current float precision, or an unavailable effect leaves the ordinary view visible.
2. **Map the camera through the pair.** For entrance `A`, exit `B` and eye `P`, the [linked camera](../trinity/Eve/EveFixedPortalCamera.h) places the eye at `B + rotateY(180°, P − A)` and rotates its basis the same way. It replaces the perspective projection's Z column so the exit plane clips away geometry on the wrong side. X, Y and W stay unchanged, so corresponding points land on the same screen pixel. CPU culling uses the clipped frustum. The GPU's [reversed-depth conversion](../trinity/Utilities/PerspectiveDepth.h) uses `W − Z` and preserves the oblique plane even when the eye looks across the disk.
3. **Capture the destination.** After reflection faces and before the main view, [`Execute`](../trinity/Eve/EveSpaceSceneRenderDriver.cpp) renders the same loaded scene from the linked camera. The `FixedPortalView` pass draws opaque world geometry with its own depth prepass and light view. It skips remote sky, transparency, shadows, temporal history and further portals. The driver retains the pooled color texture for the main draw. It captures at most once per driver per render frame. A second execution can reuse it only when view, clipped projection, render size and simulation time match. A different eye in that frame gets no disk.
4. **Composite at the entrance.** [`RenderMainPass`](../trinity/Eve/EveSpaceScene.cpp) draws the disk after local opaque geometry and before the opaque-color snapshot and local transparency. The [compositor](../trinity/Eve/EveFixedPortalComposite.cpp) projects the entrance center and its two radius vectors onto a quad. The [pixel shader](../shaders/Managed/Space/System/FixedPortal.fxh) discards pixels outside the circle and loads mip 0 of `PortalExitColor` at the integer screen pixel. It writes the **entrance plane's depth** to `SV_Depth`. A nearer opaque object therefore hides the remote image if it participated in the local depth prepass. Clamping the plane depth to 1 keeps the opening visible between the eye and the ordinary near plane.

## What the D3D12 command list uses

| Resource | During the exit capture | During the main view |
| --- | --- | --- |
| `fixedPortalColor` | Render target at the main view's internal dimensions and format (default `R16G16B16A16_FLOAT`). The pool requests both render-target and shader-resource usage. | The driver unbinds render-target slot 0 after capture. The final RTV unbind queues a transition from `RENDER_TARGET` to the texture's default `PIXEL_SHADER_RESOURCE \| NON_PIXEL_SHADER_RESOURCE` state. The aperture reads it through a shader-resource view (SRV). |
| Scene depth | The linked view clears its `D32_FLOAT` depth target to 0 for reversed Z. Only the destination color is carried into the composite. | The disk tests against local depth. The scene switches local depth from read-only to `DEPTH_WRITE` around the draw, then restores read-only depth. The [effect](../shaders/Managed/Space/System/FixedPortal.fx) enables depth writes and declares `LessEqual`, which the inverted space-scene depth test turns into `GreaterEqual`. Culling and blending are disabled. The disk needs no stencil attachment. |

The [DX12 texture implementation](../trinityal/dx12/Tr2TextureALDx12.cpp) chooses the default resource state. In the [DX12 render context](../trinityal/dx12/Tr2RenderContextDx12.cpp), `SetRenderTarget` and `SetReadOnlyDepth` queue transitions. The draw path applies the graphics pipeline state and root signature, commits the [resource bindings](../trinityal/dx12/util/ResourceBindingsDx12.cpp) and flushes the required barriers before issuing the draw. The portal code itself issues no D3D12 barriers.

## Compile the aperture effect

The driver requests `res:/Graphics/Effect/Managed/Space/System/FixedPortal.fx`. [`ConvertEffectPath`](../trinity/Shader/Tr2Effect.cpp) resolves the high-quality variant on DX12 to `res:/graphics/effect.dx12/managed/space/system/fixedportal.sm_hi`. The other quality suffixes are `.sm_lo` and `.sm_depth`. All three compiled variants contained `vs_5_1` and `ps_5_1` bytecode, as selected by the [DX12 effect compiler](../shadercompiler/EffectCompilerDX12.cpp). The `SHADERMODEL` define below selects the Trinity quality tier.

From the Trinity repository root, with a Windows `ShaderCompiler.exe` from this tree on `PATH`, this PowerShell example compiles all three files into a scratch directory. Use `PLATFORM 6` for [DirectX 12](../shadercompiler/Platforms.h).

```powershell
$out = New-Item -ItemType Directory -Force "$env:TEMP/trinity-fixed-portal-dx12"
$fx = 'shaders/Managed/Space/System/FixedPortal.fx'
foreach ($tier in @(@('hi', 4), @('lo', 3), @('depth', 5))) {
    $dest = Join-Path $out.FullName "fixedportal.sm_$($tier[0])"
    ShaderCompiler.exe /single /O3 /define SHADERMODEL $tier[1] /define PLATFORM 6 $fx $dest
    if ($LASTEXITCODE -ne 0) { throw "Failed to compile $dest" }
}
```

## Verify a DX12 frame

Build the Windows renderer with [`BUILD_DX12=ON`](../CMakeLists.txt) and load the resulting `trinity_dx12` module in Blue. Mount the compiled files under `graphics/effect.dx12/managed/space/system/` in the host's `res:/` tree, alongside the DX12 scene materials and post-processing effects. Follow the [ballpark and render-job setup](fixed-portal.md#enable-it-in-a-space-scene-job) with TAA and upscaling disabled.

The [native scene test](../tests/portal/native_scene_smoke.py) accepts `--backend dx12`, checks that the host loaded the matching module and effect, and reads back its own render target. On DX12 it creates a hardware device with a hidden window for the swap chain. The window never supplies the captured pixels.

On the prepared Windows workspace, run the following from the directory containing `trinity_exp001`. The first command takes the root of an existing staged Frontier client with both resource indexes and its `ResFiles` directory. It verifies the fixture assets and compiles the portal effect into a separate resource mount.

```powershell
$client = '../clientbuilds/EF-3767371-Staging'
python build/portal-dx12-fixture/prepare.py $client
./build/portal-dx12-native/run.ps1 Configure
./build/portal-dx12-native/run.ps1 trinity_dx12
python build/run-portal-dx12.py
```

The launcher writes the raw PNGs, `native-portal-report.json` and the module, effect and frame checksums under `build/portal-dx12-native/capture/`. On a different Blue installation, run `native_scene_smoke.py RESOURCE_ROOT OUTPUT --backend dx12` with the DX12 renderer and the portal-enabled Destiny module on the host's search path.

To repeat the GPU validation run on the same workspace, build the [queue reader](../tests/portal/dx12/diagnostics) and use a separate output directory.

```powershell
cmake -S trinity_exp001/tests/portal/dx12/diagnostics -B build/portal-dx12-fixture/queue-helper -A x64
cmake --build build/portal-dx12-fixture/queue-helper --config Release --target portal_diagnostics
python build/run-portal-dx12.py --device-debug --output build/portal-dx12-native/capture-debug
```

### Independent D3D12 raster test

The [standalone CTest](../tests/portal/dx12/CMakeLists.txt) exercises the production camera and aperture HLSL against a native Destiny crossing fixture. On an NVIDIA GeForce RTX 5090 with the D3D12 debug layer enabled, its 576 × 384 readbacks matched the geometrically clipped reference with zero differing pixels in both camera poses. The ship marker finished 0.14 pixels from its predicted position head-on and 0.30 pixels away after strafing. With the eye 0.0125 units from the entrance and a 0.05 near plane, all 221,184 pixels matched the exit image.

The test builds its own D3D12 pipeline. It checks the GPU geometry and sampling independently of the Blue scene driver. A Windows build with `BUILD_TESTING`, `BUILD_DX12` and `DESTINY_PORTAL_FIXTURE` set registers it as `fixed_portal_dx12_readback`.
