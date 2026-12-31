cmake_minimum_required(VERSION 3.15...4.0)
project(${SKBUILD_PROJECT_NAME} LANGUAGES CXX)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)

# On Linux, the viewer needs an OCCT build with EGL (USE_XLIB=OFF), as `make install-occt` creates.
list(APPEND CMAKE_PREFIX_PATH "${CMAKE_CURRENT_SOURCE_DIR}/vendors/occt-egl-install")
find_package(nanobind CONFIG REQUIRED)

find_package(OpenCASCADE CONFIG REQUIRED)

# The viewer draws with WGL on Windows, and with EGL elsewhere.
if(WIN32)
    find_package(OpenGL REQUIRED)
    set(opengl_library OpenGL::GL)
else()
    find_package(OpenGL REQUIRED COMPONENTS EGL)
    set(opengl_library OpenGL::EGL)
endif()

# `_core` must not link OpenGL or EGL: it also works on a system without them.
nanobind_add_module(_core
    cpp/core/core.cpp
    cpp/core/part_operations.cpp
)
target_link_libraries(_core PRIVATE
    TKernel
    TKBRep
    # length of a curve
    TKGeomBase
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

nanobind_add_module(_viewer cpp/viewer/viewer.cpp)
target_link_libraries(_viewer PRIVATE
    TKernel
    TKBRep
    TKService
    TKV3d
    TKOpenGl
    ${opengl_library}
)
if(WIN32)
    # windows.h defines the macros min and max without this.
    target_compile_definitions(_viewer PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
endif()

foreach(extension IN ITEMS _core _viewer)
    target_compile_features(${extension} PRIVATE cxx_std_17)
    target_include_directories(${extension} PRIVATE
        "${CMAKE_CURRENT_SOURCE_DIR}/cpp"
        ${OpenCASCADE_INCLUDE_DIR}
    )
    # OCCT is compiled with this definition, except by MSVC. cpp/core/segfault_guard.h needs it too.
    if(NOT MSVC)
        target_compile_definitions(${extension} PRIVATE OCC_CONVERT_SIGNALS)
    endif()
    # Editable installs use the local OCCT installation, not the wheel's bundled libraries.
    if(SKBUILD_STATE STREQUAL "editable" AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
        set_target_properties(${extension} PROPERTIES INSTALL_RPATH "${OpenCASCADE_LIBRARY_DIR}")
    endif()
endforeach()

install(TARGETS _core _viewer DESTINATION ${SKBUILD_PROJECT_NAME})
