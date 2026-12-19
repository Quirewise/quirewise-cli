/* Quirewise CLI command execution: read/convert/write/merge/split and the
 * provider capability/listing verbs. Option parsing and diagnostics stay in
 * main.c. */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "quirewise/core/core.h"
#if QUIREWISE_WITH_PDF
#include "quirewise/pdf/pdf.h"
#endif
#if QUIREWISE_WITH_PDF_RASTER
#include "quirewise/pdf_raster/pdf_raster.h"
#include "quirewise/pdf_view/pdf_view.h"
#endif
#include "cli_private.h"

QW_CLI_LOCAL int qw_cli_run_read(const QwCliOptions *options) {
    QwReadOptions read_options;
    QwCliSource source;
    QwDocument *document = NULL;
    QwReport *report = qw_report_create();
    QwSink sink;
    QwError error;
    QwBuffer output;
    int status;
    int exit_code;
    size_t page_first = 0;
    size_t page_last = 0;

    qw_error_clear(&error);
    qw_read_options_init(&read_options);
    read_options.format_hint = options->format_hint;
    read_options.password = options->password;
    read_options.source_path = options->input;
    read_options.metadata_only = options->mode_metadata;
    read_options.text_only = options->mode_text;
    read_options.skip_glyph_images = options->no_glyph_images;
    /* Ask providers for both views: the CLI's IR output (--json) and text
     * targets consume the logical Flow view, while the PDF writer keeps using
     * the fidelity Fixed view. Providers that ignore view_hints are unaffected;
     * the PDF provider builds its Flow projection only when Flow is
     * requested, so direct qw_read/qw_convert callers keep the older Fixed-only
     * read. */
    read_options.view_hints =
        QW_VIEW_MASK(QW_VIEW_FIXED) | QW_VIEW_MASK(QW_VIEW_FLOW);
    if (options->repair_text != NULL &&
        !qw_cli_parse_repair(options->repair_text,
                             &read_options.repair_level)) {
        fprintf(stderr, "error: unknown repair level '%s'\n",
                options->repair_text);
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (options->pages_text != NULL) {
        if (!qw_cli_parse_pages(options->pages_text, &page_first, &page_last)) {
            fprintf(stderr, "error: invalid page range '%s'\n",
                    options->pages_text);
            qw_report_destroy(report);
            return QW_EXIT_USAGE;
        }
        read_options.page_first = page_first;
        read_options.page_last = page_last;
        read_options.has_page_range = 1;
    }
    if (!qw_cli_apply_limits(options, &read_options.limits)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (options->has_view && !options->mode_text) {
        fprintf(stderr, "error: read --view is only valid with --text\n");
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (options->mode_json && (options->mode_text || options->mode_metadata)) {
        fprintf(stderr, "error: --json, --text and --metadata are exclusive\n");
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }

    {
        int is_directory = 0;
        if (qw_path_is_directory(options->input, &is_directory) !=
            QW_STATUS_OK) {
            is_directory = 0;
        }
        if (is_directory) {
            if (options->format_hint == NULL || options->format_hint[0] == '\0') {
                fprintf(stderr,
                        "error: directory input needs --format "
                        "(for example --format pdg)\n");
                qw_report_destroy(report);
                return QW_EXIT_USAGE;
            }
            status = qw_read_path(options->input, &read_options, &document,
                                  report);
        } else {
            status = qw_cli_open_source(options->input, &source, &error);
            if (status != QW_STATUS_OK) {
                qw_report_set_error(report, &error);
                qw_cli_report_error(report, "cannot open the input");
                qw_report_destroy(report);
                return qw_cli_status_to_exit(status);
            }
            status = qw_read(&source.source, &read_options, &document, report);
            qw_cli_close_source(&source);
        }
    }
    if (status != QW_STATUS_OK) {
        qw_cli_report_error(report, "read failed");
        qw_report_destroy(report);
        return qw_cli_status_to_exit(status);
    }

    qw_buffer_init(&output);
    if (options->mode_metadata) {
        if (qw_cli_open_sink(options->output, options->overwrite, &sink,
                             &error) != QW_STATUS_OK) {
            qw_report_set_error(report, &error);
            qw_cli_report_error(report, "cannot open the output");
            status = QW_STATUS_ERR_IO;
        } else {
            status = qw_cli_emit_metadata(document, &sink);
            status = qw_cli_finish_sink(&sink, status);
        }
    } else if (options->mode_text) {
        if (qw_cli_open_sink(options->output, options->overwrite, &sink,
                             &error) != QW_STATUS_OK) {
            qw_report_set_error(report, &error);
            qw_cli_report_error(report, "cannot open the output");
            status = QW_STATUS_ERR_IO;
        } else {
            status = qw_write(document, "txt", NULL, &sink, report);
            status = qw_cli_finish_sink(&sink, status);
        }
    } else {
        status = qw_document_serialize(document, QW_IR_FORMAT_JSON, &output);
        if (status == QW_STATUS_OK) {
            if (qw_cli_open_sink(options->output, options->overwrite, &sink,
                                 &error) != QW_STATUS_OK) {
                qw_report_set_error(report, &error);
                qw_cli_report_error(report, "cannot open the output");
                status = QW_STATUS_ERR_IO;
            } else {
                if (qw_sink_write_all(&sink, output.data, output.size) !=
                    QW_STATUS_OK) {
                    status = QW_STATUS_ERR_IO;
                }
                status = qw_cli_finish_sink(&sink, status);
            }
        }
        qw_buffer_free(&output);
    }

    exit_code = qw_cli_status_to_exit(status);
    if (status != QW_STATUS_OK) {
        qw_cli_report_error(report, "read failed");
    }
    qw_cli_report_notes(report);
    if (options->mode_json && options->mode_text == 0 &&
        options->mode_metadata == 0) {
        /* `read --json` already used stdout for the document. */
    }
    qw_report_destroy(report);
    qw_document_free(document);
    return exit_code;
}

static int qw_cli_load_document(const char *path, QwDocument **out_document) {
    QwCliSource source;
    QwBuffer buffer;
    QwLimits limits;
    QwError error;
    QwSource memory;
    int status;

    qw_error_clear(&error);
    qw_buffer_init(&buffer);
    qw_limits_init(&limits);
    status = qw_cli_open_source(path, &source, &error);
    if (status != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot open IR JSON '%s'\n", path);
        return status;
    }
    status = qw_source_read_all(&source.source, &buffer, &limits, &error);
    qw_cli_close_source(&source);
    if (status != QW_STATUS_OK) {
        qw_buffer_free(&buffer);
        fprintf(stderr, "error: cannot read IR JSON '%s'\n", path);
        return status;
    }
    status = qw_source_memory(buffer.data, buffer.size, &memory);
    if (status == QW_STATUS_OK) {
        status = qw_document_parse(buffer.data, buffer.size, out_document,
                                   &error);
        qw_source_close(&memory);
    }
    qw_buffer_free(&buffer);
    if (status != QW_STATUS_OK) {
        fprintf(stderr, "error: %s: %s\n",
                error.code[0] != '\0' ? error.code : "json",
                error.message[0] != '\0' ? error.message : "cannot parse IR JSON");
        return status;
    }
    return QW_STATUS_OK;
}

#if QUIREWISE_WITH_PDF_RASTER
/* Image targets are registered by the image provider as "image-<target>". */
static int qw_cli_target_is_image(const char *target) {
    const QwProvider *writer;
    if (target == NULL) {
        return 0;
    }
    writer = qw_registry_find_writer_for_target(target);
    return writer != NULL && writer->id != NULL &&
           strncmp(writer->id, "image-", 6) == 0;
}

/*
 * Rasterizes one PDF page through the public PDF SDK (PdfView + PdfRaster) and
 * hands a one-page Fixed image document to the registered image writer, which
 * owns the target encoding. This keeps the CLI free of private headers and of
 * a second rasterizer or PNG encoder.
 */
static int qw_cli_rasterize_pdf_to_sink(const QwCliOptions *options,
                                        const QwConvertOptions *convert_options,
                                        const uint8_t *data, size_t size,
                                        QwSink *sink, QwReport *report,
                                        const QwLimits *limits) {
    QwPdfViewOptions view_options;
    QwPdfRasterOptions raster_options;
    QwPdfRasterImage image;
    QwPdfViewDoc *view = NULL;
    QwDocumentBuilder *builder = NULL;
    QwDocument *document = NULL;
    QwWriteOptions write_options;
    QwError error;
    QwStatus status;
    QwStatus outcome = QW_STATUS_OK;
    size_t page_count;
    size_t page_index = 0u;
    size_t repaired;
    char message[192];
    char header[64];
    int header_length;
    size_t pixel_count;
    size_t ppm_size;
    uint8_t *ppm;
    QwFixedPage *page;
    QwFixedBlock *block;
    size_t index;

    qw_error_clear(&error);
    qw_pdf_view_options_init(&view_options);
    view_options.password = convert_options->password;
    view_options.repair_level = convert_options->repair_level;
    view_options.limits = *limits;
    status = qw_pdf_view_open_memory(data, size, &view_options, &view, &error);
    if (status != QW_STATUS_OK) {
        if (status == QW_STATUS_ERR_RESOURCE_LIMIT) {
            qw_error_clear(&error);
            qw_error_set(&error, status, "pdf/page_budget",
                         "the document exceeds the configured page budget");
            qw_report_set_error(report, &error);
        } else if (qw_error_is_set(&error)) {
            qw_report_set_error(report, &error);
        } else {
            qw_report_add_error(report, status, "pdf/open_failed",
                                "cannot open the PDF");
        }
        return (int)status;
    }
    if (qw_pdf_view_lock_state(view) != QW_PDF_VIEW_UNLOCKED) {
        qw_error_clear(&error);
        qw_error_set(&error, QW_STATUS_ERR_SECURITY, "pdf/password",
                     "the PDF password is missing or incorrect");
        qw_report_set_error(report, &error);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_SECURITY;
    }
    repaired = qw_pdf_view_repair_count(view);
    if (repaired > 0u) {
        snprintf(message, sizeof(message),
                 "the PDF was opened with %llu repair action(s)",
                 (unsigned long long)repaired);
        qw_report_add_warning(report, "pdf/repaired", message, options->input);
    }
    page_count = qw_pdf_view_page_count(view);
    if (page_count == 0u) {
        qw_error_clear(&error);
        qw_error_set(&error, QW_STATUS_ERR_FORMAT, "pdf/no_pages",
                     "the document has no readable pages");
        qw_report_set_error(report, &error);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_FORMAT;
    }
    if ((uint64_t)page_count > limits->max_pages) {
        qw_error_clear(&error);
        qw_error_set(&error, QW_STATUS_ERR_RESOURCE_LIMIT, "pdf/page_budget",
                     "the document exceeds the configured page budget");
        qw_report_set_error(report, &error);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_RESOURCE_LIMIT;
    }
    if (convert_options->has_page_range) {
        page_index = convert_options->page_first;
    }
    if (page_index >= page_count) {
        qw_error_clear(&error);
        snprintf(message, sizeof(message),
                 "page %llu is outside the document (%llu page(s))",
                 (unsigned long long)(page_index + 1u),
                 (unsigned long long)page_count);
        qw_error_set(&error, QW_STATUS_ERR_INVALID_ARGUMENT,
                     "convert/page_range", message);
        qw_report_set_error(report, &error);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_INVALID_ARGUMENT;
    }
    qw_pdf_raster_options_init(&raster_options);
    memset(&image, 0, sizeof(image));
    status = qw_pdf_raster_page(view, page_index, &raster_options, &image);
    if (status != QW_STATUS_OK) {
        const char *code = "pdf/raster_failed";
        const char *text = "the page could not be rasterized";
        if (status == QW_STATUS_ERR_RESOURCE_LIMIT) {
            code = "pdf/raster_budget";
            text = "the page exceeds the raster pixel budget";
        } else if (status == QW_STATUS_ERR_SECURITY) {
            code = "pdf/password";
            text = "the document is locked";
        } else if (status == QW_STATUS_ERR_INVALID_ARGUMENT) {
            code = "convert/page_range";
            text = "the selected page cannot be rasterized";
        }
        qw_report_add_error(report, status, code, text);
        qw_pdf_view_close(view);
        return (int)status;
    }
    if (image.ops_skipped > 0u) {
        snprintf(message, sizeof(message),
                 "the rasterizer skipped %llu page operation(s); the image may be incomplete",
                 (unsigned long long)image.ops_skipped);
        qw_report_add_warning(report, "pdf/raster_skipped", message,
                              options->input);
    }
    if (image.truncated) {
        qw_report_add_warning(report, "pdf/raster_truncated",
                              "the raster image was truncated by the pixel budget",
                              options->input);
    }
    if (image.pixels == NULL || image.width <= 0 || image.height <= 0 ||
        (size_t)image.width > SIZE_MAX / 4u / (size_t)image.height ||
        image.bytes < (size_t)image.width * (size_t)image.height * 4u) {
        qw_report_add_error(report, QW_STATUS_ERR_DECODE, "pdf/raster_failed",
                            "the rasterizer returned no usable image");
        qw_pdf_raster_image_free(&image);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_DECODE;
    }
    header_length = snprintf(header, sizeof(header), "P6\n%d %d\n255\n",
                             image.width, image.height);
    if (header_length <= 0 || (size_t)header_length >= sizeof(header)) {
        qw_report_add_error(report, QW_STATUS_ERR_INTERNAL, "pdf/raster_failed",
                            "cannot format the raster image header");
        qw_pdf_raster_image_free(&image);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_INTERNAL;
    }
    pixel_count = (size_t)image.width * (size_t)image.height;
    if (pixel_count > (SIZE_MAX - (size_t)header_length) / 3u) {
        qw_report_add_error(report, QW_STATUS_ERR_RESOURCE_LIMIT,
                            "pdf/raster_budget",
                            "the raster image is too large to buffer");
        qw_pdf_raster_image_free(&image);
        qw_pdf_view_close(view);
        return (int)QW_STATUS_ERR_RESOURCE_LIMIT;
    }
    ppm_size = (size_t)header_length + pixel_count * 3u;
    builder = qw_document_builder_create(&error);
    if (builder == NULL) {
        if (qw_error_is_set(&error)) {
            qw_report_set_error(report, &error);
        } else {
            qw_report_add_error(report, QW_STATUS_ERR_OUT_OF_MEMORY,
                                "internal/out_of_memory",
                                "cannot create the raster document");
        }
        outcome = QW_STATUS_ERR_OUT_OF_MEMORY;
        goto cleanup;
    }
    page = qw_builder_add_fixed_page(builder, (double)image.width,
                                     (double)image.height, 0);
    if (page == NULL) {
        qw_report_add_error(report, QW_STATUS_ERR_OUT_OF_MEMORY,
                            "internal/out_of_memory",
                            "cannot add the raster page");
        outcome = QW_STATUS_ERR_OUT_OF_MEMORY;
        goto cleanup;
    }
    block = qw_fixed_page_add_block(page, QW_FIXED_IMAGE);
    if (block == NULL) {
        qw_report_add_error(report, QW_STATUS_ERR_OUT_OF_MEMORY,
                            "internal/out_of_memory",
                            "cannot add the raster image block");
        outcome = QW_STATUS_ERR_OUT_OF_MEMORY;
        goto cleanup;
    }
    ppm = (uint8_t *)qw_arena_alloc(qw_document_builder_arena(builder),
                                    ppm_size, 1);
    if (ppm == NULL) {
        qw_report_add_error(report, QW_STATUS_ERR_OUT_OF_MEMORY,
                            "internal/out_of_memory",
                            "cannot allocate the raster image payload");
        outcome = QW_STATUS_ERR_OUT_OF_MEMORY;
        goto cleanup;
    }
    memcpy(ppm, header, (size_t)header_length);
    {
        uint8_t *dst = ppm + header_length;
        const uint8_t *src = image.pixels;
        for (index = 0u; index < pixel_count; ++index) {
            dst[index * 3u] = src[index * 4u];
            dst[index * 3u + 1u] = src[index * 4u + 1u];
            dst[index * 3u + 2u] = src[index * 4u + 2u];
        }
    }
    block->bbox.x0 = 0.0;
    block->bbox.y0 = 0.0;
    block->bbox.x1 = (double)image.width;
    block->bbox.y1 = (double)image.height;
    block->has_confidence = 1;
    block->confidence = 1.0;
    block->image.media_type = "image/x-portable-pixmap";
    block->image.data = ppm;
    block->image.size = ppm_size;
    block->image.pixel_width = (uint32_t)image.width;
    block->image.pixel_height = (uint32_t)image.height;
    document = qw_document_builder_finish(builder, &error);
    if (document == NULL) {
        if (qw_error_is_set(&error)) {
            qw_report_set_error(report, &error);
        } else {
            qw_report_add_error(report, QW_STATUS_ERR_OUT_OF_MEMORY,
                                "internal/out_of_memory",
                                "cannot finalize the raster document");
        }
        qw_document_builder_destroy(builder);
        builder = NULL;
        outcome = QW_STATUS_ERR_OUT_OF_MEMORY;
        goto cleanup;
    }
    builder = NULL;
    qw_write_options_init(&write_options);
    write_options.view = QW_VIEW_FIXED;
    write_options.limits = *limits;
    write_options.cancel = convert_options->cancel;
    write_options.cancel_context = convert_options->cancel_context;
    outcome = (QwStatus)qw_write(document, options->target, &write_options,
                                 sink, report);
    if (report != NULL) {
        QwMetrics *metrics = qw_report_metrics(report);
        if (metrics != NULL) {
            metrics->bytes_read = (uint64_t)size;
            metrics->pages = 1;
            metrics->blocks = 1;
        }
    }

cleanup:
    if (document != NULL) {
        qw_document_free(document);
    }
    if (builder != NULL) {
        qw_document_builder_destroy(builder);
    }
    qw_pdf_raster_image_free(&image);
    qw_pdf_view_close(view);
    return (int)outcome;
}

/*
 * Image targets buffer the input once so a PDF can be routed to the SDK
 * rasterizer instead of the image-block writer. Non-PDF inputs keep going
 * through the generic convert path, using the same buffered bytes (which also
 * keeps stdin inputs working).
 */
static int qw_cli_convert_image_target(const QwCliOptions *options,
                                       QwConvertOptions *convert_options,
                                       QwReport *report) {
    QwCliSource source;
    QwBuffer buffer;
    QwLimits limits;
    QwSink sink;
    QwSource memory;
    QwError error;
    QwStatus status;
    char format[32];
    int is_pdf = 0;

    qw_error_clear(&error);
    limits = convert_options->limits;
    qw_limits_apply_defaults(&limits);
    convert_options->limits = limits;
    qw_buffer_init(&buffer);
    status = (QwStatus)qw_cli_open_source(options->input, &source, &error);
    if (status != QW_STATUS_OK) {
        qw_report_set_error(report, &error);
        return (int)status;
    }
    status = qw_source_read_all(&source.source, &buffer, &limits, &error);
    qw_cli_close_source(&source);
    if (status != QW_STATUS_OK) {
        qw_buffer_free(&buffer);
        if (qw_error_is_set(&error)) {
            qw_report_set_error(report, &error);
        } else {
            qw_report_add_error(report, status, "read/failed",
                                "cannot read the input");
        }
        return (int)status;
    }
    if (qw_registry_detect_bytes(buffer.data, buffer.size, format,
                                 sizeof(format)) == QW_STATUS_OK) {
        is_pdf = strcmp(format, "pdf") == 0;
    } else if (options->format_hint != NULL &&
               options->format_hint[0] != '\0') {
        is_pdf = strcmp(options->format_hint, "pdf") == 0;
    }
    status = (QwStatus)qw_cli_open_sink(options->output, options->overwrite,
                                        &sink, &error);
    if (status != QW_STATUS_OK) {
        qw_report_set_error(report, &error);
        qw_buffer_free(&buffer);
        return (int)QW_STATUS_ERR_IO;
    }
    if (is_pdf) {
        status = (QwStatus)qw_cli_rasterize_pdf_to_sink(
            options, convert_options, buffer.data, buffer.size, &sink, report,
            &limits);
    } else {
        status = qw_source_memory(buffer.data, buffer.size, &memory);
        if (status != QW_STATUS_OK) {
            qw_report_add_error(report, status, "internal/out_of_memory",
                                "cannot buffer the input source");
        } else {
            status = (QwStatus)qw_convert(&memory, options->target,
                                          convert_options, &sink, report);
            qw_source_close(&memory);
        }
    }
    status = (QwStatus)qw_cli_finish_sink(&sink, (int)status);
    qw_buffer_free(&buffer);
    return (int)status;
}
#endif

QW_CLI_LOCAL int qw_cli_run_convert(const QwCliOptions *options) {
    QwConvertOptions convert_options;
    QwReadOptions read_options;
    QwWriteOptions write_options;
    QwDocument *document = NULL;
    QwCliSource source;
    QwSink sink;
    QwReport *report = qw_report_create();
    QwError error;
    size_t page_first = 0;
    size_t page_last = 0;
    int status;
    int exit_code;

    if (!qw_cli_validate_profile(options, options->target)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    qw_error_clear(&error);
    qw_convert_options_init(&convert_options);
    convert_options.format_hint = options->format_hint;
    convert_options.password = options->password;
    convert_options.source_path = options->input;
    convert_options.overwrite = options->overwrite;
    convert_options.profile = options->profile;
    if (options->repair_text != NULL &&
        !qw_cli_parse_repair(options->repair_text,
                             &convert_options.repair_level)) {
        fprintf(stderr, "error: unknown repair level '%s'\n",
                options->repair_text);
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (options->pages_text != NULL) {
        if (!qw_cli_parse_pages(options->pages_text, &page_first, &page_last)) {
            fprintf(stderr, "error: invalid page range '%s'\n",
                    options->pages_text);
            qw_report_destroy(report);
            return QW_EXIT_USAGE;
        }
        convert_options.page_first = page_first;
        convert_options.page_last = page_last;
        convert_options.has_page_range = 1;
    }
    if (!qw_cli_apply_limits(options, &convert_options.limits)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (options->view_text != NULL &&
        !qw_cli_parse_view(options->view_text, &convert_options.view)) {
        fprintf(stderr, "error: unknown view '%s'\n", options->view_text);
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }

    {
        int is_directory = 0;
        if (qw_path_is_directory(options->input, &is_directory) !=
            QW_STATUS_OK) {
            is_directory = 0;
        }
        if (is_directory) {
            if (options->format_hint == NULL || options->format_hint[0] == '\0') {
                fprintf(stderr,
                        "error: directory input needs --format "
                        "(for example --format pdg)\n");
                qw_report_destroy(report);
                return QW_EXIT_USAGE;
            }
            if (qw_cli_open_sink(options->output, options->overwrite, &sink,
                                 &error) != QW_STATUS_OK) {
                qw_report_set_error(report, &error);
                qw_cli_report_error(report, "cannot open the output");
                qw_report_destroy(report);
                return qw_cli_status_to_exit(QW_STATUS_ERR_IO);
            }
            status = qw_convert_path(options->input, options->target,
                                     &convert_options, &sink, report);
            status = qw_cli_finish_sink(&sink, status);
        } else {
#if QUIREWISE_WITH_PDF_RASTER
            if (qw_cli_target_is_image(options->target) &&
                (convert_options.view < 0 ||
                 convert_options.view == QW_VIEW_FIXED)) {
                status = qw_cli_convert_image_target(options, &convert_options,
                                                     report);
            } else
#endif
            {
                status = qw_cli_open_source(options->input, &source, &error);
                if (status != QW_STATUS_OK) {
                    qw_report_set_error(report, &error);
                    qw_cli_report_error(report, "cannot open the input");
                    qw_report_destroy(report);
                    return qw_cli_status_to_exit(status);
                }
                if (qw_cli_open_sink(options->output, options->overwrite, &sink,
                                     &error) != QW_STATUS_OK) {
                    qw_report_set_error(report, &error);
                    qw_cli_report_error(report, "cannot open the output");
                    qw_cli_close_source(&source);
                    qw_report_destroy(report);
                    return qw_cli_status_to_exit(QW_STATUS_ERR_IO);
                }
                /* Read and write explicitly instead of qw_convert(): the CLI
                 * asks the provider for the Flow view through view_hints while
                 * preserving every convert option (profile, view, repair,
                 * page range, limits and overwrite semantics). */
                qw_read_options_init(&read_options);
                read_options.format_hint = convert_options.format_hint;
                read_options.password = convert_options.password;
                read_options.source_path = convert_options.source_path;
                read_options.page_first = convert_options.page_first;
                read_options.page_last = convert_options.page_last;
                read_options.has_page_range = convert_options.has_page_range;
                read_options.repair_level = convert_options.repair_level;
                read_options.limits = convert_options.limits;
                read_options.cancel = convert_options.cancel;
                read_options.cancel_context = convert_options.cancel_context;
                read_options.view_hints =
                    QW_VIEW_MASK(QW_VIEW_FIXED) | QW_VIEW_MASK(QW_VIEW_FLOW);
                status = qw_read(&source.source, &read_options, &document,
                                 report);
                if (status == QW_STATUS_OK) {
                    qw_write_options_init(&write_options);
                    write_options.view = convert_options.view;
                    write_options.overwrite = convert_options.overwrite;
                    write_options.profile = convert_options.profile;
                    write_options.limits = convert_options.limits;
                    write_options.cancel = convert_options.cancel;
                    write_options.cancel_context =
                        convert_options.cancel_context;
                    status = qw_write(document, options->target,
                                      &write_options, &sink, report);
                }
                qw_document_free(document);
                qw_cli_close_source(&source);
                status = qw_cli_finish_sink(&sink, status);
            }
        }
    }
    exit_code = qw_cli_status_to_exit(status);
    if (status != QW_STATUS_OK) {
        qw_cli_report_error(report, "convert failed");
    }
    qw_cli_report_notes(report);
    if (options->mode_json) {
        qw_cli_print_report_json(report, status);
    }
    qw_report_destroy(report);
    return exit_code;
}

QW_CLI_LOCAL int qw_cli_run_write(const QwCliOptions *options) {
    QwWriteOptions write_options;
    QwDocument *document = NULL;
    QwSink sink;
    QwReport *report = qw_report_create();
    QwError error;
    int status;
    int exit_code;

    if (!qw_cli_validate_profile(options, options->target)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    qw_error_clear(&error);
    qw_write_options_init(&write_options);
    write_options.overwrite = options->overwrite;
    write_options.profile = options->profile;
    if (options->view_text != NULL &&
        !qw_cli_parse_view(options->view_text, &write_options.view)) {
        fprintf(stderr, "error: unknown view '%s'\n", options->view_text);
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (!qw_cli_apply_limits(options, &write_options.limits)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }

    status = qw_cli_load_document(options->input, &document);
    if (status != QW_STATUS_OK) {
        qw_report_destroy(report);
        return qw_cli_status_to_exit(status);
    }
    if (qw_cli_open_sink(options->output, options->overwrite, &sink, &error) !=
        QW_STATUS_OK) {
        qw_report_set_error(report, &error);
        qw_cli_report_error(report, "cannot open the output");
        qw_document_free(document);
        qw_report_destroy(report);
        return qw_cli_status_to_exit(QW_STATUS_ERR_IO);
    }
    status = qw_write(document, options->target, &write_options, &sink, report);
    status = qw_cli_finish_sink(&sink, status);
    exit_code = qw_cli_status_to_exit(status);
    if (status != QW_STATUS_OK) {
        qw_cli_report_error(report, "write failed");
    }
    qw_cli_report_notes(report);
    if (options->mode_json) {
        qw_cli_print_report_json(report, status);
    }
    qw_report_destroy(report);
    qw_document_free(document);
    return exit_code;
}

#if QUIREWISE_WITH_PDF
QW_CLI_LOCAL int qw_cli_run_merge(const QwCliOptions *options) {
    QwReport *report = qw_report_create();
    QwPdfComposeOptions compose;
    QwSink sink;
    QwError error;
    int status;
    int exit_code;

    qw_error_clear(&error);
    qw_pdf_compose_options_init(&compose);
    if (!qw_cli_apply_limits(options, &compose.limits)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (qw_cli_open_sink(options->output, options->overwrite, &sink, &error) !=
        QW_STATUS_OK) {
        qw_report_set_error(report, &error);
        qw_cli_report_error(report, "cannot open the output");
        qw_report_destroy(report);
        return qw_cli_status_to_exit(QW_STATUS_ERR_IO);
    }
    status = qw_pdf_merge(options->inputs, options->input_count, &compose,
                          &sink, report);
    status = qw_cli_finish_sink(&sink, status);
    exit_code = qw_cli_status_to_exit(status);
    if (status != QW_STATUS_OK) {
        qw_cli_report_error(report, "merge failed");
    }
    qw_cli_report_notes(report);
    if (options->mode_json) {
        qw_cli_print_report_json(report, status);
    }
    qw_report_destroy(report);
    return exit_code;
}

QW_CLI_LOCAL int qw_cli_run_split(const QwCliOptions *options) {
    QwReport *report = qw_report_create();
    QwPdfComposeOptions compose;
    QwSink sink;
    QwError error;
    size_t first_page = 0u;
    size_t last_page = 0u;
    int status;
    int exit_code;

    qw_error_clear(&error);
    qw_pdf_compose_options_init(&compose);
    if (options->pages_text != NULL) {
        size_t zero_first = 0u;
        size_t zero_last = 0u;
        if (!qw_cli_parse_pages(options->pages_text, &zero_first, &zero_last)) {
            fprintf(stderr, "error: invalid page range '%s'\n",
                    options->pages_text);
            qw_report_destroy(report);
            return QW_EXIT_USAGE;
        }
        /* qw_cli_parse_pages yields 0-based values; the PDF compose API takes
         * 1-based pages and "last == 0" for "through the final page". */
        first_page = zero_first + 1u;
        last_page = zero_last == (size_t)-1 ? 0u : zero_last + 1u;
    }
    if (!qw_cli_apply_limits(options, &compose.limits)) {
        qw_report_destroy(report);
        return QW_EXIT_USAGE;
    }
    if (qw_cli_open_sink(options->output, options->overwrite, &sink, &error) !=
        QW_STATUS_OK) {
        qw_report_set_error(report, &error);
        qw_cli_report_error(report, "cannot open the output");
        qw_report_destroy(report);
        return qw_cli_status_to_exit(QW_STATUS_ERR_IO);
    }
    status = qw_pdf_split(options->input, first_page, last_page, &compose, &sink,
                          report);
    status = qw_cli_finish_sink(&sink, status);
    exit_code = qw_cli_status_to_exit(status);
    if (status != QW_STATUS_OK) {
        qw_cli_report_error(report, "split failed");
    }
    qw_cli_report_notes(report);
    if (options->mode_json) {
        qw_cli_print_report_json(report, status);
    }
    qw_report_destroy(report);
    return exit_code;
}
#endif

/* ------------------------------------------------------------ discovery -- */

QW_CLI_LOCAL int qw_cli_capabilities(void) {
    QwBuffer json;
    QwError error;
    int status;
    qw_error_clear(&error);
    qw_buffer_init(&json);
    status = qw_registry_describe_json(&json, &error);
    if (status == QW_STATUS_OK) {
        fwrite(json.data, 1, json.size, stdout);
        fflush(stdout);
    }
    qw_buffer_free(&json);
    return qw_cli_status_to_exit(status);
}

QW_CLI_LOCAL int qw_cli_list_providers(void) {
    size_t i;
    size_t count = qw_registry_provider_count();
    for (i = 0; i < count; i++) {
        const QwProvider *provider = qw_registry_provider(i);
        printf("%s\t%s\tread=%s/%s\twrite=%s/%s\n", provider->id,
               provider->version ? provider->version : "",
               qw_tier_name(provider->read.tier),
               qw_quality_name(provider->read.quality),
               qw_tier_name(provider->write.tier),
               qw_quality_name(provider->write.quality));
    }
    return QW_EXIT_OK;
}
