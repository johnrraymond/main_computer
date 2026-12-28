# Appended by the source preparation tool; stand-alone diagnostic target.
add_executable(nj-native-runner nj-native-runner.cpp vendor/hash/sha256/sha256.c)
target_include_directories(nj-native-runner PRIVATE vendor/hash/sha256 vendor/hash)
target_link_libraries(nj-native-runner PRIVATE llama ggml)
target_compile_features(nj-native-runner PRIVATE cxx_std_17)
# Exact Ollama v0.40.25 loader compatibility sources.
set(nj_compat_sources
    ${CMAKE_CURRENT_SOURCE_DIR}/nj-ollama-compat/llama-ollama-compat.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/nj-ollama-compat/llama-ollama-compat-util.cpp)
target_sources(llama PRIVATE ${nj_compat_sources})
target_include_directories(llama PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/nj-ollama-compat)
set_source_files_properties(${nj_compat_sources} TARGET_DIRECTORY llama PROPERTIES SKIP_UNITY_BUILD_INCLUSION ON)
