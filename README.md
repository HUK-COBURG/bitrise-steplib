# Get Xcode project version
This step reads the version and build number of an Xcode project and exports them as `XBV_PROJECT_VERSION` and `XBV_PROJECT_BUILD`. It works with every project file format Xcode supports, including the JSON format (`project.xcproj`, Xcode 27+).

## Usage

```yaml
- git::https://github.com/HUK-COBURG/bitrise-steplib.git@get-xcode-project-version:
    title: Get Xcode project version
    inputs:
      - project_path: $BITRISE_PROJECT_PATH
      - info_plist_path: $INFO_PLIST_PATH
      - target: MyApp # optional
      - configuration: Release # optional
```

## How it works

1. `CFBundleShortVersionString` and `CFBundleVersion` are read from the Info.plist. Literal values are used as they are.
2. If a value is a build setting reference (`$(NAME)` or `${NAME}`), it is resolved with `xcodebuild -showBuildSettings`. This includes `.xcconfig` files, inheritance and nested references. `xcodebuild` is only called if a reference has to be resolved.
3. Without `target`, the step uses the target whose `INFOPLIST_FILE` matches `info_plist_path`. If no target matches, all targets must have the same value, otherwise the step fails and asks for `target`.

## Inputs

| Input | Required | Description |
|---|---|---|
| `project_path` | no | Path to the `.xcodeproj`. If not set, the first `.xcodeproj` in the working directory is used. |
| `info_plist_path` | no | Path to the Info.plist. If not set, an Info.plist containing `LaunchScreen` is searched for. |
| `target` | no | Target used to resolve build settings. |
| `configuration` | no | Build configuration used to resolve build settings. Without it, Xcode uses the default configuration. The step fails if the configuration does not exist. |

## Outputs

| Output | Description |
|---|---|
| `XBV_PROJECT_VERSION` | Project version (`CFBundleShortVersionString`), e.g. `1.3.9` |
| `XBV_PROJECT_BUILD` | Build number (`CFBundleVersion`), e.g. `85` |

## Limitations

- A value must be a literal or exactly one build setting reference. Mixed values like `v$(MARKETING_VERSION)` are rejected.
- The result must consist of letters, digits and `. _ + ~ -`, must not start with `-` and may be at most 128 characters long, because it is exported as an environment variable.
- `xcodebuild` may resolve Swift packages, which takes longer if they are not cached yet.

## Requirements

macOS with Xcode and `/usr/libexec/PlistBuddy`.

## Running locally

Run the step from the root of the app repository:

```sh
project_path=MyApp.xcodeproj info_plist_path=MyApp/Info.plist bash /path/to/bitrise-steplib/step.sh
```

Without `envman`, the step only prints the values and does not export them.
