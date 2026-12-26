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

static enum Format format(const char *name) {
    if (!strcmp(name, "v1")) return V1;
    if (!strcmp(name, "qwir")) return TEXT;
    if (!strcmp(name, "qwb")) return BINARY;
    return UNKNOWN;
}

static int read_input(const char *path, QwBuffer *out) {
    unsigned char chunk[16384];
    size_t n;
    int ok = 1;
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    while ((n = fread(chunk, 1, sizeof(chunk), f)) != 0) {
        if (qw_buffer_append(out, chunk, n) != QW_STATUS_OK) {
            ok = 0;
            break;
        }
    }
    if (ferror(f)) ok = 0;
    if (fclose(f)) ok = 0;
    return ok && out->size;
}

/* Stage next to the requested file. Publish without replacing an existing
 * path, including the input, symlinks, and other aliases of the input. */
static int publish(const char *path, const void *bytes, size_t size) {
    FILE *f;
    int ok;
    size_t n = strlen(path);
    char *tmp;
    if (n > SIZE_MAX - 48) return 0;
    tmp = malloc(n + 48);
    if (!tmp) return 0;
#ifdef _WIN32
    {
        int fd;
        snprintf(tmp, n + 48, "%s.qwpart-%d", path, _getpid());
        fd = _open(tmp, _O_CREAT | _O_EXCL | _O_BINARY | _O_WRONLY, _S_IREAD | _S_IWRITE);
        if (fd < 0) { free(tmp); return 0; }
        f = _fdopen(fd, "wb");
        if (!f) { _close(fd); remove(tmp); free(tmp); return 0; }
    }
#else
    snprintf(tmp, n + 48, "%s.qwpart-%ld", path, (long)getpid());
    f = fopen(tmp, "wbx");
    if (!f) { free(tmp); return 0; }
#endif
    ok = fwrite(bytes, 1, size, f) == size;
    if (fclose(f)) ok = 0;
#ifdef _WIN32
    if (ok && rename(tmp, path) == 0) {
        free(tmp);
        return 1;
    }
    ok = 0;
#else
    if (ok) ok = link(tmp, path) == 0;
#endif
    if (remove(tmp)) fprintf(stderr, "output/staging_cleanup: %s\n", tmp);
    free(tmp);
    return ok;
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
    if (!read_input(argv[3], &input)) {
        fprintf(stderr, "input/read: empty or unreadable input\n");
        goto done;
    }
    rc = qwir_context_create(&config, &ctx);
    if (rc == QWIR_OK) rc = qwir_context_define_type(ctx, &decl, &type);
#ifdef QW_MIGRATE_FLOW
    if (rc == QWIR_OK && (editable || from != V1)) rc = qwtxt_m5_ir_register_dialect(ctx, &ids);
#endif
    if (rc != QWIR_OK) goto failure;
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
    if (!publish(argv[4], bytes, size)) {
        fprintf(stderr, "output/create: a new writable destination is required\n");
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
