cmake_minimum_required(VERSION 3.16)
project(pygmalion_core VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(pygmalion_core SHARED
    src/mesh_kernel.cpp
    src/deform_fusion.cpp
    src/vector_geometry.cpp
    third_party/clipper2/src/clipper.engine.cpp
    third_party/clipper2/src/clipper.offset.cpp
    third_party/clipper2/src/clipper.rectclip.cpp
)

target_include_directories(pygmalion_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

target_include_directories(pygmalion_core SYSTEM PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/third_party/clipper2/include
)

if (MSVC)
    # 静态链接 MSVC 运行时（/MT），避免用户干净 Windows 机器缺少 vcruntime140/msvcp140 而加载失败。
    set_target_properties(pygmalion_core PROPERTIES
        MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
    target_compile_options(pygmalion_core PRIVATE /O2 /W4)
else()
    target_compile_options(pygmalion_core PRIVATE -O3 -Wall -Wextra -Wpedantic -fPIC)
endif()

add_executable(test_cpp_core tests/test_cpp_core.cpp)
target_link_libraries(test_cpp_core PRIVATE pygmalion_core)
if (NOT MSVC)
    target_compile_options(test_cpp_core PRIVATE -O2 -Wall -Wextra)
endif()
