/*
 * Quirewise v0.4 command line: exactly three verbs.
 *
 *   quirewise read    INPUT  [--json|--text|--metadata] [-o OUT]
 *   quirewise write   IR_JSON --to TARGET -o OUT
 *   quirewise convert INPUT   --to TARGET -o OUT
 *
 * There is no --check verb: validation is an internal conformance gate. Repair
 * is a read mode, not a verb. --profile carries optional writer profiles such as
 * pdf/a-2b and is never part of the T1 certification gate.
 *
 * See docs/plan/v0.4/CLI_SURFACE.md for the normative surface.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "quirewise/core/core.h"
#include "quirewise/txt/txt.h"
#if QUIREWISE_WITH_PDF
#include "quirewise/pdf/pdf.h"
#endif
#if QUIREWISE_WITH_OFFICE
#include "quirewise/office/office.h"
#endif
#if QUIREWISE_WITH_EBOOK
#include "quirewise/ebook/ebook.h"
#endif
#if QUIREWISE_WITH_IMAGE
#include "quirewise/image/image.h"
#endif
#if QUIREWISE_WITH_SUBTITLE
#include "quirewise/subtitle/subtitle.h"
#endif
#if QUIREWISE_WITH_DATA
#include "quirewise/data/data.h"
#endif
#if QUIREWISE_WITH_TEXT
#include "quirewise/text/text.h"
#endif
#if QUIREWISE_WITH_COMIC
#include "quirewise/comic/comic.h"
#endif
#if QUIREWISE_WITH_ARCHIVE
#include "quirewise/archive/archive.h"
#endif
#if QUIREWISE_WITH_PAGE
#include "quirewise/page/page.h"
#endif
#if QUIREWISE_WITH_PDG
#include "quirewise/pdg/provider.h"
#endif
#if QUIREWISE_WITH_VECTOR
#include "quirewise/vector/vector.h"
#endif
#if QUIREWISE_WITH_AUDIO
#include "quirewise/audio/audio.h"
#endif
#if QUIREWISE_WITH_SPREADSHEET
#include "quirewise/spreadsheet/spreadsheet.h"
#endif
#if QUIREWISE_WITH_EBOOK_EXTRAS
#include "quirewise/ebook_extras/ebook_extras.h"
#endif
#if QUIREWISE_WITH_OFFICE_EXTRAS
#include "quirewise/office_extras/office_extras.h"
#endif
#if QUIREWISE_WITH_XPS
#include "quirewise/xps/xps.h"
#endif

#if defined(_WIN32)
#  define WIN32_LEAN_AND_MEAN
#  include <windows.h>
#  include <shellapi.h>
#  include <fcntl.h>
#  include <io.h>
#endif

#define QW_CLI_NAME "quirewise"
#ifndef QW_CLI_VERSION
#  define QW_CLI_VERSION "0.9.0"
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

static int g_quiet;

/* ------------------------------------------------------------- helpers --- */

static void qw_cli_usage(FILE *out) {
    fprintf(out,
            QW_CLI_NAME " " QW_CLI_VERSION " - contract-first document I/O\n"
            "\n"
            "Usage:\n"
            "  " QW_CLI_NAME " read    INPUT [options]\n"
            "  " QW_CLI_NAME " write   IR_JSON --to TARGET -o OUT [options]\n"
            "  " QW_CLI_NAME " convert INPUT --to TARGET -o OUT [options]\n"
            "  " QW_CLI_NAME " merge   INPUT INPUT [...] -o OUT [options]\n"
            "  " QW_CLI_NAME " split   INPUT --pages A-B -o OUT [options]\n"
            "  " QW_CLI_NAME " --capabilities\n"
            "  " QW_CLI_NAME " --list-providers\n"
            "  " QW_CLI_NAME " --version\n"
            "\n"
            "read options:\n"
            "  -o, --out, --output FILE  write output to FILE (default stdout)\n"
            "      --json                emit the IR v1 JSON document (default)\n"
            "      --text                emit plain text (uses the txt writer)\n"
            "      --no-glyph-images     omit rasterised glyph fallback images\n"
            "      --metadata            emit document metadata as JSON\n"
            "      --format FMT          format hint used when magic cannot decide\n"
            "      --repair R1|R2|R3     repair mode of the read path\n"
            "      --pages A-B|A-        page range, 1-based and inclusive\n"
            "      --limits K=V,...      bytes,pages,blocks,depth,inflate,memory\n"
            "      --overwrite           replace the output file\n"
            "\n"
            "write/convert options:\n"
            "      --to TARGET           canonical target format id (e.g. txt)\n"
            "  -o, --out, --output FILE  output file ('-' for stdout)\n"
            "      --view VIEW           flow|fixed|presentation|sheet\n"
            "      --overwrite           replace the output file\n"
            "      --profile NAME        optional writer profile, e.g. pdf/a-2b\n"
            "      --json                emit the operation report as JSON\n"
            "\n"
            "merge/split options (object-level PDF composition):\n"
            "  -o, --out, --output FILE  output PDF ('-' for stdout)\n"
            "      --pages A-B           split: page range, 1-based inclusive\n"
            "      --overwrite           replace the output file\n"
            "      --limits K=V,...      bytes,pages,blocks,depth,inflate,memory\n"
            "      --json                emit the operation report as JSON\n"
            "\n"
            "INPUT may be '-' to read from stdin.\n"
            "\n"
            "Exit codes: 0 ok, 2 usage, 3 unsupported, 4 format, 5 io,\n"
            "            6 resource, 7 internal, 8 cancelled, 9 security.\n");
}

static int qw_cli_status_to_exit(int status) {
    QwErrorCategory category = qw_status_category((QwStatus)status);
    switch (category) {
    case QW_CATEGORY_NONE:
        return QW_EXIT_OK;
    case QW_CATEGORY_INPUT:
        return QW_EXIT_USAGE;
    case QW_CATEGORY_FORMAT:
        return QW_EXIT_FORMAT;
    case QW_CATEGORY_UNSUPPORTED:
        return QW_EXIT_UNSUPPORTED;
    case QW_CATEGORY_RESOURCE:
        return (QwStatus)status == QW_STATUS_ERR_CANCELLED ? QW_EXIT_CANCELLED
                                                           : QW_EXIT_RESOURCE;
    case QW_CATEGORY_IO:
        return QW_EXIT_IO;
    case QW_CATEGORY_SECURITY:
        return QW_EXIT_SECURITY;
    case QW_CATEGORY_INTERNAL:
    default:
        return QW_EXIT_INTERNAL;
    }
}

static void qw_cli_report_error(const QwReport *report, const char *fallback) {
    const QwError *error = qw_report_error(report);
    if (error != NULL && error->status != QW_STATUS_OK) {
        fprintf(stderr, "error: %s: %s\n",
                error->code[0] != '\0' ? error->code : "unknown",
                error->message[0] != '\0' ? error->message : fallback);
        if (error->location[0] != '\0') {
            fprintf(stderr, "  location: %s\n", error->location);
        }
        if (error->remediation[0] != '\0') {
            fprintf(stderr, "  remediation: %s\n", error->remediation);
        }
        return;
    }
    fprintf(stderr, "error: unknown: %s\n", fallback);
}

static void qw_cli_report_notes(const QwReport *report) {
    size_t i;
    size_t count;
    if (g_quiet || report == NULL) {
        return;
    }
    count = qw_report_warning_count(report);
    for (i = 0; i < count; i++) {
        const QwWarning *warning = qw_report_warning(report, i);
        fprintf(stderr, "warning: %s: %s\n",
                warning->code != NULL ? warning->code : "unknown",
                warning->message != NULL ? warning->message : "");
    }
    count = qw_report_loss_count(report);
    for (i = 0; i < count; i++) {
        const QwLoss *loss = qw_report_loss(report, i);
        fprintf(stderr, "loss: %s/%s: %s\n", qw_feature_name(loss->feature),
                qw_loss_severity_name(loss->severity),
                loss->detail != NULL ? loss->detail : "");
    }
    count = qw_report_repair_action_count(report);
    for (i = 0; i < count; i++) {
        const QwRepairAction *action = qw_report_repair_action(report, i);
        fprintf(stderr, "repair: %s %s: %s: %s\n",
                qw_repair_level_name(action->level),
                qw_damage_name(action->damage),
                action->code != NULL ? action->code : "unknown",
                action->detail != NULL ? action->detail : "");
    }
}

/* ------------------------------------------------------------- JSON ------ */

static void qw_cli_json_escape(QwBuffer *out, const char *text) {
    const unsigned char *p;
    if (text == NULL) {
        qw_buffer_append_cstr(out, "null");
        return;
    }
    qw_buffer_append_byte(out, '"');
    for (p = (const unsigned char *)text; *p != '\0'; p++) {
        switch (*p) {
        case '"':
            qw_buffer_append_cstr(out, "\\\"");
            break;
        case '\\':
            qw_buffer_append_cstr(out, "\\\\");
            break;
        case '\n':
            qw_buffer_append_cstr(out, "\\n");
            break;
        case '\r':
            qw_buffer_append_cstr(out, "\\r");
            break;
        case '\t':
            qw_buffer_append_cstr(out, "\\t");
            break;
        default:
            if (*p < 0x20u) {
                qw_buffer_appendf(out, "\\u%04x", (unsigned)*p);
            } else {
                qw_buffer_append_byte(out, *p);
            }
            break;
        }
    }
    qw_buffer_append_byte(out, '"');
}

static void qw_cli_report_json(const QwReport *report, int status,
                               QwBuffer *out) {
    size_t i;
    size_t count;
    QwMetrics metrics;

    qw_report_get_metrics(report, &metrics);
    qw_buffer_appendf(out, "{\n  \"status\": %d,\n  \"status_name\": \"%s\",\n",
                      status, qw_status_name((QwStatus)status));
    qw_buffer_append_cstr(out, "  \"error\": ");
    if (report != NULL && qw_report_failed(report)) {
        const QwError *error = qw_report_error(report);
        qw_buffer_append_cstr(out, "{\"code\": ");
        qw_cli_json_escape(out, error->code);
        qw_buffer_append_cstr(out, ", \"category\": ");
        qw_cli_json_escape(out, qw_category_name(error->category));
        qw_buffer_append_cstr(out, ", \"message\": ");
        qw_cli_json_escape(out, error->message);
        qw_buffer_append_cstr(out, ", \"location\": ");
        qw_cli_json_escape(out,
                           error->location[0] != '\0' ? error->location : NULL);
        qw_buffer_append_cstr(out, ", \"recoverable\": ");
        qw_buffer_append_cstr(out, error->recoverable ? "true" : "false");
        qw_buffer_append_cstr(out, ", \"partial\": ");
        qw_buffer_append_cstr(out, error->partial ? "true" : "false");
        qw_buffer_append_byte(out, '}');
    } else {
        qw_buffer_append_cstr(out, "null");
    }

    qw_buffer_append_cstr(out, ",\n  \"warnings\": [");
    count = qw_report_warning_count(report);
    for (i = 0; i < count; i++) {
        const QwWarning *warning = qw_report_warning(report, i);
        if (i > 0) {
            qw_buffer_append_byte(out, ',');
        }
        qw_buffer_append_cstr(out, "{\"code\": ");
        qw_cli_json_escape(out, warning->code);
        qw_buffer_append_cstr(out, ", \"message\": ");
        qw_cli_json_escape(out, warning->message);
        qw_buffer_append_cstr(out, ", \"location\": ");
        qw_cli_json_escape(out, warning->location);
        qw_buffer_append_byte(out, '}');
    }
    qw_buffer_append_cstr(out, "],\n  \"losses\": [");
    count = qw_report_loss_count(report);
    for (i = 0; i < count; i++) {
        const QwLoss *loss = qw_report_loss(report, i);
        if (i > 0) {
            qw_buffer_append_byte(out, ',');
        }
        qw_buffer_append_cstr(out, "{\"feature\": ");
        qw_cli_json_escape(out, qw_feature_name(loss->feature));
        qw_buffer_append_cstr(out, ", \"severity\": ");
        qw_cli_json_escape(out, qw_loss_severity_name(loss->severity));
        qw_buffer_append_cstr(out, ", \"detail\": ");
        qw_cli_json_escape(out, loss->detail);
        qw_buffer_append_byte(out, '}');
    }
    qw_buffer_append_cstr(out, "],\n  \"repair_actions\": [");
    count = qw_report_repair_action_count(report);
    for (i = 0; i < count; i++) {
        const QwRepairAction *action = qw_report_repair_action(report, i);
        if (i > 0) {
            qw_buffer_append_byte(out, ',');
        }
        qw_buffer_append_cstr(out, "{\"level\": ");
        qw_cli_json_escape(out, qw_repair_level_name(action->level));
        qw_buffer_append_cstr(out, ", \"damage\": ");
        qw_cli_json_escape(out, qw_damage_name(action->damage));
        qw_buffer_append_cstr(out, ", \"code\": ");
        qw_cli_json_escape(out, action->code);
        qw_buffer_append_cstr(out, ", \"detail\": ");
        qw_cli_json_escape(out, action->detail);
        qw_buffer_append_byte(out, '}');
    }
    qw_buffer_appendf(out,
                      "],\n  \"metrics\": {\"bytes_read\": %llu, "
                      "\"bytes_written\": %llu, \"pages\": %llu, "
                      "\"blocks\": %llu, \"runs\": %llu, \"peak_memory\": %llu}\n"
                      "}\n",
                      (unsigned long long)metrics.bytes_read,
                      (unsigned long long)metrics.bytes_written,
                      (unsigned long long)metrics.pages,
                      (unsigned long long)metrics.blocks,
                      (unsigned long long)metrics.runs,
                      (unsigned long long)metrics.peak_memory);
}

static void qw_cli_print_report_json(const QwReport *report, int status) {
    QwBuffer buffer;
    qw_buffer_init(&buffer);
    qw_cli_report_json(report, status, &buffer);
    fwrite(buffer.data, 1, buffer.size, stdout);
    fflush(stdout);
    qw_buffer_free(&buffer);
}

/* ------------------------------------------------------------- options --- */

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

enum {
    QW_SEEN_OUTPUT = 1u << 0,
    QW_SEEN_TARGET = 1u << 1,
    QW_SEEN_FORMAT = 1u << 2,
    QW_SEEN_VIEW = 1u << 3,
    QW_SEEN_REPAIR = 1u << 4,
    QW_SEEN_PAGES = 1u << 5,
    QW_SEEN_LIMITS = 1u << 6,
    QW_SEEN_PROFILE = 1u << 7,
    QW_SEEN_PASSWORD = 1u << 8
};

static int qw_cli_parse_view(const char *text, int *view) {
    if (strcmp(text, "flow") == 0) {
        *view = QW_VIEW_FLOW;
    } else if (strcmp(text, "fixed") == 0) {
        *view = QW_VIEW_FIXED;
    } else if (strcmp(text, "presentation") == 0) {
        *view = QW_VIEW_PRESENTATION;
    } else if (strcmp(text, "sheet") == 0) {
        *view = QW_VIEW_SHEET;
    } else {
        return 0;
    }
    return 1;
}

static int qw_cli_parse_repair(const char *text, int *level) {
    if (strcmp(text, "none") == 0) {
        *level = QW_REPAIR_NONE;
    } else if (strcmp(text, "R1") == 0 || strcmp(text, "r1") == 0) {
        *level = QW_REPAIR_R1;
    } else if (strcmp(text, "R2") == 0 || strcmp(text, "r2") == 0) {
        *level = QW_REPAIR_R2;
    } else if (strcmp(text, "R3") == 0 || strcmp(text, "r3") == 0) {
        *level = QW_REPAIR_R3;
    } else {
        return 0;
    }
    return 1;
}

/* `A-B` or `A-` with 1-based page numbers; stored 0-based and inclusive. */
static int qw_cli_parse_pages(const char *text, size_t *first, size_t *last) {
    const char *dash = strchr(text, '-');
    char buffer[64];
    unsigned long long start = 0;
    unsigned long long end = 0;
    size_t length;

    if (dash == NULL || dash == text) {
        return 0;
    }
    length = (size_t)(dash - text);
    if (length == 0 || length >= sizeof(buffer)) {
        return 0;
    }
    memcpy(buffer, text, length);
    buffer[length] = '\0';
    if (sscanf(buffer, "%llu", &start) != 1 || start == 0) {
        return 0;
    }
    *first = (size_t)(start - 1u);
    if (dash[1] == '\0') {
        *last = (size_t)-1;
        return 1;
    }
    if (sscanf(dash + 1, "%llu", &end) != 1 || end == 0) {
        return 0;
    }
    if (end < start) {
        return 0;
    }
    *last = (size_t)(end - 1u);
    return 1;
}

static int qw_cli_parse_limits(const char *text, QwLimits *limits) {
    const char *cursor = text;
    while (*cursor != '\0') {
        const char *comma = strchr(cursor, ',');
        size_t length = comma != NULL ? (size_t)(comma - cursor) : strlen(cursor);
        char token[96];
        char *equals;
        unsigned long long value;
        if (length == 0 || length >= sizeof(token)) {
            return 0;
        }
        memcpy(token, cursor, length);
        token[length] = '\0';
        equals = strchr(token, '=');
        if (equals == NULL) {
            return 0;
        }
        *equals = '\0';
        value = strtoull(equals + 1, NULL, 10);
        if (strcmp(token, "max_bytes") == 0 || strcmp(token, "bytes") == 0) {
            limits->max_bytes = value;
        } else if (strcmp(token, "max_pages") == 0 ||
                   strcmp(token, "pages") == 0) {
            limits->max_pages = value;
        } else if (strcmp(token, "max_blocks") == 0 ||
                   strcmp(token, "blocks") == 0) {
            limits->max_blocks = value;
        } else if (strcmp(token, "max_depth") == 0 ||
                   strcmp(token, "depth") == 0) {
            limits->max_depth = value;
        } else if (strcmp(token, "max_inflate_ratio") == 0 ||
                   strcmp(token, "inflate") == 0) {
            limits->max_inflate_ratio = value;
        } else if (strcmp(token, "max_memory") == 0 ||
                   strcmp(token, "memory") == 0) {
            limits->max_memory = value;
        } else {
            return 0;
        }
        if (comma == NULL) {
            break;
        }
        cursor = comma + 1;
    }
    return 1;
}

static int qw_cli_mark_seen(QwCliOptions *options, unsigned flag,
                            const char *name) {
    if ((options->seen & flag) != 0) {
        fprintf(stderr, "error: option %s was given more than once\n", name);
        return 0;
    }
    options->seen |= flag;
    return 1;
}

static int qw_cli_parse_options(int argc, char **argv, QwCliOptions *options) {
    int i;
    for (i = 0; i < argc; i++) {
        const char *argument = argv[i];
        const char *value = NULL;
        char name[64];
        const char *equals = strchr(argument, '=');

        if (argument[0] != '-' || strcmp(argument, "-") == 0) {
            const char **grown = (const char **)realloc(
                (void *)options->inputs,
                (options->input_count + 1u) * sizeof(const char *));
            if (grown == NULL) {
                fprintf(stderr, "error: cannot record the input list\n");
                return 0;
            }
            options->inputs = grown;
            options->inputs[options->input_count++] = argument;
            if (options->input == NULL) {
                options->input = argument;
            }
            continue;
        }
        if (equals != NULL) {
            size_t length = (size_t)(equals - argument);
            if (length >= sizeof(name)) {
                return 0;
            }
            memcpy(name, argument, length);
            name[length] = '\0';
            value = equals + 1;
        } else {
            if (strlen(argument) >= sizeof(name)) {
                return 0;
            }
            strcpy(name, argument);
        }

#define QW_NEED_VALUE()                                                        \
    do {                                                                       \
        if (value == NULL) {                                                   \
            if (i + 1 >= argc) {                                               \
                fprintf(stderr, "error: %s needs a value\n", name);            \
                return 0;                                                      \
            }                                                                  \
            value = argv[++i];                                                 \
        }                                                                      \
    } while (0)

        if (strcmp(name, "--json") == 0) {
            options->mode_json = 1;
        } else if (strcmp(name, "--text") == 0) {
            options->mode_text = 1;
        } else if (strcmp(name, "--no-glyph-images") == 0) {
            options->no_glyph_images = 1;
        } else if (strcmp(name, "--metadata") == 0) {
            options->mode_metadata = 1;
        } else if (strcmp(name, "--overwrite") == 0) {
            options->overwrite = 1;
        } else if (strcmp(name, "--quiet") == 0) {
            g_quiet = 1;
        } else if (strcmp(name, "--check") == 0) {
            fprintf(stderr,
                    "error: --check was removed; use \"read\" (optionally with "
                    "--json/--metadata) for read-only validation\n");
            return 0;
        } else if (strcmp(name, "--pdfa") == 0) {
            char replacement[96];
            QW_NEED_VALUE();
            snprintf(replacement, sizeof(replacement),
                     "error: --pdfa is replaced by --profile pdf/a-%s\n",
                     value);
            fputs(replacement, stderr);
            return 0;
        } else if (strcmp(name, "-o") == 0 || strcmp(name, "--out") == 0 ||
                   strcmp(name, "--output") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_OUTPUT, "--out")) {
                return 0;
            }
            options->output = value;
            options->has_output = 1;
        } else if (strcmp(name, "--to") == 0 ||
                   strcmp(name, "--target") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_TARGET, "--to")) {
                return 0;
            }
            options->target = value;
            options->has_target = 1;
        } else if (strcmp(name, "--format") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_FORMAT, "--format")) {
                return 0;
            }
            options->format_hint = value;
            options->has_format = 1;
        } else if (strcmp(name, "--password") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_PASSWORD, "--password")) {
                return 0;
            }
            options->password = value;
        } else if (strcmp(name, "--view") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_VIEW, "--view")) {
                return 0;
            }
            options->view_text = value;
            options->has_view = 1;
        } else if (strcmp(name, "--repair") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_REPAIR, "--repair")) {
                return 0;
            }
            options->repair_text = value;
            options->has_repair = 1;
        } else if (strcmp(name, "--pages") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_PAGES, "--pages")) {
                return 0;
            }
            options->pages_text = value;
            options->has_pages = 1;
        } else if (strcmp(name, "--limits") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_LIMITS, "--limits")) {
                return 0;
            }
            options->limits_text = value;
        } else if (strcmp(name, "--profile") == 0) {
            QW_NEED_VALUE();
            if (!qw_cli_mark_seen(options, QW_SEEN_PROFILE, "--profile")) {
                return 0;
            }
            options->profile = value;
            options->has_profile = 1;
        } else if (strcmp(name, "--") == 0) {
            for (i = i + 1; i < argc; i++) {
                if (options->input != NULL) {
                    fprintf(stderr, "error: unexpected argument '%s'\n", argv[i]);
                    return 0;
                }
                options->input = argv[i];
            }
        } else {
            fprintf(stderr, "error: unknown option '%s'\n", name);
            return 0;
        }
#undef QW_NEED_VALUE
    }
    return 1;
}

static int qw_cli_validate_profile(const QwCliOptions *options,
                                   const char *target) {
    if (!options->has_profile) {
        return 1;
    }
    if (strcmp(options->profile, "pdf/a-1b") != 0 &&
        strcmp(options->profile, "pdf/a-2b") != 0 &&
        strcmp(options->profile, "pdf/a-3b") != 0) {
        fprintf(stderr, "error: unknown profile '%s' (supported: pdf/a-1b, pdf/a-2b, pdf/a-3b)\n",
                options->profile);
        return 0;
    }
    if (target == NULL || strcmp(target, "pdf") != 0) {
        fprintf(stderr, "error: profile '%s' is only valid for the pdf target\n",
                options->profile);
        return 0;
    }
    return 1;
}

/* ---------------------------------------------------------------- sinks -- */

typedef struct QwCliStdoutSink {
    FILE *file;
} QwCliStdoutSink;

static int qw_cli_stdout_write(void *context, const void *data, size_t size) {
    QwCliStdoutSink *sink = (QwCliStdoutSink *)context;
    if (size > 0 && fwrite(data, 1, size, sink->file) != size) {
        return QW_STATUS_ERR_IO;
    }
    return QW_STATUS_OK;
}

static int qw_cli_stdout_flush(void *context) {
    QwCliStdoutSink *sink = (QwCliStdoutSink *)context;
    return fflush(sink->file) == 0 ? QW_STATUS_OK : QW_STATUS_ERR_IO;
}

static int qw_cli_stdout_close(void *context) {
    free(context);
    return QW_STATUS_OK;
}

static int qw_cli_open_sink(const char *path, int overwrite, QwSink *sink,
                            QwError *error) {
    if (path == NULL || strcmp(path, "-") == 0) {
        QwCliStdoutSink *context =
            (QwCliStdoutSink *)calloc(1, sizeof(QwCliStdoutSink));
        if (context == NULL) {
            return QW_STATUS_ERR_OUT_OF_MEMORY;
        }
        context->file = stdout;
        sink->write = qw_cli_stdout_write;
        sink->flush = qw_cli_stdout_flush;
        sink->close = qw_cli_stdout_close;
        sink->ctx = context;
        sink->describe = NULL;
        sink->abort = qw_cli_stdout_close; /* release only; bytes cannot roll back */
        return QW_STATUS_OK;
    }
    return qw_sink_file(path, overwrite, sink, error);
}

/*
 * Commits the sink only when the operation succeeded. A failed read/convert/
 * write aborts the atomic file sink, so it leaves no zero-byte output and does
 * not replace an existing file (even with --overwrite).
 */
static int qw_cli_finish_sink(QwSink *sink, int status) {
    if (status != QW_STATUS_OK) {
        qw_sink_abort(sink);
        return status;
    }
    return qw_sink_close(sink) == QW_STATUS_OK ? QW_STATUS_OK
                                               : QW_STATUS_ERR_IO;
}

typedef struct QwCliSource {
    QwSource source;
    void *buffer;
} QwCliSource;

static int qw_cli_open_source(const char *path, QwCliSource *out,
                              QwError *error) {
    if (path == NULL) {
        return QW_STATUS_ERR_INVALID_ARGUMENT;
    }
    memset(out, 0, sizeof(*out));
    if (strcmp(path, "-") != 0) {
        return qw_source_file(path, &out->source, error);
    }
    {
        QwBuffer buffer;
        unsigned char chunk[8192];
        size_t got;
        int status;

        qw_buffer_init(&buffer);
        for (;;) {
            got = fread(chunk, 1, sizeof(chunk), stdin);
            if (got == 0) {
                break;
            }
            status = qw_buffer_append(&buffer, chunk, got);
            if (status != QW_STATUS_OK) {
                qw_buffer_free(&buffer);
                return status;
            }
        }
        if (ferror(stdin)) {
            qw_buffer_free(&buffer);
            qw_error_set(error, QW_STATUS_ERR_IO, "io/stdin_failed",
                         "cannot read from stdin");
            return QW_STATUS_ERR_IO;
        }
        status = qw_source_memory(buffer.data, buffer.size, &out->source);
        if (status != QW_STATUS_OK) {
            qw_buffer_free(&buffer);
            return status;
        }
        out->buffer = buffer.data;
    }
    return QW_STATUS_OK;
}

static void qw_cli_close_source(QwCliSource *source) {
    qw_source_close(&source->source);
    free(source->buffer);
    source->buffer = NULL;
}

/* ------------------------------------------------------------- metadata -- */

static int qw_cli_emit_metadata(const QwDocument *document, QwSink *sink) {
    const QwMetadata *metadata = qw_document_metadata(document);
    const QwSourceInfo *source = qw_document_source(document);
    QwBuffer buffer;
    int status;

    qw_buffer_init(&buffer);
    qw_buffer_appendf(&buffer, "{\n  \"schema_version\": \"%s\",\n  \"id\": ",
                      qw_document_schema_version(document));
    qw_cli_json_escape(&buffer, qw_document_id(document));
    qw_buffer_append_cstr(&buffer, ",\n  \"format\": ");
    qw_cli_json_escape(&buffer, source != NULL ? source->format : NULL);
    qw_buffer_appendf(&buffer, ",\n  \"size\": %llu,\n  \"title\": ",
                      (unsigned long long)(source != NULL ? source->size : 0));
    qw_cli_json_escape(&buffer, metadata->title);
    qw_buffer_append_cstr(&buffer, ",\n  \"author\": ");
    qw_cli_json_escape(&buffer, metadata->author);
    qw_buffer_append_cstr(&buffer, ",\n  \"language\": ");
    qw_cli_json_escape(&buffer, metadata->language);
    qw_buffer_appendf(&buffer, ",\n  \"page_count\": %llu\n}\n",
                      (unsigned long long)(metadata->has_page_count
                                               ? metadata->page_count
                                               : 0));
    status = qw_sink_write_all(sink, buffer.data, buffer.size);
    qw_buffer_free(&buffer);
    return status;
}

/* --------------------------------------------------------------- verbs --- */

static int qw_cli_apply_limits(const QwCliOptions *options, QwLimits *limits) {
    if (options->limits_text != NULL &&
        !qw_cli_parse_limits(options->limits_text, limits)) {
        fprintf(stderr, "error: invalid limits '%s'\n", options->limits_text);
        return 0;
    }
    return 1;
}

static int qw_cli_run_read(const QwCliOptions *options) {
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

static int qw_cli_run_convert(const QwCliOptions *options) {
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

static int qw_cli_run_write(const QwCliOptions *options) {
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
static int qw_cli_run_merge(const QwCliOptions *options) {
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

static int qw_cli_run_split(const QwCliOptions *options) {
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

static int qw_cli_capabilities(void) {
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

static int qw_cli_list_providers(void) {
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

/* ---------------------------------------------------------------- main -- */

static int qw_cli_validate_verb(const char *verb, const QwCliOptions *options) {
    if (strcmp(verb, "read") == 0) {
        if (options->input == NULL) {
            fprintf(stderr, "error: read needs an INPUT\n");
            return 0;
        }
        if (options->has_target || options->has_profile) {
            fprintf(stderr, "error: --to and --profile are not valid for read\n");
            return 0;
        }
        if (options->has_format && options->format_hint != NULL) {
            /* allowed */
        }
        if (options->mode_json && (options->mode_text || options->mode_metadata)) {
            fprintf(stderr,
                    "error: --json, --text and --metadata are exclusive\n");
            return 0;
        }
        return 1;
    }
    if (strcmp(verb, "write") == 0) {
        if (options->input == NULL) {
            fprintf(stderr, "error: write needs an IR JSON INPUT\n");
            return 0;
        }
        if (!options->has_target || options->target == NULL) {
            fprintf(stderr, "error: write needs --to TARGET\n");
            return 0;
        }
        if (!options->has_output || options->output == NULL) {
            fprintf(stderr, "error: write needs -o OUT\n");
            return 0;
        }
        if (options->has_repair || options->has_pages || options->has_format) {
            fprintf(stderr,
                    "error: --repair, --pages and --format are not valid for write\n");
            return 0;
        }
        if (options->mode_text || options->mode_metadata) {
            fprintf(stderr, "error: write accepts --json only\n");
            return 0;
        }
        if (options->output != NULL && strcmp(options->output, "-") == 0 &&
            options->mode_json) {
            fprintf(stderr,
                    "error: -o - and --json both need stdout; write the file "
                    "first or drop one of them\n");
            return 0;
        }
        return 1;
    }
    if (strcmp(verb, "convert") == 0) {
        if (options->input == NULL) {
            fprintf(stderr, "error: convert needs an INPUT\n");
            return 0;
        }
        if (!options->has_target || options->target == NULL) {
            fprintf(stderr, "error: convert needs --to TARGET\n");
            return 0;
        }
        if (!options->has_output || options->output == NULL) {
            fprintf(stderr, "error: convert needs -o OUT\n");
            return 0;
        }
        if (options->mode_text || options->mode_metadata) {
            fprintf(stderr, "error: convert accepts --json only\n");
            return 0;
        }
        if (options->output != NULL && strcmp(options->output, "-") == 0 &&
            options->mode_json) {
            fprintf(stderr,
                    "error: -o - and --json both need stdout; write the file "
                    "first or drop one of them\n");
            return 0;
        }
        return 1;
    }
    if (strcmp(verb, "merge") == 0) {
        if (options->input_count == 0) {
            fprintf(stderr, "error: merge needs at least one INPUT\n");
            return 0;
        }
        if (options->has_target &&
            (options->target == NULL || strcmp(options->target, "pdf") != 0)) {
            fprintf(stderr, "error: merge always writes PDF; drop --to\n");
            return 0;
        }
        if (options->has_profile) {
            fprintf(stderr,
                    "error: --profile is not supported by merge or split\n");
            return 0;
        }
        if (options->has_repair || options->has_pages || options->has_format ||
            options->has_view || options->mode_text || options->mode_metadata) {
            fprintf(stderr,
                    "error: merge accepts --limits, -o, --overwrite and --json "
                    "only\n");
            return 0;
        }
        if (options->output != NULL && strcmp(options->output, "-") == 0 &&
            options->mode_json) {
            fprintf(stderr,
                    "error: -o - and --json both need stdout; write the file "
                    "first or drop one of them\n");
            return 0;
        }
        return 1;
    }
    if (strcmp(verb, "split") == 0) {
        if (options->input_count != 1) {
            fprintf(stderr, "error: split needs exactly one INPUT\n");
            return 0;
        }
        if (options->has_target) {
            fprintf(stderr, "error: split always writes PDF; drop --to\n");
            return 0;
        }
        if (options->has_profile) {
            fprintf(stderr,
                    "error: --profile is not supported by merge or split\n");
            return 0;
        }
        if (options->has_repair || options->has_format || options->has_view ||
            options->mode_text || options->mode_metadata) {
            fprintf(stderr,
                    "error: split accepts --pages, --limits, -o, --overwrite "
                    "and --json only\n");
            return 0;
        }
        if (options->output != NULL && strcmp(options->output, "-") == 0 &&
            options->mode_json) {
            fprintf(stderr,
                    "error: -o - and --json both need stdout; write the file "
                    "first or drop one of them\n");
            return 0;
        }
        return 1;
    }
    fprintf(stderr, "error: unknown verb '%s'\n", verb);
    return 0;
}

static int qw_cli_main(int argc, char **argv) {
    QwError error;
    QwCliOptions options = {0};
    const char *verb;

    if (argc < 2) {
        qw_cli_usage(stderr);
        return QW_EXIT_USAGE;
    }
    qw_error_clear(&error);
    if (quirewise_txt_register_all(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the text providers\n");
        return QW_EXIT_INTERNAL;
    }
#if QUIREWISE_WITH_PDF
    if (quirewise_pdf_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the PDF provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_OFFICE
    if (quirewise_office_register_all(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the Office providers\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_EBOOK
    if (quirewise_ebook_register_all(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the ebook providers\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_IMAGE
    if (quirewise_image_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the image providers\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_SUBTITLE
    if (quirewise_subtitle_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the subtitle providers\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_DATA
    if (quirewise_data_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the data providers\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_TEXT
    if (quirewise_text_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the markup text provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_COMIC
    if (quirewise_comic_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the comic provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_ARCHIVE
    if (quirewise_archive_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the archive provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_PAGE
    if (quirewise_page_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the page provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_PDG
    if (quirewise_pdg_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the PDG/PDZ provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_VECTOR
    if (quirewise_vector_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the vector provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_AUDIO
    if (quirewise_audio_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the audio provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_SPREADSHEET
    if (quirewise_spreadsheet_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the spreadsheet provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_EBOOK_EXTRAS
    if (quirewise_ebook_extras_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the ebook extras provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_OFFICE_EXTRAS
    if (quirewise_office_extras_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the office extras provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
#if QUIREWISE_WITH_XPS
    if (quirewise_xps_register(&error) != QW_STATUS_OK) {
        fprintf(stderr, "error: cannot register the XPS provider\n");
        return QW_EXIT_INTERNAL;
    }
#endif
    if (strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0) {
        qw_cli_usage(stdout);
        return QW_EXIT_OK;
    }
    if (strcmp(argv[1], "--version") == 0) {
        printf("%s %s (core %s, ir schema %s)\n", QW_CLI_NAME, QW_CLI_VERSION,
               QW_CORE_VERSION_STRING, QW_IR_SCHEMA_VERSION);
        return QW_EXIT_OK;
    }
    if (strcmp(argv[1], "--capabilities") == 0 ||
        strcmp(argv[1], "--providers") == 0) {
        return qw_cli_capabilities();
    }
    if (strcmp(argv[1], "--list-providers") == 0) {
        return qw_cli_list_providers();
    }

    if (!qw_cli_parse_options(argc - 2, argv + 2, &options)) {
        free((void *)options.inputs);
        return QW_EXIT_USAGE;
    }
    /* The extension is only a hint: magic detection always wins when a provider
     * recognises the bytes. */
    if (options.format_hint == NULL && options.input != NULL &&
        strcmp(options.input, "-") != 0) {
        if (qw_registry_format_from_extension(options.input,
                                              options.format_buffer,
                                              sizeof(options.format_buffer)) ==
            QW_STATUS_OK) {
            options.format_hint = options.format_buffer;
        }
    }
    verb = argv[1];
    if (!qw_cli_validate_verb(verb, &options)) {
        free((void *)options.inputs);
        return QW_EXIT_USAGE;
    }
    {
        int code;
        if (strcmp(verb, "read") == 0) {
            code = qw_cli_run_read(&options);
        } else if (strcmp(verb, "convert") == 0) {
            code = qw_cli_run_convert(&options);
        } else if (strcmp(verb, "write") == 0) {
            code = qw_cli_run_write(&options);
        }
#if QUIREWISE_WITH_PDF
        else if (strcmp(verb, "merge") == 0) {
            code = qw_cli_run_merge(&options);
        } else if (strcmp(verb, "split") == 0) {
            code = qw_cli_run_split(&options);
        }
#endif
        else {
            code = QW_EXIT_USAGE;
        }
        free((void *)options.inputs);
        return code;
    }
}

#if defined(_WIN32)
int main(void) {
    int argc = 0;
    wchar_t **wide_argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    char **argv;
    int index;
    int exit_code;

    if (wide_argv == NULL) {
        return QW_EXIT_INTERNAL;
    }
    argv = (char **)calloc((size_t)argc + 1u, sizeof(char *));
    if (argv == NULL) {
        LocalFree(wide_argv);
        return QW_EXIT_INTERNAL;
    }
    for (index = 0; index < argc; index++) {
        int needed = WideCharToMultiByte(CP_UTF8, 0, wide_argv[index], -1, NULL,
                                         0, NULL, NULL);
        if (needed <= 0) {
            argv[index] = NULL;
            continue;
        }
        argv[index] = (char *)malloc((size_t)needed);
        if (argv[index] != NULL) {
            WideCharToMultiByte(CP_UTF8, 0, wide_argv[index], -1, argv[index],
                                needed, NULL, NULL);
        } else {
            argv[index] = (char *)malloc(1);
            if (argv[index] != NULL) {
                argv[index][0] = '\0';
            }
        }
    }
    LocalFree(wide_argv);
    _setmode(_fileno(stdout), _O_BINARY);
    exit_code = qw_cli_main(argc, argv);
    for (index = 0; index < argc; index++) {
        free(argv[index]);
    }
    free(argv);
    return exit_code;
}
#else
int main(int argc, char **argv) {
    return qw_cli_main(argc, argv);
}
#endif
