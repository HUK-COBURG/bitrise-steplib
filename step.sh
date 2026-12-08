#!/usr/bin/env bash
set -euo pipefail

# Exports:
#   XBV_PROJECT_VERSION -> CFBundleShortVersionString
#   XBV_PROJECT_BUILD   -> CFBundleVersion
#
# Values that reference a build setting in the Info.plist (e.g. $(MARKETING_VERSION))
# are resolved from the Xcode project. Both project.xcproj (JSON) and
# project.pbxproj are supported.

STEP_DIRECTORY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLIST_BUDDY="/usr/libexec/PlistBuddy"

project_path="${project_path:-}"
info_plist_path="${info_plist_path:-}"
configuration="${configuration:-}"
target="${target:-}"

fail() {
  echo "Error: $*" >&2
  exit 1
}

find_info_plist() {
  grep -rl 'LaunchScreen' --include 'Info.plist' \
    --exclude-dir 'Carthage' --exclude-dir 'Pods' --exclude-dir '.build' --exclude-dir '.git' . 2>/dev/null |
    sed -e 's|^\./||' |
    sort |
    head -n 1 || true
}

find_xcodeproj() {
  find . -maxdepth 1 -name '*.xcodeproj' -not -path './.*' |
    sed -e 's|^\./||' |
    sort |
    head -n 1
}

read_plist_value() {
  local key="$1"
  "$PLIST_BUDDY" -c "Print :$key" "$info_plist_path" 2>/dev/null || fail "$key not found in $info_plist_path"
}

referenced_setting_name() {
  local value="$1"
  if [[ "$value" =~ ^\$[\(\{]([A-Za-z0-9_]+)[\)\}]$ ]]; then
    echo "${BASH_REMATCH[1]}"
  fi
}

resolve_value() {
  local key="$1"
  local value="$2"
  local setting_name
  setting_name="$(referenced_setting_name "$value")"

  if [[ -z "$setting_name" ]]; then
    if [[ "$value" == *'$('* || "$value" == *'${'* ]]; then
      fail "$key in $info_plist_path ($value) must be a literal or a single build setting reference"
    fi
    echo "$value"
    return
  fi

  if [[ -z "$project_path" ]]; then
    project_path="$(find_xcodeproj)"
    [[ -n "$project_path" ]] || fail "project_path is empty and no .xcodeproj was found"
    echo "Xcode project: $project_path" >&2
  fi

  echo "$key references $setting_name" >&2
  python3 "$STEP_DIRECTORY/read_build_setting.py" \
    --project "$project_path" \
    --setting "$setting_name" \
    --configuration "$configuration" \
    --target "$target" \
    --info-plist "$info_plist_path" ||
    fail "Could not read $setting_name from $project_path"
}

if [[ -z "$info_plist_path" ]]; then
  info_plist_path="$(find_info_plist)"
  [[ -n "$info_plist_path" ]] || fail "info_plist_path is empty and no Info.plist was found"
  echo "Info.plist: $info_plist_path"
fi
[[ -f "$info_plist_path" ]] || fail "Info.plist not found at $info_plist_path"

short_version_string="$(read_plist_value CFBundleShortVersionString)"
bundle_version="$(read_plist_value CFBundleVersion)"

project_version="$(resolve_value CFBundleShortVersionString "$short_version_string")"
project_build="$(resolve_value CFBundleVersion "$bundle_version")"

[[ -n "$project_version" ]] || fail "XBV_PROJECT_VERSION is empty"
[[ -n "$project_build" ]] || fail "XBV_PROJECT_BUILD is empty"

echo "XBV_PROJECT_VERSION: $project_version"
echo "XBV_PROJECT_BUILD: $project_build"

if command -v envman >/dev/null 2>&1; then
  envman add --key XBV_PROJECT_VERSION --value "$project_version"
  envman add --key XBV_PROJECT_BUILD --value "$project_build"
else
  echo "envman not available, outputs were not exported (local run)"
fi
