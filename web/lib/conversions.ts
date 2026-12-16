import { sql } from "./db";

export const CONV_COLUMNS = sql`
  id, filename, source_type AS "sourceType", target_type AS "targetType", size_bytes::float8 AS "sizeBytes",
  status, error, result_bytes::float8 AS "resultBytes", created_at AS "createdAt", finished_at AS "finishedAt"`;
