#!/usr/bin/env python3
"""
plaud-sync: Sync Plaud recordings from Android device to local directory

Syncs audio recordings from the Plaud app on a connected Android device
to a local directory using ADB.

Usage: plaud-sync [options]

Examples:
  plaud-sync                    # Sync to default directory (/data/recordings/plaud)
  plaud-sync -o ~/plaud         # Sync to custom directory
  plaud-sync --dry-run          # Show what would be synced without copying
  plaud-sync --list             # List recordings on device
"""

import sys
import os
import json
import argparse
import subprocess
import logging
from pathlib import Path
from datetime import datetime

# Constants
DEFAULT_OUTPUT_DIR = "/data/recordings/plaud/raw"
PLAUD_APP_PATH = "/sdcard/Android/data/ai.plaud.android.plaud/files"
SYNC_STATE_FILE = ".plaud-sync-state.json"
AUDIO_EXTENSIONS = {".mp3", ".ogg", ".wav", ".m4a"}

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("plaud-sync")


def check_adb():
    """Check if ADB is installed and a device is connected."""
    try:
        result = subprocess.run(
            ["adb", "devices"], check=True, capture_output=True, text=True
        )
        lines = result.stdout.strip().split("\n")[1:]
        devices = [l.split("\t")[0] for l in lines if "\tdevice" in l]
        
        if not devices:
            logger.error("No authorized Android device connected")
            return None
        
        if len(devices) > 1:
            logger.warning(f"Multiple devices connected: {devices}. Using first one.")
        
        return devices[0]
    except FileNotFoundError:
        logger.error("ADB not found. Please install Android Debug Bridge.")
        return None
    except subprocess.CalledProcessError as e:
        logger.error(f"ADB error: {e}")
        return None


def find_plaud_recordings(device):
    """Find all Plaud audio recordings on the device."""
    adb_cmd = ["adb", "-s", device]
    recordings = []
    
    # Find all audio files in Plaud directory
    find_cmd = adb_cmd + [
        "shell",
        f"find {PLAUD_APP_PATH} -type f \\( -name '*.mp3' -o -name '*.ogg' -o -name '*.wav' -o -name '*.m4a' \\) 2>/dev/null"
    ]
    
    result = subprocess.run(find_cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        logger.warning(f"Could not search Plaud directory: {result.stderr}")
        return recordings
    
    for line in result.stdout.strip().split("\n"):
        path = line.strip()
        if not path:
            continue
        
        # Skip .oggpa files (paired metadata files)
        if path.endswith(".oggpa"):
            continue
        
        # Get file info
        stat_cmd = adb_cmd + ["shell", f"stat -c '%s %Y' '{path}'"]
        stat_result = subprocess.run(stat_cmd, capture_output=True, text=True)
        
        if stat_result.returncode == 0:
            parts = stat_result.stdout.strip().split()
            if len(parts) >= 2:
                size = int(parts[0])
                mtime = int(parts[1])
                recordings.append({
                    "path": path,
                    "size": size,
                    "mtime": mtime,
                    "filename": os.path.basename(path)
                })
    
    return recordings


def load_sync_state(output_dir):
    """Load the sync state file to track what's been synced."""
    state_file = os.path.join(output_dir, SYNC_STATE_FILE)
    if os.path.exists(state_file):
        try:
            with open(state_file, "r") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Could not load sync state: {e}")
    return {"synced": {}}


def save_sync_state(output_dir, state):
    """Save the sync state file."""
    state_file = os.path.join(output_dir, SYNC_STATE_FILE)
    try:
        with open(state_file, "w") as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        logger.warning(f"Could not save sync state: {e}")


def sync_recordings(device, recordings, output_dir, dry_run=False):
    """Sync recordings to local directory."""
    os.makedirs(output_dir, exist_ok=True)
    
    state = load_sync_state(output_dir)
    synced = state.get("synced", {})
    
    adb_cmd = ["adb", "-s", device]
    new_count = 0
    skipped_count = 0
    
    for rec in recordings:
        path = rec["path"]
        filename = rec["filename"]
        size = rec["size"]
        mtime = rec["mtime"]
        
        # Create a unique key for this file
        key = f"{filename}_{size}_{mtime}"
        
        # Skip if already synced
        if key in synced:
            skipped_count += 1
            continue
        
        # Determine output filename with timestamp prefix for sorting
        timestamp = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d_%H%M%S")
        ext = os.path.splitext(filename)[1]
        output_filename = f"{timestamp}_{filename}"
        output_path = os.path.join(output_dir, output_filename)
        
        # Handle duplicates
        counter = 1
        while os.path.exists(output_path):
            output_filename = f"{timestamp}_{counter}_{filename}"
            output_path = os.path.join(output_dir, output_filename)
            counter += 1
        
        if dry_run:
            logger.info(f"Would sync: {filename} -> {output_filename} ({size / 1024:.1f} KB)")
        else:
            logger.info(f"Syncing: {filename} -> {output_filename}")
            pull_cmd = adb_cmd + ["pull", path, output_path]
            result = subprocess.run(pull_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                synced[key] = {
                    "local_path": output_path,
                    "synced_at": datetime.now().isoformat(),
                    "original_path": path
                }
                new_count += 1
            else:
                logger.error(f"Failed to sync {filename}: {result.stderr}")
    
    if not dry_run:
        state["synced"] = synced
        state["last_sync"] = datetime.now().isoformat()
        save_sync_state(output_dir, state)
    
    return new_count, skipped_count


def list_recordings(recordings):
    """List all recordings found on device."""
    if not recordings:
        print("No recordings found on device.")
        return
    
    print(f"\nFound {len(recordings)} recording(s):\n")
    print(f"{'Date':<20} {'Size':>10} {'Filename':<40}")
    print("-" * 72)
    
    for rec in sorted(recordings, key=lambda r: r["mtime"], reverse=True):
        date = datetime.fromtimestamp(rec["mtime"]).strftime("%Y-%m-%d %H:%M:%S")
        size = f"{rec['size'] / 1024:.1f} KB"
        print(f"{date:<20} {size:>10} {rec['filename']:<40}")


def main():
    parser = argparse.ArgumentParser(
        description="Sync Plaud recordings from Android device",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("\n\n", 1)[1] if __doc__ else "",
    )
    parser.add_argument(
        "-o", "--output",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR})"
    )
    parser.add_argument(
        "-n", "--dry-run",
        action="store_true",
        help="Show what would be synced without copying"
    )
    parser.add_argument(
        "-l", "--list",
        action="store_true",
        help="List recordings on device and exit"
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose output"
    )
    parser.add_argument(
        "--version",
        action="version",
        version="plaud-sync 0.1.0"
    )
    args = parser.parse_args()
    
    if args.verbose:
        logger.setLevel(logging.DEBUG)
    
    # Check for connected device
    device = check_adb()
    if not device:
        return 1
    
    logger.info(f"Connected to device: {device}")
    
    # Find recordings
    logger.info("Scanning for Plaud recordings...")
    recordings = find_plaud_recordings(device)
    
    if not recordings:
        logger.info("No Plaud recordings found on device.")
        return 0
    
    logger.info(f"Found {len(recordings)} recording(s) on device")
    
    # List mode
    if args.list:
        list_recordings(recordings)
        return 0
    
    # Sync mode
    output_dir = os.path.expanduser(args.output)
    new_count, skipped_count = sync_recordings(
        device, recordings, output_dir, dry_run=args.dry_run
    )
    
    if args.dry_run:
        logger.info(f"Dry run complete: {new_count} new, {skipped_count} already synced")
    else:
        logger.info(f"Sync complete: {new_count} new, {skipped_count} already synced")
        logger.info(f"Recordings saved to: {output_dir}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
