# The package compiles nothing of its own. It builds M12 where it lies (m12/CMakeLists.txt, frozen for the registered
# test) and installs three of its files in the same places relative to each other, so that itchsim.py finds its library
# without being told. The simulator on PyPI and the one of the study are therefore one and the same.
cmake_minimum_required(VERSION 3.24)
project(itchbook_python LANGUAGES CXX)

if(WIN32)
  message(FATAL_ERROR "itchbook runs on Linux and macOS. On Windows, use WSL.")
endif()

# In the repository M12 lies beside this folder. In a source archive scripts/gather.py has put it inside.
set(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/frozen)
if(NOT EXISTS ${ROOT})
  set(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/..)
endif()
if(NOT EXISTS ${ROOT}/m12/api.cpp)
  message(FATAL_ERROR "the simulator is missing: build inside the repository, or from the published source archive")
endif()
add_subdirectory(${ROOT}/m12 m12 EXCLUDE_FROM_ALL)

install(TARGETS itchsim LIBRARY DESTINATION itchbook/build/m12)
install(TARGETS itch-events RUNTIME DESTINATION itchbook/build/m12)
install(FILES ${ROOT}/m12/itchsim.py DESTINATION itchbook/m12)
