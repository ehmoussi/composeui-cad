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

# The model that `_core` creates and `_viewer` displays
add_library(model STATIC
    cpp/model/edge_lines.cpp
    cpp/model/model.cpp
    cpp/model/model_edges.cpp
    cpp/model/model_history.cpp
    cpp/model/model_keys.cpp
    cpp/model/part_faces.cpp
)
set_target_properties(model PROPERTIES
    POSITION_INDEPENDENT_CODE ON
    CXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN ON
)
target_link_libraries(model PRIVATE TKernel TKBRep)

# `_core` must not link OpenGL or EGL: it also works on a system without them.
nanobind_add_module(_core
    cpp/core/core.cpp
    cpp/core/display_data.cpp
    cpp/core/item_bindings.cpp
    cpp/core/label_points.cpp
    cpp/core/locked_operations.cpp
    cpp/core/missing_shapes.cpp
    cpp/core/model_items.cpp
    cpp/core/occt_threads.cpp
    cpp/core/packed_rows.cpp
    cpp/core/part_measures.cpp
    cpp/core/part_operations.cpp
    cpp/core/part_reader.cpp
    cpp/core/part_writer.cpp
    cpp/core/segfault_guard.cpp
    cpp/core/shape_geometry.cpp
    cpp/core/triangles.cpp
)
target_link_libraries(_core PRIVATE
    model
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

nanobind_add_module(_viewer
    cpp/viewer/face_wall.cpp
    cpp/viewer/gl_context.cpp
    cpp/viewer/gl_operation.cpp
    cpp/viewer/marked_shape.cpp
    cpp/viewer/meshes.cpp
    cpp/viewer/native_viewer.cpp
    cpp/viewer/near_items.cpp
    cpp/viewer/style.cpp
    cpp/viewer/viewer.cpp
    cpp/viewer/viewer_camera.cpp
    cpp/viewer/viewer_picks.cpp
)
target_link_libraries(_viewer PRIVATE
    model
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

foreach(target IN ITEMS model _core _viewer)
    target_compile_features(${target} PRIVATE cxx_std_17)
    target_include_directories(${target} PRIVATE
        "${CMAKE_CURRENT_SOURCE_DIR}/cpp"
        ${OpenCASCADE_INCLUDE_DIR}
    )
    # OCCT is compiled with this definition, except by MSVC. segfault_guard.cpp and part_reader.cpp,
    # in cpp/core/, need it too.
    if(NOT MSVC)
        target_compile_definitions(${target} PRIVATE OCC_CONVERT_SIGNALS)
    endif()
endforeach()

foreach(extension IN ITEMS _core _viewer)
    # Editable installs use the local OCCT installation, not the wheel's bundled libraries.
    if(SKBUILD_STATE STREQUAL "editable" AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
        set_target_properties(${extension} PROPERTIES INSTALL_RPATH "${OpenCASCADE_LIBRARY_DIR}")
    endif()
endforeach()

install(TARGETS _core _viewer DESTINATION ${SKBUILD_PROJECT_NAME})
