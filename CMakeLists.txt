cmake_minimum_required(VERSION 3.15...4.0)
project(${SKBUILD_PROJECT_NAME} LANGUAGES CXX)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)

# The viewer needs an OCCT build that uses EGL (USE_XLIB=OFF), as `make install-occt` creates.
list(APPEND CMAKE_PREFIX_PATH "${CMAKE_CURRENT_SOURCE_DIR}/vendors/occt-egl-install")
find_package(nanobind CONFIG REQUIRED)

find_package(OpenCASCADE CONFIG REQUIRED)

set(extensions _core)
# The viewer draws with EGL, which Windows does not have.
if(NOT WIN32)
    find_package(OpenGL REQUIRED COMPONENTS EGL)
    list(APPEND extensions _viewer)
endif()

# `_core` must not link OpenGL or EGL: it also works on a system without them.
nanobind_add_module(_core src/core.cpp)
target_link_libraries(_core PRIVATE
    TKernel
    TKBRep
    # fuse and split
    TKBO
    TKTopAlgo
    # step
    TKXSBase
    TKDESTEP
    # parts, names, and colors
    TKLCAF
    TKXCAF
    # triangles
    TKMesh
    TKV3d
)

if(NOT WIN32)
    nanobind_add_module(_viewer src/viewer.cpp)
    target_link_libraries(_viewer PRIVATE
        TKernel
        TKBRep
        TKService
        TKV3d
        TKOpenGl
        OpenGL::EGL
    )
endif()

foreach(extension IN LISTS extensions)
    target_compile_features(${extension} PRIVATE cxx_std_17)
    target_include_directories(${extension} PRIVATE ${OpenCASCADE_INCLUDE_DIR})
    # OCCT is compiled with this definition, except by MSVC. src/segfault_guard.h needs the same one.
    if(NOT MSVC)
        target_compile_definitions(${extension} PRIVATE OCC_CONVERT_SIGNALS)
    endif()
    # Editable installs use the local OCCT installation, not the wheel's bundled libraries.
    if(SKBUILD_STATE STREQUAL "editable" AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
        set_target_properties(${extension} PROPERTIES INSTALL_RPATH "${OpenCASCADE_LIBRARY_DIR}")
    endif()
endforeach()

install(TARGETS ${extensions} DESTINATION ${SKBUILD_PROJECT_NAME})
