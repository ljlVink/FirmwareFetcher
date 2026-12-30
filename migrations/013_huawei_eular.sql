DO $migration$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('cfworker-rs:verified-firmware-schema'));

    ALTER TABLE firmware_submissions
        DROP CONSTRAINT IF EXISTS firmware_submissions_upgrade_or_erec_check;

    ALTER TABLE firmware_submissions
        ADD CONSTRAINT firmware_submissions_upgrade_or_erec_check
        CHECK (upgrade_or_erec IN ('upgrade', 'recovery', 'rollback', 'emulater', 'huawei_eular'));

    DROP INDEX IF EXISTS firmware_submissions_xml_baseline;
    CREATE INDEX firmware_submissions_xml_baseline
        ON firmware_submissions (brand, target_bl_version_number)
        WHERE content_key IS NULL AND upgrade_or_erec NOT IN ('emulater', 'huawei_eular');
END
$migration$;
