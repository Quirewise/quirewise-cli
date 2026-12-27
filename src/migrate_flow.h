#ifndef QW_MIGRATE_FLOW_H
#define QW_MIGRATE_FLOW_H

#include "quirewise/core/serialize.h"
#include "quirewise/txt/m5_text_ir.h"

int migrate_patch_flow(const uint8_t *bytes, size_t size, const QwirSnapshot *original,
                       const QwirSnapshot *edited, QwBuffer *out);

#endif
