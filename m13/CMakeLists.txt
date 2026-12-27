# M13 builds on its own, like M7 to M12: M6's registered run refuses to start if
# the main build file, include/ or src/ differ from the frozen version.
#
#   cmake -S m13 -B build/m13 -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/m13
cmake_minimum_required(VERSION 3.24)
project(itchbook_m13 LANGUAGES CXX)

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
find_package(Threads REQUIRED)

# The arbiter alone, fed from a file of packets and times (no network, no clock).
add_executable(mold-replay mold_replay.cpp)
target_include_directories(mold-replay PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
itchbook_set_warnings(mold-replay)

# Everything that reads bytes from a network, fuzzed (needs clang with libFuzzer, so not Apple's).
option(ITCHBOOK_BUILD_FUZZ "Build the libFuzzer target" OFF)
if(ITCHBOOK_BUILD_FUZZ)
  add_executable(fuzz-feed fuzz/fuzz_feed.cpp ${ROOT}/src/fast_book.cpp ${ROOT}/src/reference_book.cpp)
  target_include_directories(fuzz-feed PRIVATE ${ROOT}/include ${CMAKE_CURRENT_SOURCE_DIR})
  target_compile_options(fuzz-feed PRIVATE -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=all -g -O1)
  target_link_options(fuzz-feed PRIVATE -fsanitize=fuzzer,address,undefined)
  itchbook_set_warnings(fuzz-feed)
endif()

foreach(t itch-send itch-live itch-picture itch-burst itch-state)
  string(REPLACE "-" "_" src ${t})
  if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/${src}.cpp)
    add_executable(${t} ${src}.cpp ${ROOT}/src/source.cpp ${ROOT}/src/fast_book.cpp ${ROOT}/src/reference_book.cpp)
    target_include_directories(${t} PRIVATE ${ROOT}/include ${CMAKE_CURRENT_SOURCE_DIR})
    target_link_libraries(${t} PRIVATE ZLIB::ZLIB Threads::Threads)
    itchbook_set_warnings(${t})
  endif()
endforeach()
