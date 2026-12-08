# Get Xcode project version
This step reads the version and build number of an Xcode project and exports them as `XBV_PROJECT_VERSION` and `XBV_PROJECT_BUILD`. It supports the JSON project format (`project.xcproj`, Xcode 27+) as well as the legacy format (`project.pbxproj`).

## Usage

```yaml
- git::https://github.com/HUK-COBURG/bitrise-steplib.git@get-xcode-project-version:
    title: Get Xcode project version
    inputs:
      - info_plist_path: $INFO_PLIST_PATH
      - project_path: $BITRISE_PROJECT_PATH
      - configuration: $XCODE_BUILD_CONFIGURATION # optional
```

## How it works

1. `CFBundleShortVersionString` and `CFBundleVersion` are read from the Info.plist.
2. If a value is a build setting reference (`$(NAME)` or `${NAME}`), `NAME` is read from the Xcode project. Literal values are used as they are.
3. The project file format is detected automatically:
   - **`project.xcproj` (JSON):** Target values take precedence over project values, and configuration specific values (`NAME[config=…]`) take precedence over general values. The target is selected via `target` or via the `INFOPLIST_FILE` that matches `info_plist_path`. If no target matches, all targets must have the same value. Without `configuration`, the project's `default-configuration` is used.
   - **`project.pbxproj`:** The last assignment in the file is used.

## Inputs

| Input | Required | Description |
|---|---|---|
| `project_path` | no | Path to the `.xcodeproj`. If not set, the first `.xcodeproj` in the working directory is used. |
| `info_plist_path` | no | Path to the Info.plist. If not set, an Info.plist containing `LaunchScreen` is searched for. |
| `configuration` | no | Build configuration, only used for `project.xcproj`. |
| `target` | no | Target name, only used for `project.xcproj`. |

## Outputs

| Output | Description |
|---|---|
| `XBV_PROJECT_VERSION` | Project version (`CFBundleShortVersionString`), e.g. `1.3.9` |
| `XBV_PROJECT_BUILD` | Build number (`CFBundleVersion`), e.g. `85` |

## Limitations

- Values from `.xcconfig` files are not evaluated.
- Nested references (e.g. `MARKETING_VERSION = $(BASE_VERSION)`) and `$(inherited)` are not resolved. The step fails with a message in that case.
- Conditions other than `[config=…]` (e.g. `[sdk=…]`) are ignored.

## Requirements

macOS with `python3` and `/usr/libexec/PlistBuddy`. Both are available on the Bitrise Xcode stacks.

## Running locally

Run the step from the root of the app repository:

```sh
project_path=MyApp.xcodeproj info_plist_path=MyApp/Info.plist bash /path/to/bitrise-steplib/step.sh
```

Without `envman`, the step only prints the values and does not export them.
