cmake_minimum_required(VERSION 3.15...4.0)
project(${SKBUILD_PROJECT_NAME} LANGUAGES CXX)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)

# The viewer needs an OCCT build that uses EGL (USE_XLIB=OFF), as `make install-occt` creates.
list(APPEND CMAKE_PREFIX_PATH "${CMAKE_CURRENT_SOURCE_DIR}/vendors/occt-egl-install")
find_package(nanobind CONFIG REQUIRED)

find_package(OpenCASCADE CONFIG REQUIRED)

find_package(OpenGL REQUIRED COMPONENTS EGL)

nanobind_add_module(_core src/main.cpp)
target_compile_features(_core PRIVATE cxx_std_17)

# OCCT is compiled with this definition, except by MSVC. src/segfault_guard.h needs the same one.
if(NOT MSVC)
    target_compile_definitions(_core PRIVATE OCC_CONVERT_SIGNALS)
endif()

target_include_directories(_core PRIVATE ${OpenCASCADE_INCLUDE_DIR})
target_link_libraries(_core PRIVATE
    TKernel
    TKBRep
    # step
    TKXSBase
    TKDESTEP
    # viewer/opengl
    TKService
    TKV3d
    TKOpenGl
    OpenGL::EGL
)

# Editable installs use the local OCCT installation, not the wheel's bundled libraries.
if(SKBUILD_STATE STREQUAL "editable" AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set_target_properties(_core PROPERTIES INSTALL_RPATH "${OpenCASCADE_LIBRARY_DIR}")
endif()

install(TARGETS _core DESTINATION ${SKBUILD_PROJECT_NAME})
