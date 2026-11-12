cmake_minimum_required(VERSION 3.15...4.0)
project(${SKBUILD_PROJECT_NAME} LANGUAGES CXX)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)
list(APPEND CMAKE_PREFIX_PATH "${CMAKE_CURRENT_SOURCE_DIR}/vendors/occt-install")
find_package(nanobind CONFIG REQUIRED)

find_package(OpenCASCADE CONFIG REQUIRED)

nanobind_add_module(_core src/main.cpp)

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

install(TARGETS _core DESTINATION ${SKBUILD_PROJECT_NAME})
