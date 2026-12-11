# App config

Remote config for apps, one file per app (`<app>.json`). Apps fetch it from:

```
https://raw.githubusercontent.com/anandsubbual/subbu_app_tech/main/app_config/vanigam.json
```

Raw GitHub content is cached for up to ~5 minutes, so changes take a few minutes to reach users.

## Schema (`schema_version: 1`)

| Field | Meaning |
| --- | --- |
| `platforms.<android\|ios\|macos\|windows>.latest_version` / `latest_build` | Newest release in the store. Installed build below `latest_build` → show an optional update. |
| `platforms.<…>.min_supported_version` / `min_supported_build` | Installed build below `min_supported_build` → block the app with a forced update. `0` disables it. |
| `platforms.<…>.store_url` | Where the update button opens. |
| `update.title` / `message` | Optional update dialog text. |
| `update.force_title` / `force_message` | Forced update dialog text. |
| `maintenance.enabled` / `message` | Show a maintenance screen instead of the app. |
| `features` | Free-form feature flags and future settings. |

Compare **build numbers** (the `+96` in `1.2.0+96`), not version strings. Versions are for display only.
Apps should ignore unknown fields and fall back to "no update required" if the config can't be fetched.

## Publishing

`publish_config.py` (Python 3, no dependencies) edits the JSON, validates it, sets `updated_at`, then commits and pushes to `main`.

```sh
cd app_config

./publish_config.py show

# A new store release is out (optional update)
./publish_config.py release --platform android --version 1.3.0 --build 97

# Force everyone below build 97 to update
./publish_config.py force-update --platform android --min-build 97 --min-version 1.3.0 \
  --message "Please update to continue using Vanigam."

# Remove the force update
./publish_config.py clear-force --platform android

# Maintenance mode
./publish_config.py maintenance on --message "Back in 30 minutes."
./publish_config.py maintenance off

# Any other or future config (value is parsed as JSON when possible)
./publish_config.py set features.gst_reports true
./publish_config.py set platforms.ios.store_url "https://apps.apple.com/app/id000000000"
./publish_config.py unset features.gst_reports
```

Use `--platform all` to apply to every platform, `--app <name>` for another app's config,
`--dry-run` to preview, and `--no-push` to only write the file.

`force-update` refuses a `--min-build` above `latest_build`; run `release` for that build first, or pass
`--also-release` (with `--min-version`) to raise the latest release in the same commit.

The Vanigam app repo wraps this script in `cli/app_config.sh`, which reads the version from `pubspec.yaml`.
