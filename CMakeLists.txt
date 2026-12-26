cmake_minimum_required(VERSION 3.15...4.0)
project(${SKBUILD_PROJECT_NAME} LANGUAGES CXX)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)

# One OCCT build supports either GLX or EGL, so the option also selects the local installation.
option(COMPOSEUI_CAD_USE_EGL "Build the EGL viewer instead of the X11 (GLX) viewer" ON)
if(COMPOSEUI_CAD_USE_EGL)
    list(APPEND CMAKE_PREFIX_PATH "${CMAKE_CURRENT_SOURCE_DIR}/vendors/occt-wayland-install")
else()
    list(APPEND CMAKE_PREFIX_PATH "${CMAKE_CURRENT_SOURCE_DIR}/vendors/occt-install")
endif()
find_package(nanobind CONFIG REQUIRED)

find_package(OpenCASCADE CONFIG REQUIRED)

if(COMPOSEUI_CAD_USE_EGL)
    find_package(OpenGL REQUIRED COMPONENTS EGL)
endif()

nanobind_add_module(_core src/main.cpp)
target_compile_features(_core PRIVATE cxx_std_17)

if(COMPOSEUI_CAD_USE_EGL)
    target_compile_definitions(_core PRIVATE COMPOSEUI_CAD_USE_EGL)
    target_link_libraries(_core PRIVATE OpenGL::EGL)
endif()
target_include_directories(_core PRIVATE ${OpenCASCADE_INCLUDE_DIR})
target_link_libraries(_core PRIVATE
    TKernel
    # step
    TKXSBase
    TKDESTEP
    # viewer/opengl
    TKService
    TKV3d
    TKOpenGl
)

# Editable installs use the local OCCT installation, not the wheel's bundled libraries.
if(SKBUILD_STATE STREQUAL "editable" AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set_target_properties(_core PROPERTIES INSTALL_RPATH "${OpenCASCADE_LIBRARY_DIR}")
endif()

install(TARGETS _core DESTINATION ${SKBUILD_PROJECT_NAME})
