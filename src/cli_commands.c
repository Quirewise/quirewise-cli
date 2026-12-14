/* Quirewise CLI command execution: read/convert/write/merge/split and the
 * provider capability/listing verbs. Option parsing and diagnostics stay in
 * main.c. */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "quirewise/core/core.h"
#if QUIREWISE_WITH_PDF
#include "quirewise/pdf/pdf.h"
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

QW_CLI_LOCAL int qw_cli_run_convert(const QwCliOptions *options) {
    QwConvertOptions convert_options;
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
            status = qw_convert(&source.source, options->target,
                                &convert_options, &sink, report);
            qw_cli_close_source(&source);
            status = qw_cli_finish_sink(&sink, status);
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
