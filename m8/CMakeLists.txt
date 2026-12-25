# M8 builds on its own. M6's registered run refuses to start if the main build
# file, include/ or src/ differ from the frozen version, so none of them
# mentions M8. m8/ghost.hpp is written new, on a book of its own.
#
#   cmake -S m8 -B build/m8 -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/m8
cmake_minimum_required(VERSION 3.24)
project(itchbook_m8 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()
set(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/..)
list(APPEND CMAKE_MODULE_PATH ${ROOT}/cmake)
option(ITCHBOOK_WERROR "Treat warnings as errors" OFF)
set(ITCHBOOK_SANITIZE "" CACHE STRING "Comma-separated sanitizers, e.g. address,undefined")
include(Warnings)
include(Sanitizers)
find_package(ZLIB REQUIRED)

add_executable(itch-place itch_place.cpp ${ROOT}/src/source.cpp)
target_include_directories(itch-place PRIVATE ${ROOT}/include ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(itch-place PRIVATE ZLIB::ZLIB)
itchbook_set_warnings(itch-place)
