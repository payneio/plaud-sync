# plaud-sync

Sync Plaud recordings from a connected Android device to a local directory.

Copies audio recordings made by the Plaud app off an ADB-connected Android
device. Requires `adb` installed and USB debugging enabled.

## Usage

```bash
plaud-sync              # Sync to the default directory (/data/recordings/plaud)
plaud-sync -o ~/plaud   # Sync to a custom directory
plaud-sync --dry-run    # Show what would be synced without copying
plaud-sync --list       # List recordings on the device
```

## Install

```bash
uv tool install --editable .
```

## License

Copyright (C) 2026 Paul Payne. Licensed under the GNU AGPLv3 — see [LICENSE](LICENSE).
