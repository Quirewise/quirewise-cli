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

static QwirStatus wrap(QwirContext *ctx, QwirTypeId type, const uint8_t *data, size_t size,
                       QwirSnapshot **out) {
    QwirSnapshot *base = NULL;
    QwirTransaction *txn = NULL;
    QwirObjectId object;
    QwirValue value = qwir_value_bytes(data, size);
    QwirStatus rc = qwir_snapshot_create(ctx, &base);
    if (rc == QWIR_OK) rc = qwir_txn_begin(ctx, base, &txn);
    if (base) qwir_snapshot_release(base);
    if (rc != QWIR_OK) return rc;
    rc = qwir_txn_add_object(txn, type, "main", "legacy", &object);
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

/* Compare with the codec's own single-object encoding. This rejects opaque
 * chunks, extension bytes and noncanonical ID counters, even with consent
 * to reset the revision. The first u64 in GRAPH is the revision in 0.1. */
static QwirStatus check_binary(QwirContext *ctx, QwirTypeId type, const QwBuffer *input,
                               const QwirValue *payload, int *matches) {
    const size_t revision = QWIR_BINARY_HEADER_SIZE + QWIR_BINARY_DIRECTORY_ENTRY_SIZE;
    QwirSnapshot *fresh = NULL;
    uint8_t *bytes = NULL;
    size_t size = 0;
    QwirStatus rc = wrap(ctx, type, payload->as.bytes.data, payload->as.bytes.size, &fresh);
    if (rc == QWIR_OK) rc = qwir_binary_encode(ctx, fresh, &bytes, &size);
    *matches = rc == QWIR_OK && size == input->size && size >= revision + 8 &&
               !memcmp(bytes, input->data, revision) &&
               !memcmp(bytes + revision + 8, input->data + revision + 8, size - revision - 8);
    if (bytes) qwir_binary_free(ctx, bytes);
    if (fresh) qwir_snapshot_release(fresh);
    return rc;
}

static int options(int argc, char **argv, int *permit, QwirContextOptions *ctx) {
    int i;
    for (i = 5; i < argc; ++i) {
        if (!strcmp(argv[i], "--allow-loss") && !*permit) {
            *permit = 1;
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
    int result = 1, permit = 0;
    if (argc < 5 || !options(argc, argv, &permit, &config) ||
        !(from = format(argv[1])) || !(to = format(argv[2]))) {
        fprintf(stderr, "usage: quirewise-migrate FROM TO INPUT NEW_OUTPUT [--allow-loss] [--ir-budget=N]\n"
                        "formats: v1 qwir qwb\n");
        return 2;
    }
    qw_buffer_init(&input);
    if (!read_input(argv[3], &input)) {
        fprintf(stderr, "input/read: empty or unreadable input\n");
        goto done;
    }
    rc = qwir_context_create(&config, &ctx);
    if (rc == QWIR_OK) rc = qwir_context_define_type(ctx, &decl, &type);
    if (rc != QWIR_OK) goto failure;
    if (from == V1) {
        if (!valid_v1(input.data, input.size)) goto done;
        rc = wrap(ctx, type, input.data, input.size, &snapshot);
    } else if (from == TEXT) {
        rc = qwir_text_decode(ctx, (const char *)input.data, input.size, &snapshot);
    } else {
        rc = qwir_binary_decode(ctx, input.data, input.size, &snapshot);
    }
    if (rc != QWIR_OK) goto failure;
    if (!unwrap(snapshot, type, &payload)) {
        fprintf(stderr, "unsupported/graph: expected main:@legacy with one v1 payload\n");
        goto done;
    }
    if (from != V1 && !valid_v1(payload.as.bytes.data, payload.as.bytes.size)) goto done;
    if (from == BINARY && to != BINARY) {
        int matches;
        rc = check_binary(ctx, type, &input, &payload, &matches);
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
    return result;
}
