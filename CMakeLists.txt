cmake_minimum_required(VERSION 3.21)
project(Sterna LANGUAGES CXX)

find_package(Qt6 REQUIRED COMPONENTS Core Qml)
set(CMAKE_AUTOMOC ON)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(sternaprocess MODULE
    native/commandrunner.cpp
    native/commandrunner.h
    native/plugin.cpp
)
target_link_libraries(sternaprocess PRIVATE Qt6::Core Qt6::Qml)

# The package records the checkout and build folder it came from: the widget's
# About page names them in its update command. JSON-escaped.
foreach(dir SOURCE BINARY)
    string(REPLACE "\\" "\\\\" escaped "${CMAKE_${dir}_DIR}")
    string(REPLACE "\"" "\\\"" sterna_${dir}_json "${escaped}")
endforeach()
file(CONFIGURE OUTPUT "${CMAKE_BINARY_DIR}/build.json"
    CONTENT "{\"source\": \"@sterna_SOURCE_json@\", \"build\": \"@sterna_BINARY_json@\"}\n" @ONLY)

# Refresh the complete package on every build, including removed QML/scripts.
# Keep the compiled plugin outside staging so refreshing cannot delete it.
set(package_dir "${CMAKE_BINARY_DIR}/package")
add_custom_target(package ALL
    COMMAND ${CMAKE_COMMAND} -E rm -rf "${package_dir}"
    COMMAND ${CMAKE_COMMAND} -E make_directory "${package_dir}"
    COMMAND ${CMAKE_COMMAND} -E copy
        "${CMAKE_SOURCE_DIR}/metadata.json"
        "${CMAKE_SOURCE_DIR}/LICENSE"
        "${CMAKE_SOURCE_DIR}/NOTICE"
        "${package_dir}/"
    COMMAND ${CMAKE_COMMAND} -E copy_directory
        "${CMAKE_SOURCE_DIR}/contents" "${package_dir}/contents"
    COMMAND ${CMAKE_COMMAND} -E copy
        "${CMAKE_BINARY_DIR}/build.json" "${package_dir}/contents/"
    COMMAND ${CMAKE_COMMAND} -E make_directory "${package_dir}/omp-extension"
    COMMAND ${CMAKE_COMMAND} -E copy
        "${CMAKE_SOURCE_DIR}/omp-extension/waitingfor.ts"
        "${CMAKE_SOURCE_DIR}/omp-extension/session-title.ts"
        "${package_dir}/omp-extension/"
    COMMAND ${CMAKE_COMMAND} -E rm -rf
        "${package_dir}/contents/scripts/__pycache__"
    COMMAND ${CMAKE_COMMAND} -E copy
        "$<TARGET_FILE:sternaprocess>" "${package_dir}/contents/ui/process/"
    DEPENDS sternaprocess
    VERBATIM
)

option(STERNA_BUILD_TESTS "Build the native command-runner regression check" OFF)
if(STERNA_BUILD_TESTS)
    enable_testing()
    add_executable(commandrunner_test
        native/commandrunner_test.cpp
        native/commandrunner.cpp
        native/commandrunner.h
    )
    target_link_libraries(commandrunner_test PRIVATE Qt6::Core)
    add_test(NAME commandrunner COMMAND commandrunner_test)
    # Without a terminal Qt sends qFatal to journald, so ctest showed nothing.
    set_tests_properties(commandrunner PROPERTIES ENVIRONMENT QT_FORCE_STDERR_LOGGING=1)
endif()
