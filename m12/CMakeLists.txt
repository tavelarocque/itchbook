# M12 builds on its own. M6's registered run refuses to start if the main build
# file, include/ or src/ differ from the frozen version, so none of them
# mentions M12.
#
#   cmake -S m12 -B build/m12 -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/m12
cmake_minimum_required(VERSION 3.24)
project(itchbook_m12 LANGUAGES CXX)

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

add_executable(itch-events itch_events.cpp ${ROOT}/src/source.cpp)
target_include_directories(itch-events PRIVATE ${ROOT}/include ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(itch-events PRIVATE ZLIB::ZLIB)
itchbook_set_warnings(itch-events)

# Which stocks have a one-tick spread on a day (docs/src/m12_registration.md).
add_executable(itch-ticks itch_ticks.cpp ${ROOT}/src/source.cpp ${ROOT}/src/fast_book.cpp ${ROOT}/src/reference_book.cpp)
target_include_directories(itch-ticks PRIVATE ${ROOT}/include)
target_link_libraries(itch-ticks PRIVATE ZLIB::ZLIB)
itchbook_set_warnings(itch-ticks)

# M6's tool that cuts a few stocks out of a day, for the slow second version of the runs (m12/ref/runsref.py).
add_executable(itch-slice ${ROOT}/m6/itch_slice.cpp ${ROOT}/src/source.cpp)
target_include_directories(itch-slice PRIVATE ${ROOT}/include)
target_link_libraries(itch-slice PRIVATE ZLIB::ZLIB)
itchbook_set_warnings(itch-slice)

# The exchange itself, loaded by m12/itchsim.py.
add_library(itchsim SHARED api.cpp)
target_include_directories(itchsim PRIVATE ${ROOT}/include ${CMAKE_CURRENT_SOURCE_DIR})
itchbook_set_warnings(itchsim)
