cmake_minimum_required(VERSION 3.16)
project(pygmalion_core VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(pygmalion_core SHARED
    src/mesh_kernel.cpp
    src/deform_fusion.cpp
)

target_include_directories(pygmalion_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

if (MSVC)
    target_compile_options(pygmalion_core PRIVATE /O2 /W4)
else()
    target_compile_options(pygmalion_core PRIVATE -O3 -Wall -Wextra -Wpedantic -fPIC)
endif()

add_executable(test_cpp_core tests/test_cpp_core.cpp)
target_link_libraries(test_cpp_core PRIVATE pygmalion_core)
if (NOT MSVC)
    target_compile_options(test_cpp_core PRIVATE -O2 -Wall -Wextra)
endif()
