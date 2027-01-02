use worker::{console_log, Env};

use crate::domain::{FirmwareInput, FirmwarePackage, LegacyFirmware, SubmissionSource, UpdateAction};
use crate::firmware::fingerprint;
use crate::storage::Repository;

pub(crate) enum SaveError {
    Fingerprint(String),
    Storage(worker::Error),
}

impl From<worker::Error> for SaveError {
    fn from(error: worker::Error) -> Self {
        Self::Storage(error)
    }
}

pub(crate) fn resolve_action(action: UpdateAction, has_full_base: bool) -> UpdateAction {
    if has_full_base && action == UpdateAction::Upgrade {
        UpdateAction::Recovery
    } else {
        action
    }
}

pub(crate) async fn save(
    env: &Env,
    input: &mut FirmwareInput,
    target: &str,
    packages: &[FirmwarePackage],
    source: SubmissionSource,
) -> Result<Option<String>, SaveError> {
    let verified = fingerprint::verify(input.brand, packages)
        .await
        .map_err(SaveError::Fingerprint)?;
    input.upgrade_or_erec = resolve_action(input.upgrade_or_erec, verified.has_full_base);
    let repository = Repository::connect(env).await?;
    save_with_key(&repository, input, target, packages, &verified.content_key, source).await
}

pub(crate) async fn save_with_repository(
    repository: &Repository,
    input: &mut FirmwareInput,
    target: &str,
    packages: &[FirmwarePackage],
    source: SubmissionSource,
) -> Result<Option<String>, SaveError> {
    let verified = fingerprint::verify(input.brand, packages)
        .await
        .map_err(SaveError::Fingerprint)?;
    input.upgrade_or_erec = resolve_action(input.upgrade_or_erec, verified.has_full_base);
    save_with_key(repository, input, target, packages, &verified.content_key, source).await
}

async fn save_with_key(
    repository: &Repository,
    input: &FirmwareInput,
    target: &str,
    packages: &[FirmwarePackage],
    key: &str,
    source: SubmissionSource,
) -> Result<Option<String>, SaveError> {
    let core_key = fingerprint::core_url_set_key(packages);
    let attempt = repository
        .try_insert_firmware(input, target, packages, key, core_key.as_deref(), source)
        .await?;
    if attempt.legacy.is_empty() {
        return Ok(attempt.saved.map(|value| value.to_string()));
    }
    baseline_legacy(repository, input.brand, attempt.legacy).await?;
    Ok(repository
        .insert_firmware_after_baseline(input, target, packages, key, core_key.as_deref(), source)
        .await?)
}

async fn baseline_legacy(
    repository: &Repository,
    brand: &str,
    legacy: Vec<LegacyFirmware>,
) -> worker::Result<()> {
    for record in legacy {
        let key = match fingerprint::verify(brand, &record.packages).await {
            Ok(verified) => verified.content_key,
            Err(_) => {
                console_log!("XML baseline unavailable submission_id={}", record.id);
                continue;
            }
        };
        repository.set_legacy_fingerprint(&record.id, &key, brand).await?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::resolve_action;
    use crate::domain::UpdateAction;

    #[test]
    fn resolve_action_promotes_only_upgrade_when_full_base_is_present() {
        assert_eq!(resolve_action(UpdateAction::Upgrade, true), UpdateAction::Recovery);
        assert_eq!(resolve_action(UpdateAction::Upgrade, false), UpdateAction::Upgrade);
        assert_eq!(resolve_action(UpdateAction::Recovery, true), UpdateAction::Recovery);
        assert_eq!(resolve_action(UpdateAction::Recovery, false), UpdateAction::Recovery);
        assert_eq!(resolve_action(UpdateAction::Rollback, true), UpdateAction::Rollback);
        assert_eq!(resolve_action(UpdateAction::Rollback, false), UpdateAction::Rollback);
    }
}
