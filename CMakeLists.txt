cmake_minimum_required(VERSION 3.21)
project(QuirewiseCli VERSION 0.9.0 LANGUAGES C)

include(GNUInstallDirs)
include(CTest)

if(NOT TARGET Quirewise::Core)
    if(QUIREWISE_CORE_SOURCE_DIR)
        add_subdirectory("${QUIREWISE_CORE_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-core")
    else()
        find_package(QuirewiseCore CONFIG REQUIRED)
    endif()
endif()

set(QUIREWISE_BASE_SOURCE_DIR "" CACHE PATH "base source tree")
if(NOT TARGET Quirewise::Types)
    if(QUIREWISE_TYPES_SOURCE_DIR)
        add_subdirectory("${QUIREWISE_TYPES_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-types")
    else()
        find_package(QuirewiseTypes CONFIG REQUIRED)
    endif()
endif()

if(NOT TARGET Quirewise::Txt)
    if(QUIREWISE_TXT_SOURCE_DIR)
        set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
        add_subdirectory("${QUIREWISE_TXT_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-txt")
    else()
        find_package(QuirewiseTxt CONFIG REQUIRED)
    endif()
endif()

option(QUIREWISE_WITH_PDF "Register the PDF provider" ON)
if(QUIREWISE_WITH_PDF)
    if(NOT TARGET Quirewise::Pdf)
        if(QUIREWISE_PDF_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_PDF_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-pdf")
        elseif(QUIREWISE_PDF_SOURCE_DIR STREQUAL "")
            # Without a source directory PDF support is simply not compiled in.
        endif()
    endif()
endif()

option(QUIREWISE_WITH_EBOOK "Register the ebook providers" ON)
if(QUIREWISE_WITH_EBOOK)
    if(NOT TARGET Quirewise::Ebook)
        if(QUIREWISE_EBOOK_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_EBOOK_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-ebook")
        endif()
    endif()
endif()

option(QUIREWISE_WITH_OFFICE "Register the Office providers" ON)
if(QUIREWISE_WITH_OFFICE)
    if(NOT TARGET Quirewise::Office)
        if(QUIREWISE_OFFICE_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_OFFICE_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-office")
        endif()
    endif()
endif()

option(QUIREWISE_WITH_IMAGE "Register the image provider" ON)
if(QUIREWISE_WITH_IMAGE)
    if(NOT TARGET Quirewise::Image)
        if(QUIREWISE_IMAGE_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_IMAGE_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-image")
        endif()
    endif()
endif()

# PDF pages are rasterized for image targets (for example `convert page.pdf
# --to png`) through the public PDF SDK (Quirewise::PdfView + Quirewise::PdfRaster).
# The CLI does not copy a rasterizer or a PNG encoder; the image provider still
# encodes the requested target. The runtime dependency closure includes the
# PDF SDK (pdf-sdk). A missing SDK is a configuration error, not a silent
# fallback to the lossy image-block route.
option(QUIREWISE_WITH_PDF_RASTER
       "Route PDF pages to image targets through the public PDF SDK rasterizer" ON)
if(QUIREWISE_WITH_PDF_RASTER AND QUIREWISE_WITH_PDF AND QUIREWISE_WITH_IMAGE)
    if(NOT TARGET Quirewise::PdfRaster OR NOT TARGET Quirewise::PdfView)
        if(QUIREWISE_PDF_SDK_SOURCE_DIR)
            # The CLI gate runs the CLI's own tests and the provider dependency
            # tests. The SDK's own component tests stay in the SDK CI (and in
            # the SDK card); embedding them here would duplicate that suite and
            # pull SDK-only leak tests into the caller gate.
            set(_qw_cli_saved_build_testing "${BUILD_TESTING}")
            set(BUILD_TESTING OFF)
            add_subdirectory("${QUIREWISE_PDF_SDK_SOURCE_DIR}"
                             "${CMAKE_CURRENT_BINARY_DIR}/quirewise-pdf-sdk")
            set(BUILD_TESTING "${_qw_cli_saved_build_testing}")
        else()
            find_package(QuirewisePdfRaster CONFIG QUIET)
        endif()
    endif()
    if(NOT TARGET Quirewise::PdfRaster OR NOT TARGET Quirewise::PdfView)
        message(FATAL_ERROR
            "Quirewise CLI rasterizes PDF pages for image targets through the public "
            "PDF SDK. Configure with -DQUIREWISE_PDF_SDK_SOURCE_DIR=<quirewise-pdf-sdk "
            "checkout> (or an installed QuirewisePdfRaster/QuirewisePdfView package). "
            "The CLI package requires the PDF SDK (pdf-sdk) dependency for this build.")
    endif()
endif()


option(QUIREWISE_WITH_DATA "Register the data providers" ON)
if(QUIREWISE_WITH_DATA)
    if(NOT TARGET Quirewise::Data)
        if(QUIREWISE_DATA_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_DATA_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-data")
        endif()
    endif()
endif()

option(QUIREWISE_WITH_TEXT "Register the markup text provider" ON)
# The markup-text provider is part of Quirewise::Txt since v0.6; no separate
# package is added here.

option(QUIREWISE_WITH_COMIC "Register the comic provider" ON)
# The comic provider is part of Quirewise::Page since v0.6.

option(QUIREWISE_WITH_ARCHIVE "Register the archive provider" ON)
if(QUIREWISE_WITH_ARCHIVE)
    if(NOT TARGET Quirewise::Archive)
        if(QUIREWISE_ARCHIVE_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_ARCHIVE_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-archive")
        endif()
    endif()
endif()

option(QUIREWISE_WITH_PAGE "Register the page provider" ON)
if(QUIREWISE_WITH_PAGE)
    if(NOT TARGET Quirewise::Page)
        if(QUIREWISE_PAGE_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_PAGE_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-page")
        endif()
    endif()
endif()

option(QUIREWISE_WITH_PDG "Register the PDG/PDZ provider when it is available" ON)
if(QUIREWISE_WITH_PDG AND NOT TARGET Quirewise::Pdg)
    if(QUIREWISE_PDG_SOURCE_DIR AND EXISTS "${QUIREWISE_PDG_SOURCE_DIR}/CMakeLists.txt")
        add_subdirectory("${QUIREWISE_PDG_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-pdg")
    else()
        find_package(QuirewisePdg CONFIG QUIET)
    endif()
    if(NOT TARGET Quirewise::Pdg)
        message(STATUS "QuirewisePdg is not available; building without the PDG/PDZ provider")
        set(QUIREWISE_WITH_PDG OFF)
    endif()
endif()

option(QUIREWISE_WITH_VECTOR "Register the vector provider" ON)
if(QUIREWISE_WITH_VECTOR)
    if(NOT TARGET Quirewise::Vector)
        if(QUIREWISE_VECTOR_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_VECTOR_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-vector")
        endif()
    endif()
endif()

option(QUIREWISE_WITH_AUDIO "Register the audio provider" ON)
option(QUIREWISE_WITH_SUBTITLE "Register the subtitle providers" ON)
# Audio and subtitle providers share Quirewise::Media since v0.6.
if(NOT TARGET Quirewise::Media AND QUIREWISE_MEDIA_SOURCE_DIR)
    add_subdirectory("${QUIREWISE_MEDIA_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-media")
endif()

option(QUIREWISE_WITH_SPREADSHEET "Register the legacy spreadsheet provider" ON)
# The XLS/CSV/TSV provider is part of Quirewise::Office since v0.6.

option(QUIREWISE_WITH_EBOOK_EXTRAS "Register the ebook extras provider" ON)
# MDX/MDD/HTMLZ/TXTZ/PMLZ are part of Quirewise::Ebook since v0.6.

option(QUIREWISE_WITH_OFFICE_EXTRAS "Register the EML/HWPX provider" ON)
# EML/HWPX are part of Quirewise::Office since v0.6.

option(QUIREWISE_WITH_XPS "Register the XPS provider" ON)
if(QUIREWISE_WITH_XPS)
    if(NOT TARGET Quirewise::Xps)
        if(QUIREWISE_XPS_SOURCE_DIR)
            set(QUIREWISE_CORE_SOURCE_DIR "${QUIREWISE_CORE_SOURCE_DIR}" CACHE PATH "core source tree")
            add_subdirectory("${QUIREWISE_XPS_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-xps")
        endif()
    endif()
endif()

add_executable(quirewise
    src/main.c
    src/cli_commands.c)
target_compile_features(quirewise PRIVATE c_std_11)
if(QUIREWISE_PRODUCT_VERSION)
    target_compile_definitions(quirewise PRIVATE
        QW_CLI_VERSION="${QUIREWISE_PRODUCT_VERSION}")
else()
    # Keep the default --version, the project version and the release manifest
    # on one product version when no explicit override is passed.
    target_compile_definitions(quirewise PRIVATE
        QW_CLI_VERSION="${PROJECT_VERSION}")
endif()
target_link_libraries(quirewise PRIVATE Quirewise::Core Quirewise::Txt)
if(TARGET Quirewise::Pdf)
    target_link_libraries(quirewise PRIVATE Quirewise::Pdf)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_PDF=1)
endif()
if(QUIREWISE_WITH_PDF_RASTER AND TARGET Quirewise::PdfView AND TARGET Quirewise::PdfRaster)
    target_link_libraries(quirewise PRIVATE Quirewise::PdfView Quirewise::PdfRaster)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_PDF_RASTER=1)
endif()
if(TARGET Quirewise::Office)
    target_link_libraries(quirewise PRIVATE Quirewise::Office)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_OFFICE=1)
endif()
if(TARGET Quirewise::Ebook)
    target_link_libraries(quirewise PRIVATE Quirewise::Ebook)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_EBOOK=1)
endif()
if(QUIREWISE_WITH_IMAGE AND TARGET Quirewise::Image)
    target_link_libraries(quirewise PRIVATE Quirewise::Image)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_IMAGE=1)
endif()
if(TARGET Quirewise::Media AND QUIREWISE_WITH_SUBTITLE)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_SUBTITLE=1)
endif()
if(QUIREWISE_WITH_DATA AND TARGET Quirewise::Data)
    target_link_libraries(quirewise PRIVATE Quirewise::Data)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_DATA=1)
endif()
if(QUIREWISE_WITH_TEXT)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_TEXT=1)
endif()
if(QUIREWISE_WITH_COMIC AND TARGET Quirewise::Page)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_COMIC=1)
endif()
if(QUIREWISE_WITH_ARCHIVE AND TARGET Quirewise::Archive)
    target_link_libraries(quirewise PRIVATE Quirewise::Archive)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_ARCHIVE=1)
endif()
if(TARGET Quirewise::Page)
    target_link_libraries(quirewise PRIVATE Quirewise::Page)
if(TARGET Quirewise::Media)
    target_link_libraries(quirewise PRIVATE Quirewise::Media)
endif()
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_PAGE=1)
endif()
if(QUIREWISE_WITH_PDG AND TARGET Quirewise::Pdg)
    target_link_libraries(quirewise PRIVATE Quirewise::Pdg)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_PDG=1)
endif()
if(TARGET Quirewise::Vector)
    target_link_libraries(quirewise PRIVATE Quirewise::Vector)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_VECTOR=1)
endif()
if(TARGET Quirewise::Media AND QUIREWISE_WITH_AUDIO)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_AUDIO=1)
endif()
if(QUIREWISE_WITH_SPREADSHEET)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_SPREADSHEET=1)
endif()
if(QUIREWISE_WITH_EBOOK_EXTRAS)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_EBOOK_EXTRAS=1)
endif()
if(QUIREWISE_WITH_OFFICE_EXTRAS)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_OFFICE_EXTRAS=1)
endif()
if(TARGET Quirewise::Xps)
    target_link_libraries(quirewise PRIVATE Quirewise::Xps)
    target_compile_definitions(quirewise PRIVATE QUIREWISE_WITH_XPS=1)
endif()
if(WIN32)
    target_link_libraries(quirewise PRIVATE shell32)
    if(CMAKE_C_COMPILER_ID STREQUAL "GNU")
        # Ship a self-contained executable: no libgcc_s or libwinpthread imports.
        # On MSYS2 the GCC driver adds -lpthread by default, and libgcc_eh's
        # emutls object references pthread when linked code uses thread-local
        # storage, so the executable would otherwise import libwinpthread-1.dll.
        target_link_options(quirewise PRIVATE -static)
    endif()
endif()
if(MSVC)
    target_compile_options(quirewise PRIVATE /W4)
else()
    target_compile_options(quirewise PRIVATE -Wall -Wextra -Wpedantic
        -Wshadow -Wstrict-prototypes -Wmissing-prototypes)
endif()

install(TARGETS quirewise RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}")

option(QUIREWISE_BUILD_MIGRATOR "Build the experimental v1 JSON preservation tool" OFF)
option(QUIREWISE_MIGRATE_TEST_HOOKS
       "Build quirewise-migrate with deterministic fault injection hooks for tests" OFF)
if(QUIREWISE_BUILD_MIGRATOR)
    if(NOT TARGET Quirewise::Ir)
        if(QUIREWISE_IR_SOURCE_DIR)
            add_subdirectory("${QUIREWISE_IR_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/quirewise-ir")
        else()
            find_package(QuirewiseIr CONFIG REQUIRED)
        endif()
    endif()
    add_executable(quirewise-migrate src/migrate.c)
    target_compile_features(quirewise-migrate PRIVATE c_std_11)
    target_link_libraries(quirewise-migrate PRIVATE Quirewise::Core Quirewise::Ir)
    if(QUIREWISE_MIGRATE_TEST_HOOKS)
        target_compile_definitions(quirewise-migrate PRIVATE QUIREWISE_MIGRATE_TEST_HOOKS=1)
    endif()
    if(TARGET Quirewise::TxtM5Ir)
        target_compile_definitions(quirewise-migrate PRIVATE QW_MIGRATE_FLOW=1)
        target_link_libraries(quirewise-migrate PRIVATE Quirewise::TxtM5Ir)
        target_sources(quirewise-migrate PRIVATE src/migrate_flow.c)
    endif()
    install(TARGETS quirewise-migrate RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}")
endif()

if(BUILD_TESTING)
    find_package(Python3 COMPONENTS Interpreter QUIET)
    if(Python3_Interpreter_FOUND)
        if(TARGET quirewise-migrate)
            add_test(NAME quirewise_cli_migration
                COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/migration.py"
                        "$<TARGET_FILE:quirewise>" "$<TARGET_FILE:quirewise-migrate>")
            if(TARGET Quirewise::TxtM5Ir)
                add_test(NAME quirewise_cli_migration_flow
                    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/migration_flow.py"
                            "$<TARGET_FILE:quirewise>" "$<TARGET_FILE:quirewise-migrate>")
                add_test(NAME quirewise_cli_migration_matrix
                    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/migration_matrix.py"
                            "$<TARGET_FILE:quirewise>" "$<TARGET_FILE:quirewise-migrate>" --flow)
            else()
                add_test(NAME quirewise_cli_migration_matrix
                    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/migration_matrix.py"
                            "$<TARGET_FILE:quirewise>" "$<TARGET_FILE:quirewise-migrate>")
            endif()
            if(QUIREWISE_MIGRATE_TEST_HOOKS)
                add_test(NAME quirewise_cli_migration_faults
                    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/migration_faults.py"
                            "$<TARGET_FILE:quirewise>" "$<TARGET_FILE:quirewise-migrate>")
            endif()
        endif()
        add_test(NAME quirewise_cli_smoke
            COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_smoke.py"
                    "$<TARGET_FILE:quirewise>" "${CMAKE_CURRENT_BINARY_DIR}/smoke")
        add_test(NAME quirewise_cli_pdf_reading_order
            COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_pdf_reading_order.py"
                    "$<TARGET_FILE:quirewise>" "${CMAKE_CURRENT_BINARY_DIR}/pdf-reading-order")
        if(TARGET Quirewise::Pdf)
            # M2 regressions: raw-source PDF/A requests must fail honestly, and
            # Flow list marker/body geometry must share one baseline and the
            # body indent. Uses the historical W3C/RFC PDFs when the PDF
            # fixtures are reachable from the checkout.
            add_test(NAME quirewise_cli_pdf_regressions
                COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_pdf_regressions.py"
                        "$<TARGET_FILE:quirewise>" "${CMAKE_CURRENT_BINARY_DIR}/pdf-regressions")
        endif()
        add_test(NAME quirewise_cli_text_scale
            COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_text_scale.py"
                    "$<TARGET_FILE:quirewise>" "${CMAKE_CURRENT_BINARY_DIR}/text-scale")
        if(QUIREWISE_WITH_PDF_RASTER AND TARGET Quirewise::PdfRaster)
            add_test(NAME quirewise_cli_pdf_raster
                COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_pdf_raster.py"
                        "$<TARGET_FILE:quirewise>" "${CMAKE_CURRENT_BINARY_DIR}/pdf-raster")
        endif()

        # Corpus integration runner for owner manifests and the aggregated lock.
        # Corpus files live in the owner repositories; the lock records owner
        # repository, repository-relative path and SHA-256. The test is
        # registered when the owner repositories and the Core schema directory
        # are reachable from this checkout or from the integrated layout
        # (libraries/ + products/ as siblings).
        set(QUIREWISE_LIBRARIES_DIR "" CACHE PATH
            "Directory containing the corpus owner repositories")
        set(QUIREWISE_CORE_SCHEMA_DIR "" CACHE PATH
            "Directory with ir-v1/provider-descriptor/corpus-manifest schemas")
        if(NOT QUIREWISE_LIBRARIES_DIR)
            foreach(_candidate
                    "${CMAKE_CURRENT_SOURCE_DIR}/../libraries"
                    "${CMAKE_CURRENT_SOURCE_DIR}/../../libraries"
                    "${CMAKE_CURRENT_SOURCE_DIR}/.."
                    "${CMAKE_CURRENT_SOURCE_DIR}/../..")
                if(EXISTS "${_candidate}/quirewise-core")
                    set(QUIREWISE_LIBRARIES_DIR "${_candidate}")
                    break()
                endif()
            endforeach()
        endif()
        if(NOT QUIREWISE_CORE_SCHEMA_DIR)
            foreach(_candidate
                    "${QUIREWISE_CORE_SOURCE_DIR}/schema"
                    "${QUIREWISE_LIBRARIES_DIR}/quirewise-core/schema"
                    "${CMAKE_CURRENT_SOURCE_DIR}/../quirewise-core/schema")
                if(EXISTS "${_candidate}/ir-v1.schema.json")
                    set(QUIREWISE_CORE_SCHEMA_DIR "${_candidate}")
                    break()
                endif()
            endforeach()
        endif()
        if(QUIREWISE_LIBRARIES_DIR AND QUIREWISE_CORE_SCHEMA_DIR)
            set(_corpus_exclusions)
            if(NOT QUIREWISE_WITH_PDG)
                list(APPEND _corpus_exclusions --exclude-format pdg --exclude-format pdz)
            endif()
            add_test(NAME quirewise_cli_conformance
                COMMAND "${Python3_EXECUTABLE}"
                        "${CMAKE_CURRENT_SOURCE_DIR}/tests/conformance/runner.py"
                        --quirewise "$<TARGET_FILE:quirewise>"
                        --corpus-lock "${CMAKE_CURRENT_SOURCE_DIR}/tests/conformance/corpus.lock.json"
                        ${_corpus_exclusions}
                        --libraries-root "${QUIREWISE_LIBRARIES_DIR}"
                        --schema-dir "${QUIREWISE_CORE_SCHEMA_DIR}"
                        --report "${CMAKE_CURRENT_BINARY_DIR}/conformance/conformance.json"
                        --workdir "${CMAKE_CURRENT_BINARY_DIR}/conformance/work")
            # The full conversion matrix runs thousands of CLI invocations under LSan.
            set_tests_properties(quirewise_cli_conformance PROPERTIES TIMEOUT 3600)
        else()
            message(STATUS "quirewise_cli_conformance not registered: corpus owner repositories or Core schemas not found")
        endif()
    else()
        message(STATUS "Python3 not found; quirewise_cli_smoke is skipped")
    endif()
endif()
