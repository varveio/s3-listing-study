-- Exactly 3,000 objects: 2,988 plain keys and twelve that XML or URL
-- encoding has to carry. A whole multiple of 1,000, so a client that asks
-- for a fourth page after a full third one shows in the server's counts.
-- Columns as benchmark/fixtures/replay-canary/generate.sql.
SELECT
  encode(key) AS key,
  (100 + i)::BIGINT AS size,
  TIMESTAMP '2026-01-01 00:00:00' + i * INTERVAL 1 SECOND
    + INTERVAL 250 MILLISECOND AS last_modified,
  printf('%032x', i) AS etag,
  'STANDARD'::VARCHAR AS storage_class,
  NULL::VARCHAR AS version_id,
  NULL::BOOLEAN AS is_latest,
  NULL::BOOLEAN AS is_delete_marker,
  NULL::VARCHAR AS owner_id,
  NULL::VARCHAR AS owner_display_name,
  NULL::VARCHAR AS checksum_algorithm,
  NULL::VARCHAR AS checksum_type,
  'OBJECT'::VARCHAR AS row_type
FROM (
  SELECT row_number() OVER (ORDER BY encode(key)) - 1 AS i, key
  FROM (
    SELECT printf('flat/obj-%05d', j) AS key FROM range(0, 2988) AS r(j)
    UNION ALL
    SELECT * FROM (VALUES
      ('awkward/space in name'),
      ('awkward/amp&key'),
      ('awkward/lt<key'),
      ('awkward/gt>key'),
      ('awkward/quote"key'),
      ('awkward/apos''key'),
      ('awkward/hash#key'),
      ('awkward/question?key'),
      ('awkward/percent%2Fkey'),
      ('awkward/plus+key'),
      ('awkward/café/日本語'),
      ('awkward/emoji/😀')
    ) AS v(key)
  )
)
ORDER BY encode(key);
