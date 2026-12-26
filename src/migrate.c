/* Opt-in, byte-preserving transport of Core v1 documents through QWIR.
 * No format providers or legacy structs cross the IR library boundary. */
#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <process.h>
#include <sys/stat.h>
#else
#include <unistd.h>
#endif
#include "quirewise/core/serialize.h"
#include "quirewise/ir/binary.h"
#include "quirewise/ir/text.h"
#ifdef QW_MIGRATE_FLOW
#include "migrate_flow.h"
#endif

enum Format { UNKNOWN, V1, TEXT, BINARY };
enum ReadResult { READ_OK, READ_FAILED, READ_EMPTY, READ_ALLOC_FAILED,
                  READ_CANCELLED };
enum PublishResult { PUBLISH_OK, PUBLISH_FAILED, PUBLISH_ALLOC_FAILED,
                     PUBLISH_CANCELLED };

enum { MIGRATE_WRITE_CHUNK = 65536 };

/*
 * Deterministic fault injection is compiled only into an explicit test build.
 * QUIREWISE_MIGRATE_TEST_FAIL is "cancel:<stage>" or "alloc:<stage>" with
 * stage read, convert, write or prepublish.  The default production build
 * contains no environment-controlled failure path.
 */
#ifdef QUIREWISE_MIGRATE_TEST_HOOKS
static int migrate_test_fault(const char *kind, const char *stage) {
    const char *value = getenv("QUIREWISE_MIGRATE_TEST_FAIL");
    char expected[48];
    int length = snprintf(expected, sizeof(expected), "%s:%s", kind, stage);
    return length > 0 && (size_t)length < sizeof(expected) && value != NULL &&
           !strcmp(value, expected);
}
#define MIGRATE_CANCELLED(stage) migrate_test_fault("cancel", stage)
#define MIGRATE_ALLOC_FAILED(stage) migrate_test_fault("alloc", stage)
#define MIGRATE_MALLOC(stage, size) \
    (MIGRATE_ALLOC_FAILED(stage) ? NULL : malloc(size))
#define MIGRATE_REALLOC(stage, pointer, size) \
    (MIGRATE_ALLOC_FAILED(stage) ? NULL : realloc((pointer), (size)))
#else
#define MIGRATE_CANCELLED(stage) 0
#define MIGRATE_ALLOC_FAILED(stage) 0
#define MIGRATE_MALLOC(stage, size) malloc(size)
#define MIGRATE_REALLOC(stage, pointer, size) realloc((pointer), (size))
#endif

static enum Format format(const char *name) {
    if (!strcmp(name, "v1")) return V1;
    if (!strcmp(name, "qwir")) return TEXT;
    if (!strcmp(name, "qwb")) return BINARY;
    return UNKNOWN;
}

static int read_append(QwBuffer *out, const unsigned char *bytes, size_t size) {
    size_t needed, capacity;
    uint8_t *grown;
    if (size > SIZE_MAX - out->size) return 0;
    needed = out->size + size;
    if (needed > out->capacity) {
        capacity = out->capacity ? out->capacity : 16384u;
        while (capacity < needed) {
            if (capacity > SIZE_MAX / 2u) { capacity = needed; break; }
            capacity *= 2u;
        }
        grown = (uint8_t *)MIGRATE_REALLOC("read", out->data, capacity);
        if (!grown) return 0;
        out->data = grown;
        out->capacity = capacity;
    }
    memcpy(out->data + out->size, bytes, size);
    out->size += size;
    return 1;
}

static enum ReadResult read_input(const char *path, QwBuffer *out) {
    unsigned char chunk[16384];
    size_t n;
    FILE *f = fopen(path, "rb");
    if (!f) return READ_FAILED;
    while ((n = fread(chunk, 1, sizeof(chunk), f)) != 0) {
        if (!read_append(out, chunk, n)) {
            fclose(f);
            return READ_ALLOC_FAILED;
        }
        if (MIGRATE_CANCELLED("read")) {
            fclose(f);
            return READ_CANCELLED;
        }
    }
    if (ferror(f)) { fclose(f); return READ_FAILED; }
    if (fclose(f)) return READ_FAILED;
    return out->size ? READ_OK : READ_EMPTY;
}

/* Stage next to the requested file. Publish without replacing an existing
 * path, including the input, symlinks, and other aliases of the input. */
static enum PublishResult publish(const char *path, const void *payload,
                                  size_t size) {
    const uint8_t *bytes = (const uint8_t *)payload;
    FILE *f;
    int ok = 1;
    enum PublishResult result = PUBLISH_OK;
    uint8_t *chunk;
    size_t offset = 0u;
    size_t n = strlen(path);
    char *tmp;
    if (n > SIZE_MAX - 48) return PUBLISH_FAILED;
    tmp = (char *)MIGRATE_MALLOC("prepublish", n + 48);
    if (!tmp) {
        fprintf(stderr, "output/prepublish_alloc: staging name allocation failed\n");
        return PUBLISH_ALLOC_FAILED;
    }
#ifdef _WIN32
    {
        int fd;
        snprintf(tmp, n + 48, "%s.qwpart-%d", path, _getpid());
        fd = _open(tmp, _O_CREAT | _O_EXCL | _O_BINARY | _O_WRONLY, _S_IREAD | _S_IWRITE);
        if (fd < 0) { free(tmp); return PUBLISH_FAILED; }
        f = _fdopen(fd, "wb");
        if (!f) { _close(fd); remove(tmp); free(tmp); return PUBLISH_FAILED; }
    }
#else
    snprintf(tmp, n + 48, "%s.qwpart-%ld", path, (long)getpid());
    f = fopen(tmp, "wbx");
    if (!f) { free(tmp); return PUBLISH_FAILED; }
#endif
    chunk = (uint8_t *)MIGRATE_MALLOC("write", MIGRATE_WRITE_CHUNK);
    if (!chunk) {
        fprintf(stderr, "output/write_alloc: staging write buffer allocation failed\n");
        fclose(f);
        remove(tmp);
        free(tmp);
        return PUBLISH_ALLOC_FAILED;
    }
    while (offset < size) {
        size_t count = size - offset;
        if (count > MIGRATE_WRITE_CHUNK) count = MIGRATE_WRITE_CHUNK;
        if (MIGRATE_CANCELLED("write")) {
            fprintf(stderr, "output/write_cancelled: partial staging discarded\n");
            result = PUBLISH_CANCELLED;
            ok = 0;
            break;
        }
        memcpy(chunk, bytes + offset, count);
        if (fwrite(chunk, 1, count, f) != count) {
            result = PUBLISH_FAILED;
            ok = 0;
            break;
        }
        offset += count;
    }
    free(chunk);
    if (fclose(f) && ok) {
        result = PUBLISH_FAILED;
        ok = 0;
    }
    if (ok && MIGRATE_CANCELLED("prepublish")) {
        fprintf(stderr, "output/prepublish_cancelled: complete staging discarded before commit\n");
        ok = 0;
        result = PUBLISH_CANCELLED;
    }
#ifdef _WIN32
    if (ok && rename(tmp, path) == 0) {
        free(tmp);
        return PUBLISH_OK;
    }
    if (ok) result = PUBLISH_FAILED;
#else
    if (ok && link(tmp, path) == 0) {
        if (remove(tmp)) fprintf(stderr, "output/staging_cleanup: %s\n", tmp);
        free(tmp);
        return PUBLISH_OK;
    }
    if (ok) result = PUBLISH_FAILED;
#endif
    if (remove(tmp)) fprintf(stderr, "output/staging_cleanup: %s\n", tmp);
    free(tmp);
    return result;
}

static int valid_v1(const uint8_t *data, size_t size) {
    QwDocument *document = NULL;
    QwError error = {0};
    QwStatus status = qw_document_parse(data, size, &document, &error);
    if (status != QW_STATUS_OK)
        fprintf(stderr, "%s status=%d location=%s %s\n",
                error.code[0] ? error.code : "json/invalid", (int)status,
                error.location, error.message);
    qw_document_free(document);
    return status == QW_STATUS_OK;
}

static QwirStatus wrap(QwirContext *ctx, QwirTypeId type, const QwirSnapshot *projection,
                       const uint8_t *data, size_t size,
                       QwirSnapshot **out) {
    QwirSnapshot *base = NULL;
    QwirTransaction *txn = NULL;
    QwirObjectId object;
    QwirValue value = qwir_value_bytes(data, size);
    QwirStatus rc = projection ? QWIR_OK : qwir_snapshot_create(ctx, &base);
    if (rc == QWIR_OK) rc = qwir_txn_begin(ctx, projection ? projection : base, &txn);
    if (base) qwir_snapshot_release(base);
    if (rc != QWIR_OK) return rc;
    /* Dropping the editable module must not turn an edited projection into
     * a valid unedited carrier. */
    rc = qwir_txn_add_object(txn, type, "main", projection ? "flow-source" : "legacy", &object);
    if (rc == QWIR_OK) rc = qwir_txn_set_property(txn, object, "payload", &value);
    if (rc == QWIR_OK) return qwir_txn_commit(txn, out);
    qwir_txn_release(txn);
    return rc;
}

static int unwrap(const QwirSnapshot *snapshot, QwirTypeId type, QwirValue *out) {
    QwirObjectInfo info;
    return qwir_snapshot_object_count(snapshot) == 1 &&
           !qwir_snapshot_operation_count(snapshot) && !qwir_snapshot_edge_count(snapshot) &&
           !qwir_snapshot_block_count(snapshot) &&
           qwir_snapshot_object_at(snapshot, 0, &info) == QWIR_OK &&
           info.type == type && info.property_count == 1 &&
           !strcmp(info.module, "main") && info.symbol && !strcmp(info.symbol, "legacy") &&
           qwir_snapshot_get_property(snapshot, info.id, "payload", out) == QWIR_OK &&
           out->kind == QWIR_VALUE_BYTES;
}

/* Compare with the codec's own encoding of the expected graph. This rejects opaque
 * chunks, extension bytes and noncanonical ID counters, even with consent
 * to reset the revision. The first u64 in GRAPH is the revision in 0.1. */
static QwirStatus check_binary(QwirContext *ctx, const QwirSnapshot *fresh,
                               const uint8_t *input, size_t input_size, int *matches) {
    const size_t revision = QWIR_BINARY_HEADER_SIZE + QWIR_BINARY_DIRECTORY_ENTRY_SIZE;
    uint8_t *bytes = NULL;
    size_t size = 0;
    QwirStatus rc = qwir_binary_encode(ctx, fresh, &bytes, &size);
    *matches = rc == QWIR_OK && size == input_size && size >= revision + 8 &&
               !memcmp(bytes, input, revision) &&
               !memcmp(bytes + revision + 8, input + revision + 8, size - revision - 8);
    if (bytes) qwir_binary_free(ctx, bytes);
    return rc;
}

#ifdef QW_MIGRATE_FLOW
static QwirStatus project(QwirContext *ctx, QwirTypeId type, const QwtxtM5IrIds *ids,
                          const uint8_t *json, size_t size, const QwirValue *original,
                          QwirSnapshot **out) {
    QwDocument *doc = NULL;
    QwError err = {0};
    const QwSourceInfo *source;
    QwirSnapshot *flow = NULL;
    QwirStatus rc = QWIR_E_UNSUPPORTED;
    if (qw_document_parse(json, size, &doc, &err) != QW_STATUS_OK) {
        fprintf(stderr, "json/flow location=%s %s\n", err.location, err.message);
        qw_document_free(doc);
        return QWIR_E_CORRUPT;
    }
    source = qw_document_source(doc);
    if (source && source->format && (!strcmp(source->format, "txt") || !strcmp(source->format, "md")) &&
        !qw_document_sheet(doc) && !qw_document_fixed(doc) && !qw_document_presentation(doc))
        rc = qwtxt_m5_ir_from_document(ctx, ids, doc, &flow);
    qw_document_free(doc);
    if (rc == QWIR_OK)
        rc = wrap(ctx, type, flow, original->as.bytes.data, original->as.bytes.size, out);
    if (rc == QWIR_E_UNSUPPORTED)
        fprintf(stderr, "unsupported/flow: expected a supported TXT or Markdown Flow view\n");
    if (flow) qwir_snapshot_release(flow);
    return rc;
}

/* Never discard graph edits. Reproject the proposed JSON and compare every
 * object, property, reference and ID, retaining the original source envelope. */
static QwirStatus restore_flow(QwirContext *ctx, QwirTypeId type, const QwtxtM5IrIds *ids,
                               const QwirSnapshot *snapshot, const QwBuffer *wire,
                               QwBuffer *out, QwirValue *payload) {
    QwirObjectId id;
    QwirSnapshot *base = NULL, *expected = NULL;
    uint8_t *encoded = NULL;
    size_t n = 0;
    int match = 0;
    QwirStatus rc;
    if (qwir_snapshot_find_object(snapshot, "main", "flow-source", &id) ||
        qwir_snapshot_get_property(snapshot, id, "payload", payload) ||
        payload->kind != QWIR_VALUE_BYTES) return QWIR_E_UNSUPPORTED;
    rc = project(ctx, type, ids, payload->as.bytes.data, payload->as.bytes.size, payload, &base);
    if (rc == QWIR_OK && !wire) rc = qwir_binary_encode(ctx, snapshot, &encoded, &n);
    if (rc == QWIR_OK)
        rc = check_binary(ctx, base, wire ? wire->data : encoded, wire ? wire->size : n, &match);
    if (rc == QWIR_OK && !match) {
        if (!migrate_patch_flow(payload->as.bytes.data, payload->as.bytes.size, base, snapshot, out))
            rc = QWIR_E_UNSUPPORTED;
        if (rc == QWIR_OK) rc = project(ctx, type, ids, out->data, out->size, payload, &expected);
        if (rc == QWIR_OK)
            rc = check_binary(ctx, expected, wire ? wire->data : encoded, wire ? wire->size : n, &match);
        if (rc == QWIR_OK && !match) rc = QWIR_E_UNSUPPORTED;
        if (rc == QWIR_OK) *payload = qwir_value_bytes(out->data, out->size);
    }
    if (encoded) qwir_binary_free(ctx, encoded);
    if (expected) qwir_snapshot_release(expected);
    if (base) qwir_snapshot_release(base);
    return rc;
}
#endif

static int options(int argc, char **argv, int *permit, int *editable, QwirContextOptions *ctx) {
    int i;
    (void)editable;
    for (i = 5; i < argc; ++i) {
        if (!strcmp(argv[i], "--allow-loss") && !*permit) {
            *permit = 1;
#ifdef QW_MIGRATE_FLOW
        } else if (!strcmp(argv[i], "--editable-text") && !*editable) {
            *editable = 1;
#endif
        } else if (!strncmp(argv[i], "--ir-budget=", 12) && !ctx->memory_limit) {
            const char *p = argv[i] + 12;
            uint64_t limit = 0;
            for (; *p; ++p) {
                unsigned digit = (unsigned)(*p - '0');
                if (digit > 9 || limit > (UINT64_MAX - digit) / 10) return 0;
                limit = limit * 10 + digit;
            }
            if (!limit) return 0;
            ctx->memory_limit = limit;
        } else return 0;
    }
    return 1;
}

int main(int argc, char **argv) {
    const QwirPropertyDecl prop = {"payload", QWIR_TYPE_BYTES, QWIR_PROPERTY_REQUIRED};
    const QwirTypeDecl decl = {sizeof(QwirTypeDecl), QWIR_ABI_VERSION,
        "org.quirewise.legacy", "JsonV1", 1, QWIR_TYPE_KIND_OBJECT, &prop, 1};
    QwirContext *ctx = NULL;
    QwirSnapshot *snapshot = NULL;
    QwirTypeId type;
    QwirValue payload;
    QwBuffer input;
    uint8_t *binary = NULL;
    char *text = NULL;
    const void *bytes = NULL;
    size_t size = 0;
    QwirStatus rc;
    enum Format from, to;
    enum ReadResult read_status;
    enum PublishResult publish_status;
    QwirContextOptions config = QWIR_CONTEXT_OPTIONS_INIT;
    int result = 1, permit = 0, editable = 0;
#ifdef QW_MIGRATE_FLOW
    QwtxtM5IrIds ids = QWTXT_M5_IR_IDS_INIT;
    QwBuffer restored;
#endif
    if (argc < 5 || !options(argc, argv, &permit, &editable, &config) ||
        !(from = format(argv[1])) || !(to = format(argv[2])) ||
        (editable && (from != V1 || to == V1))) {
        fprintf(stderr, "usage: quirewise-migrate FROM TO INPUT NEW_OUTPUT [--allow-loss] [--ir-budget=N]"
#ifdef QW_MIGRATE_FLOW
                        " [--editable-text]"
#endif
                        "\n"
                        "formats: v1 qwir qwb\n");
        return 2;
    }
    qw_buffer_init(&input);
#ifdef QW_MIGRATE_FLOW
    qw_buffer_init(&restored);
#endif
    read_status = read_input(argv[3], &input);
    if (read_status != READ_OK) {
        if (read_status == READ_CANCELLED) {
            fprintf(stderr, "migrate/cancelled: input read was cancelled\n");
            result = 8;
        } else if (read_status == READ_ALLOC_FAILED) {
            fprintf(stderr, "input/read: memory allocation failed\n");
        } else if (read_status == READ_EMPTY) {
            fprintf(stderr, "input/read: empty input\n");
        } else {
            fprintf(stderr, "input/read: unreadable input or I/O failure\n");
        }
        goto done;
    }
    rc = qwir_context_create(&config, &ctx);
    if (rc == QWIR_OK) rc = qwir_context_define_type(ctx, &decl, &type);
#ifdef QW_MIGRATE_FLOW
    if (rc == QWIR_OK && (editable || from != V1)) rc = qwtxt_m5_ir_register_dialect(ctx, &ids);
#endif
    if (rc != QWIR_OK) goto failure;
    if (MIGRATE_CANCELLED("convert")) {
        fprintf(stderr, "migrate/cancelled: conversion was cancelled before publication\n");
        result = 8;
        goto done;
    }
    if (MIGRATE_ALLOC_FAILED("convert")) {
        rc = qwir_context_inject_allocation_failure(ctx, 1u);
        if (rc != QWIR_OK) goto failure;
    }
#ifdef QW_MIGRATE_FLOW
    if (editable) {
        payload = qwir_value_bytes(input.data, input.size);
        rc = project(ctx, type, &ids, input.data, input.size, &payload, &snapshot);
    } else
#endif
    if (from == V1) {
        if (!valid_v1(input.data, input.size)) goto done;
        rc = wrap(ctx, type, NULL, input.data, input.size, &snapshot);
    } else if (from == TEXT) {
        rc = qwir_text_decode(ctx, (const char *)input.data, input.size, &snapshot);
    } else {
        rc = qwir_binary_decode(ctx, input.data, input.size, &snapshot);
    }
    if (rc != QWIR_OK) goto failure;
    if (!editable && !unwrap(snapshot, type, &payload)) {
#ifdef QW_MIGRATE_FLOW
        if (qwir_snapshot_object_count(snapshot) > 1) {
            rc = restore_flow(ctx, type, &ids, snapshot, from == BINARY && to != BINARY ? &input : NULL,
                              &restored, &payload);
            if (rc == QWIR_E_UNSUPPORTED)
                fprintf(stderr, "unsupported/graph: only Flow Run text edits are reversible\n");
            if (rc != QWIR_OK) goto failure;
            editable = 1;
        } else
#endif
        {
            fprintf(stderr, "unsupported/graph: expected main:@legacy with one v1 payload\n");
            goto done;
        }
    }
    if (!editable && from != V1 && !valid_v1(payload.as.bytes.data, payload.as.bytes.size)) goto done;
    if (!editable && from == BINARY && to != BINARY) {
        QwirSnapshot *fresh = NULL;
        int matches;
        rc = wrap(ctx, type, NULL, payload.as.bytes.data, payload.as.bytes.size, &fresh);
        if (rc == QWIR_OK) rc = check_binary(ctx, fresh, input.data, input.size, &matches);
        if (fresh) qwir_snapshot_release(fresh);
        if (rc != QWIR_OK) goto failure;
        if (!matches) {
            fprintf(stderr, "unsupported/extension: preserve this document as QWB\n");
            goto done;
        }
    }
    if (from == BINARY && to == TEXT && qwir_snapshot_revision(snapshot) != 1) {
        fprintf(stderr, "loss/revision: %" PRIu64 " becomes 1 in text\n",
                qwir_snapshot_revision(snapshot));
        if (!permit) goto done;
    }
    if (from == to) {
        bytes = input.data;
        size = input.size;
    } else if (to == V1) {
        bytes = payload.as.bytes.data;
        size = payload.as.bytes.size;
    } else if (to == TEXT) {
        rc = qwir_text_encode(ctx, snapshot, &text, &size);
        bytes = text;
    } else {
        rc = qwir_binary_encode(ctx, snapshot, &binary, &size);
        bytes = binary;
    }
    if (rc != QWIR_OK) goto failure;
    publish_status = publish(argv[4], bytes, size);
    if (publish_status != PUBLISH_OK) {
        if (publish_status == PUBLISH_CANCELLED) {
            fprintf(stderr, "migrate/cancelled: publication was cancelled before commit\n");
            result = 8;
        } else if (publish_status == PUBLISH_ALLOC_FAILED) {
            fprintf(stderr, "output/stage: memory allocation failed\n");
        } else {
            fprintf(stderr, "output/create: a new writable destination is required\n");
        }
        goto done;
    }
    result = 0;
    goto done;
failure:
    {
        const QwirDiagnostic *d = ctx ? qwir_context_diagnostic(ctx) : NULL;
        fprintf(stderr, "qwir/%s status=%d offset=%" PRIu64 " line=%u column=%u %s\n",
                qwir_status_name(rc), (int)rc, d ? d->offset : UINT64_C(0),
                d ? d->line : 0, d ? d->column : 0, d && d->message ? d->message : "");
    }
done:
    if (text) qwir_text_free(ctx, text);
    if (binary) qwir_binary_free(ctx, binary);
    if (snapshot) qwir_snapshot_release(snapshot);
    if (ctx) qwir_context_release(ctx);
    qw_buffer_free(&input);
#ifdef QW_MIGRATE_FLOW
    qw_buffer_free(&restored);
#endif
    return result;
}
