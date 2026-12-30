-- Repeatable default change for future accounts/settings rows.
-- Preserve existing visibility choices; do not mass-publish saved profiles.
ALTER TABLE user_settings ALTER COLUMN profile_visibility SET DEFAULT 'public';
