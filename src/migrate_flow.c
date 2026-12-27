/* Patch only Flow run strings in a Core-validated v1 envelope. Preserve
 * whitespace, unknown members and original escapes everywhere else. */
#include "migrate_flow.h"

#include <stdio.h>
#include <string.h>

typedef struct Cursor {
    const uint8_t *p, *end, *copy;
    const QwirSnapshot *original, *edited;
    QwBuffer *output;
    uint32_t index, object;
} Cursor;

static void space(Cursor *c) {
    while (c->p < c->end && strchr(" \r\n\t", *c->p)) ++c->p;
}

static int scan_string(Cursor *c) {
    if (c->p == c->end || *c->p++ != '"') return 0;
    while (c->p < c->end) {
        uint8_t ch = *c->p++;
        if (ch == '"') return 1;
        if (ch == '\\') {
            if (c->p == c->end) return 0;
            ++c->p;
        }
    }
    return 0;
}

static int append_string(QwBuffer *out, const char *s, size_t size) {
    size_t i;
    if (qw_buffer_append_byte(out, '"')) return 0;
    for (i = 0; i < size; ++i) {
        uint8_t ch = (uint8_t)s[i];
        if (ch == 0) return 0;
        if (ch < 32) {
            if (qw_buffer_appendf(out, "\\u%04x", (unsigned)ch)) return 0;
        } else {
            if ((ch == '"' || ch == '\\') && qw_buffer_append_byte(out, '\\')) return 0;
            if (qw_buffer_append_byte(out, ch)) return 0;
        }
    }
    return !qw_buffer_append_byte(out, '"');
}

static int patch_run(Cursor *c) {
    const uint8_t *start = c->p;
    QwirValue before, after;
    QwirObjectInfo info;
    char symbol[48];
    if (!scan_string(c) || c->index == UINT32_MAX) return 0;
    snprintf(symbol, sizeof(symbol), "run-%lu", (unsigned long)++c->index);
    /* Both projections must have the same object IDs. Walk the known-good
     * source once instead of searching its symbol table for every run. */
    do {
        if (qwir_snapshot_object_at(c->original, c->object++, &info)) return 0;
    } while (!info.symbol || strcmp(info.symbol, symbol));
    if (qwir_snapshot_get_property(c->original, info.id, "text", &before) ||
        qwir_snapshot_get_property(c->edited, info.id, "text", &after) ||
        before.kind != QWIR_VALUE_STRING || after.kind != QWIR_VALUE_STRING) return 0;
    if (before.as.string.size == after.as.string.size &&
        (!before.as.string.size || !memcmp(before.as.string.data, after.as.string.data,
                                            before.as.string.size))) return 1;
    if (qw_buffer_append(c->output, c->copy, (size_t)(start - c->copy)) ||
        !append_string(c->output, after.as.string.data, after.as.string.size)) return 0;
    c->copy = c->p;
    return 1;
}

/* Core has already validated the syntax. Follow only the schema path, never
 * an identically named property inside an opaque extension. */
static int visit(Cursor *c, int step, unsigned depth) {
    static const char *const keys[] = {"views", "flow", "sections", NULL,
                                       "blocks", NULL, "runs", NULL, "text"};
    int seen = 0, array;
    uint8_t close;
    space(c);
    if (depth > 128 || c->p == c->end) return 0;
    if (step == 9) return patch_run(c);
    if (*c->p == '"') return scan_string(c);
    if (*c->p != '{' && *c->p != '[') {
        const uint8_t *start = c->p;
        while (c->p < c->end && !strchr(",]} \r\n\t", *c->p)) ++c->p;
        return start != c->p;
    }
    array = *c->p++ == '[';
    close = array ? ']' : '}';
    if (step >= 0 && array != (keys[step] == NULL)) return 0;
    space(c);
    while (c->p < c->end && *c->p != close) {
        int next = step < 0 ? -1 : step + 1;
        if (!array) {
            const uint8_t *key = c->p;
            size_t n;
            if (!scan_string(c)) return 0;
            n = (size_t)(c->p - key) - 2;
            if (step >= 0) {
                if (memchr(key + 1, '\\', n)) return 0;
                if (strlen(keys[step]) != n || memcmp(key + 1, keys[step], n)) next = -1;
                else if (seen++) return 0;
            }
            space(c);
            if (c->p == c->end || *c->p++ != ':') return 0;
        }
        if (!visit(c, next, depth + 1)) return 0;
        space(c);
        if (c->p == c->end) return 0;
        if (*c->p == close) break;
        if (*c->p++ != ',') return 0;
        space(c);
    }
    if (step == 8 && !seen) return 0;
    return c->p < c->end && *c->p++ == close;
}

int migrate_patch_flow(const uint8_t *bytes, size_t size, const QwirSnapshot *original,
                       const QwirSnapshot *edited, QwBuffer *out) {
    Cursor c = {bytes, bytes + size, bytes, original, edited, out, 0, 0};
    if (!visit(&c, 0, 0)) {
        fprintf(stderr, "unsupported/flow-path offset=%zu run=%lu\n",
                (size_t)(c.p - bytes), (unsigned long)c.index);
        return 0;
    }
    return qw_buffer_append(out, c.copy, (size_t)(c.end - c.copy)) == QW_STATUS_OK;
}
