cmake_minimum_required(VERSION 3.24)
project(understory_sim VERSION 0.1.0
        DESCRIPTION "Understory spread-simulation core (IDE + regional SI)"
        LANGUAGES CXX)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(UNDERSTORY_SIM_BUILD_PYTHON "Build the pybind11 module understory_sim" OFF)

if(EMSCRIPTEN)
  add_compile_options(-fwasm-exceptions -msimd128)
  add_link_options(-fwasm-exceptions)
endif()

add_library(understory_sim_core STATIC
  src/convolution.cpp
  src/default_params.cpp
  src/grid.cpp
  src/habitat_bundle.cpp
  src/json.cpp
  src/kernels.cpp
  src/local_model.cpp
  src/npz.cpp
  src/population.cpp
  src/projection.cpp
  src/random.cpp
  src/regional_model.cpp
  src/species.cpp
  src/synthetic_landscape.cpp)
target_include_directories(understory_sim_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_features(understory_sim_core PUBLIC cxx_std_20)
if(CMAKE_CXX_COMPILER_ID MATCHES "Clang|GNU")
  target_compile_options(understory_sim_core PRIVATE -Wall -Wextra -Wpedantic -Wshadow)
endif()
if(EMSCRIPTEN)
  target_compile_options(understory_sim_core PUBLIC -sUSE_ZLIB=1)
  target_link_options(understory_sim_core PUBLIC -sUSE_ZLIB=1)
else()
  find_package(Threads REQUIRED)
  find_package(ZLIB REQUIRED)
  target_link_libraries(understory_sim_core PUBLIC Threads::Threads ZLIB::ZLIB)
endif()

if(UNDERSTORY_SIM_BUILD_PYTHON OR SKBUILD)
  find_package(Python 3.10 REQUIRED COMPONENTS Interpreter Development.Module)
  find_package(pybind11 CONFIG REQUIRED)
  pybind11_add_module(understory_sim_python python/module.cpp)
  set_target_properties(understory_sim_python PROPERTIES OUTPUT_NAME _core)
  target_link_libraries(understory_sim_python PRIVATE understory_sim_core)
  if(SKBUILD)
    install(TARGETS understory_sim_python LIBRARY DESTINATION understory_sim)
  else()
    set(_package_dir ${CMAKE_CURRENT_BINARY_DIR}/python/understory_sim)
    set_target_properties(understory_sim_python PROPERTIES LIBRARY_OUTPUT_DIRECTORY ${_package_dir})
    foreach(file __init__.py _core.pyi)
      configure_file(python/understory_sim/${file} ${_package_dir}/${file} COPYONLY)
    endforeach()
  endif()
endif()

if(EMSCRIPTEN)
  add_executable(understory_sim_wasm wasm/bindings.cpp)
  set_target_properties(understory_sim_wasm PROPERTIES OUTPUT_NAME understory_sim SUFFIX ".mjs")
  target_link_libraries(understory_sim_wasm PRIVATE understory_sim_core)
  target_link_options(understory_sim_wasm PRIVATE
    -lembind
    -sMODULARIZE=1
    -sEXPORT_ES6=1
    -sEXPORT_NAME=createUnderstorySim
    -sALLOW_MEMORY_GROWTH=1
    -sMAXIMUM_MEMORY=4GB
    -sENVIRONMENT=web,worker,node)
endif()
