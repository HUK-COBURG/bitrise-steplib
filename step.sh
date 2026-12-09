#!/usr/bin/env bash
set -euo pipefail

project_path="${project_path:-}"
info_plist_path="${info_plist_path:-}"
target="${target:-}"
configuration="${configuration:-}"

reference_pattern='^\$[({]([A-Za-z0-9_]+)[)}]$'
safe_value_pattern='^[A-Za-z0-9][A-Za-z0-9._+~-]{0,127}$'
build_settings=""

fail() {
  echo "Error: $*" >&2
  exit 1
}

find_info_plist() {
  grep -rl 'LaunchScreen' --include 'Info.plist' \
    --exclude-dir 'Carthage' --exclude-dir 'Pods' --exclude-dir '.build' --exclude-dir '.git' . 2>/dev/null |
    sed -e 's|^\./||' | sort | head -n 1 || true
}

find_xcodeproj() {
  find . -maxdepth 1 -name '*.xcodeproj' -not -path './.*' | sed -e 's|^\./||' | sort | head -n 1
}

plist_value() {
  /usr/libexec/PlistBuddy -c "Print :$1" "$info_plist_path" 2>/dev/null || fail "$1 not found in $info_plist_path"
}

# Prints the value of a build setting. If the target of the Info.plist can be identified,
# only that target counts, otherwise all targets must agree.
# Exit codes: 1 = not set, 2 = targets disagree.
build_setting() {
  local info_plist_relative="${info_plist_path#./}"
  info_plist_relative="${info_plist_relative#"$PWD"/}"
  awk -v key="$1" -v wanted="$info_plist_relative" '
    function normalize(path) {
      sub(/^\$[({]SRCROOT[)}]\//, "", path)
      sub(/^\.\//, "", path)
      return path
    }
    /^Build settings for action/ { block++; next }
    {
      line = $0
      sub(/^ +/, "", line)
      separator = index(line, " = ")
      if (!block || !separator) next
      name = substr(line, 1, separator - 1)
      value = substr(line, separator + 3)
      if (name == "INFOPLIST_FILE") plist[block] = normalize(value)
      if (name == key) values[block] = value
    }
    END {
      for (b = 1; b <= block; b++) {
        if (!(b in values)) continue
        all[values[b]] = 1
        if (plist[b] == wanted) matching[values[b]] = 1
      }
      count = 0
      for (v in matching) { count++; chosen = v }
      if (count == 0) for (v in all) { count++; chosen = v }
      if (count == 0) exit 1
      if (count > 1) exit 2
      print chosen
    }
  ' <<<"$build_settings"
}

resolve() {
  local value="$1"
  if [[ "$value" =~ $reference_pattern ]]; then
    local name="${BASH_REMATCH[1]}"
    local status=0
    local resolved
    resolved="$(build_setting "$name")" || status=$?
    case "$status" in
      0) value="$resolved" ;;
      2) fail "$name differs between targets, set the 'target' input" ;;
      *) fail "$name is not set in $project_path" ;;
    esac
  fi
  echo "$value"
}

validate() {
  [[ "$2" =~ $safe_value_pattern ]] || fail "$1 is empty or has an unsupported value"
}

if [[ -z "$info_plist_path" ]]; then
  info_plist_path="$(find_info_plist)"
  [[ -n "$info_plist_path" ]] || fail "info_plist_path is empty and no Info.plist was found"
  echo "Info.plist: $info_plist_path"
fi
[[ -f "$info_plist_path" ]] || fail "Info.plist not found at $info_plist_path"

short_version_string="$(plist_value CFBundleShortVersionString)"
bundle_version="$(plist_value CFBundleVersion)"

if [[ "$short_version_string" =~ $reference_pattern || "$bundle_version" =~ $reference_pattern ]]; then
  if [[ -z "$project_path" ]]; then
    project_path="$(find_xcodeproj)"
    [[ -n "$project_path" ]] || fail "project_path is empty and no .xcodeproj was found"
    echo "Xcode project: $project_path"
  fi

  if [[ -n "$target" ]]; then
    scope=(-target "$target")
  else
    scope=(-alltargets)
  fi
  xcodebuild_arguments=(-project "$project_path" "${scope[@]}" -showBuildSettings)
  [[ -z "$configuration" ]] || xcodebuild_arguments+=(-configuration "$configuration")
  build_settings="$(xcodebuild "${xcodebuild_arguments[@]}")"

  if [[ -n "$configuration" && "$(build_setting CONFIGURATION || true)" != "$configuration" ]]; then
    fail "Configuration '$configuration' not found in $project_path"
  fi
fi

project_version="$(resolve "$short_version_string")"
project_build="$(resolve "$bundle_version")"
validate XBV_PROJECT_VERSION "$project_version"
validate XBV_PROJECT_BUILD "$project_build"

echo "XBV_PROJECT_VERSION: $project_version"
echo "XBV_PROJECT_BUILD: $project_build"

if command -v envman >/dev/null 2>&1; then
  envman add --key XBV_PROJECT_VERSION --value "$project_version"
  envman add --key XBV_PROJECT_BUILD --value "$project_build"
else
  echo "envman not available, outputs were not exported (local run)"
fi
