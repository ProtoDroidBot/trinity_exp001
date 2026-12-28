cmake_minimum_required(VERSION 3.19)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(TrinityPortalReadback LANGUAGES CXX)
    enable_testing()
endif()
if(NOT TARGET CcpMath)
    find_package(carbon-math CONFIG REQUIRED)
endif()
add_executable(portal_readback portal_readback.cpp)
target_include_directories(portal_readback PRIVATE ../../trinity)
target_compile_features(portal_readback PRIVATE cxx_std_17)
# Carbon Math's Requirements.h defines the Windows SDK guards before including Windows.h.
target_link_libraries(portal_readback PRIVATE CcpMath d3d11 d3dcompiler)
set(DESTINY_PORTAL_FIXTURE "" CACHE FILEPATH "Native tick and client crossing samples emitted by destiny_fixture.py")
if(DESTINY_PORTAL_FIXTURE)
    add_test(NAME fixed_portal_dx11_readback COMMAND portal_readback
        "${DESTINY_PORTAL_FIXTURE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/../../shaders/Managed/Space/System/FixedPortal.fxh"
        "${CMAKE_CURRENT_BINARY_DIR}/captures")
endif()
