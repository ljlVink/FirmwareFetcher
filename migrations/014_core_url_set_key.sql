DO $migration$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('cfworker-rs:verified-firmware-schema'));
    PERFORM pg_advisory_xact_lock(hashtext('cfworker-rs:xml-baseline'));
    LOCK TABLE firmware_submissions, firmware_packages IN SHARE ROW EXCLUSIVE MODE;

    ALTER TABLE firmware_submissions ADD COLUMN IF NOT EXISTS core_url_set_key TEXT;

    WITH computed AS (
        SELECT s.id,
               'urlset:v1:' || encode(
                   sha256(
                       convert_to(
                           'FirmwareFetcher URL set v1' || E'\n' ||
                           string_agg(octet_length(u.url)::text || ':' || u.url, E'\n' ORDER BY u.url COLLATE "C"),
                           'UTF8'
                       )
                   ),
                   'hex'
               ) AS core_url_set_key
        FROM firmware_submissions s
        JOIN (
            SELECT DISTINCT submission_id, url
            FROM firmware_packages
            WHERE btrim(version_number) !~ '^[0-9]{9}$'
              AND btrim(version_number) !~* '^patch[0-9]+$'
        ) u ON u.submission_id = s.id
        WHERE s.core_url_set_key IS NULL
        GROUP BY s.id
    )
    UPDATE firmware_submissions s
    SET core_url_set_key = c.core_url_set_key
    FROM computed c
    WHERE s.id = c.id AND s.core_url_set_key IS NULL;

    DELETE FROM firmware_submissions bare
    WHERE bare.brand = 'huawei'
      AND bare.upgrade_or_erec = 'recovery'
      AND bare.core_url_set_key IS NOT NULL
      AND bare.url_set_key = bare.core_url_set_key
      AND EXISTS (
          SELECT 1
          FROM firmware_submissions patched
          WHERE patched.brand = 'huawei'
            AND patched.upgrade_or_erec = 'recovery'
            AND patched.core_url_set_key = bare.core_url_set_key
            AND patched.url_set_key <> patched.core_url_set_key
      );

    CREATE INDEX IF NOT EXISTS firmware_submissions_recovery_core_url_set_key
      ON firmware_submissions (brand, core_url_set_key)
      WHERE upgrade_or_erec = 'recovery' AND core_url_set_key IS NOT NULL;
END
$migration$;
