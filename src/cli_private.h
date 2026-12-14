#ifndef QW_CLI_PRIVATE_H
#define QW_CLI_PRIVATE_H

/* CLI option/source state and the cross-unit command/helper entry points. This
 * is an executable-internal header, not an installed API. */

#include <stddef.h>

#include "quirewise/core/core.h"

#if defined(__GNUC__) && !defined(_WIN32)
#define QW_CLI_LOCAL __attribute__((visibility("hidden")))
#else
#define QW_CLI_LOCAL
#endif

/* Exit codes are part of the CLI contract (docs/plan/v0.4/CLI_SURFACE.md §4). */
enum {
    QW_EXIT_OK = 0,
    QW_EXIT_USAGE = 2,
    QW_EXIT_UNSUPPORTED = 3,
    QW_EXIT_FORMAT = 4,
    QW_EXIT_IO = 5,
    QW_EXIT_RESOURCE = 6,
    QW_EXIT_INTERNAL = 7,
    QW_EXIT_CANCELLED = 8,
    QW_EXIT_SECURITY = 9
};

typedef struct QwCliOptions {
    const char *input;
    const char **inputs; /* positional inputs in order (merge uses all) */
    size_t input_count;
    const char *output;
    const char *target;
    const char *format_hint;
    const char *password;
    const char *view_text;
    const char *repair_text;
    const char *pages_text;
    const char *limits_text;
    const char *profile;
    char format_buffer[32];
    int overwrite;
    int mode_json;
    int mode_text;
    int mode_metadata;
    int no_glyph_images;
    int has_output;
    int has_target;
    int has_format;
    int has_view;
    int has_repair;
    int has_pages;
    int has_profile;
    unsigned seen;
} QwCliOptions;

typedef struct QwCliSource {
    QwSource source;
    void *buffer;
} QwCliSource;

QW_CLI_LOCAL int qw_cli_status_to_exit(int status);
QW_CLI_LOCAL void qw_cli_report_error(const QwReport *report, const char *fallback);
QW_CLI_LOCAL void qw_cli_report_notes(const QwReport *report);
QW_CLI_LOCAL void qw_cli_print_report_json(const QwReport *report, int status);
QW_CLI_LOCAL int qw_cli_parse_view(const char *text, int *view);
QW_CLI_LOCAL int qw_cli_parse_repair(const char *text, int *level);
QW_CLI_LOCAL int qw_cli_parse_pages(const char *text, size_t *first, size_t *last);
QW_CLI_LOCAL int qw_cli_validate_profile(const QwCliOptions *options, const char *target);
QW_CLI_LOCAL int qw_cli_open_sink(const char *path, int overwrite, QwSink *sink, QwError *error);
QW_CLI_LOCAL int qw_cli_finish_sink(QwSink *sink, int status);
QW_CLI_LOCAL int qw_cli_open_source(const char *path, QwCliSource *out, QwError *error);
QW_CLI_LOCAL void qw_cli_close_source(QwCliSource *source);
QW_CLI_LOCAL int qw_cli_emit_metadata(const QwDocument *document, QwSink *sink);
QW_CLI_LOCAL int qw_cli_apply_limits(const QwCliOptions *options, QwLimits *limits);
QW_CLI_LOCAL int qw_cli_run_read(const QwCliOptions *options);
QW_CLI_LOCAL int qw_cli_run_convert(const QwCliOptions *options);
QW_CLI_LOCAL int qw_cli_run_write(const QwCliOptions *options);
QW_CLI_LOCAL int qw_cli_run_merge(const QwCliOptions *options);
QW_CLI_LOCAL int qw_cli_run_split(const QwCliOptions *options);
QW_CLI_LOCAL int qw_cli_capabilities(void);
QW_CLI_LOCAL int qw_cli_list_providers(void);

#endif /* QW_CLI_PRIVATE_H */
