#!/usr/bin/env python3
"""Reads a single build setting from an Xcode project.

Supports both project file formats:
- project.xcproj (JSON-based format, Xcode 27+): resolves target and
  configuration specific values ("KEY[config=Name]").
- project.pbxproj (legacy property list format): uses the last assignment in
  the file.

Prints the value to stdout. Exits with a non-zero code and a message on stderr
if the value cannot be determined unambiguously.
"""

import argparse
import json
import os
import re
import sys

JSON_PROJECT_FILE_NAME = "project.xcproj"
LEGACY_PROJECT_FILE_NAME = "project.pbxproj"
INFO_PLIST_SETTING = "INFOPLIST_FILE"


class ResolveError(Exception):
    pass


# MARK: - Project file detection

def locate_project_file(project_path):
    """Returns (format, file path) for an .xcodeproj directory or a project file."""
    if os.path.isfile(project_path):
        file_name = os.path.basename(project_path)
        if file_name == JSON_PROJECT_FILE_NAME:
            return "json", project_path
        if file_name == LEGACY_PROJECT_FILE_NAME:
            return "pbxproj", project_path
        raise ResolveError(f"Unknown project file: {project_path}")

    json_file = os.path.join(project_path, JSON_PROJECT_FILE_NAME)
    if os.path.isfile(json_file):
        return "json", json_file

    legacy_file = os.path.join(project_path, LEGACY_PROJECT_FILE_NAME)
    if os.path.isfile(legacy_file):
        return "pbxproj", legacy_file

    raise ResolveError(
        f"Neither {JSON_PROJECT_FILE_NAME} nor {LEGACY_PROJECT_FILE_NAME} found in {project_path}"
    )


# MARK: - Legacy format (project.pbxproj)

def read_legacy_setting(project_file, setting_name):
    assignment = re.compile(r"^\s*\"?" + re.escape(setting_name) + r"\"?\s*=\s*(.*?);\s*$")
    last_value = None
    with open(project_file, encoding="utf-8") as file:
        for line in file:
            match = assignment.match(line)
            if match:
                last_value = match.group(1).strip().strip('"')

    if not last_value:
        raise ResolveError(f"{setting_name} not found in {project_file}")
    return last_value


# MARK: - JSON format (project.xcproj)

def strip_comments_and_trailing_commas(text):
    """Converts the lenient project.xcproj syntax into strict JSON.

    The format allows // and /* */ comments as well as trailing commas, which the
    standard json module rejects. String contents are left untouched.
    """
    without_comments = []
    index = 0
    length = len(text)
    is_inside_string = False

    while index < length:
        character = text[index]
        if is_inside_string:
            without_comments.append(character)
            if character == "\\" and index + 1 < length:
                without_comments.append(text[index + 1])
                index += 2
                continue
            if character == '"':
                is_inside_string = False
            index += 1
        elif character == '"':
            is_inside_string = True
            without_comments.append(character)
            index += 1
        elif text.startswith("//", index):
            line_end = text.find("\n", index)
            index = length if line_end == -1 else line_end
        elif text.startswith("/*", index):
            comment_end = text.find("*/", index + 2)
            if comment_end == -1:
                raise ResolveError("Unterminated block comment in project file")
            index = comment_end + 2
        else:
            without_comments.append(character)
            index += 1

    cleaned = []
    is_inside_string = False
    source = "".join(without_comments)
    index = 0
    length = len(source)

    while index < length:
        character = source[index]
        if is_inside_string:
            cleaned.append(character)
            if character == "\\" and index + 1 < length:
                cleaned.append(source[index + 1])
                index += 2
                continue
            if character == '"':
                is_inside_string = False
        elif character == '"':
            is_inside_string = True
            cleaned.append(character)
        elif character == ",":
            next_index = index + 1
            while next_index < length and source[next_index].isspace():
                next_index += 1
            is_trailing_comma = next_index < length and source[next_index] in "}]"
            if not is_trailing_comma:
                cleaned.append(character)
        else:
            cleaned.append(character)
        index += 1

    return "".join(cleaned)


def load_json_project(project_file):
    with open(project_file, encoding="utf-8") as file:
        text = file.read()
    try:
        return json.loads(strip_comments_and_trailing_commas(text))
    except json.JSONDecodeError as error:
        raise ResolveError(f"Could not parse {project_file}: {error}") from error


def configuration_names(project):
    names = []
    for configuration in project.get("configurations", []):
        names.append(configuration if isinstance(configuration, str) else configuration.get("name"))
    return names


def has_base_configuration_files(project):
    configurations = list(project.get("configurations", []))
    for target in project.get("targets", []):
        configurations.extend(target.get("specialized-configurations", []))
    return any(isinstance(configuration, dict) and configuration.get("file") for configuration in configurations)


def lookup(build_settings, setting_name, configuration):
    """Returns the value for one settings level, preferring the configuration specific key."""
    conditional_key = f"{setting_name}[config={configuration}]"
    if conditional_key in build_settings:
        return build_settings[conditional_key]
    return build_settings.get(setting_name)


def resolve_for_target(project, target, setting_name, configuration):
    target_value = lookup(target.get("build-settings", {}), setting_name, configuration)
    if target_value is not None:
        return target_value
    return lookup(project.get("build-settings", {}), setting_name, configuration)


def normalized_path(path):
    path = path.replace("$(SRCROOT)/", "").replace("${SRCROOT}/", "")
    return os.path.normpath(path)


def target_for_info_plist(project, info_plist_path, source_root, configuration):
    relative_info_plist = normalized_path(os.path.relpath(os.path.abspath(info_plist_path), source_root))
    matching_targets = []
    for target in project.get("targets", []):
        info_plist_setting = resolve_for_target(project, target, INFO_PLIST_SETTING, configuration)
        if isinstance(info_plist_setting, str) and normalized_path(info_plist_setting) == relative_info_plist:
            matching_targets.append(target)
    return matching_targets[0] if len(matching_targets) == 1 else None


def validated_value(value, setting_name, origin):
    if isinstance(value, list):
        raise ResolveError(f"{setting_name} in {origin} is a list, expected a single value")
    if "$(" in value or "${" in value:
        raise ResolveError(
            f"{setting_name} in {origin} references other build settings ({value}), which this step does not resolve"
        )
    return value


def read_json_setting(project_file, setting_name, configuration, target_name, info_plist_path):
    project = load_json_project(project_file)
    available_configurations = configuration_names(project)
    selected_configuration = configuration or project.get("default-configuration")

    if selected_configuration not in available_configurations:
        raise ResolveError(
            f"Configuration '{selected_configuration}' not found. Available: {', '.join(available_configurations)}"
        )

    targets = project.get("targets", [])
    source_root = os.path.dirname(os.path.dirname(os.path.abspath(project_file)))
    selected_target = None

    if target_name:
        selected_target = next((target for target in targets if target.get("name") == target_name), None)
        if selected_target is None:
            target_names = ", ".join(target.get("name", "?") for target in targets)
            raise ResolveError(f"Target '{target_name}' not found. Available: {target_names}")
    elif info_plist_path:
        selected_target = target_for_info_plist(project, info_plist_path, source_root, selected_configuration)

    if selected_target is not None:
        origin = f"target '{selected_target.get('name')}' ({selected_configuration})"
        value = resolve_for_target(project, selected_target, setting_name, selected_configuration)
        if value is None:
            raise ResolveError(not_found_message(project, setting_name, origin))
        log(f"Using {origin}")
        return validated_value(value, setting_name, origin)

    values_by_target = {}
    for target in targets:
        value = resolve_for_target(project, target, setting_name, selected_configuration)
        if value is not None:
            values_by_target[target.get("name", "?")] = value
    if not targets:
        project_value = lookup(project.get("build-settings", {}), setting_name, selected_configuration)
        if project_value is not None:
            values_by_target["<project>"] = project_value

    distinct_values = {json.dumps(value) for value in values_by_target.values()}
    if not distinct_values:
        raise ResolveError(not_found_message(project, setting_name, f"configuration '{selected_configuration}'"))
    if len(distinct_values) > 1:
        details = ", ".join(f"{name}={value}" for name, value in values_by_target.items())
        raise ResolveError(f"{setting_name} differs between targets ({details}). Set the 'target' input.")

    origin = f"all targets ({selected_configuration})"
    log(f"Using {origin}")
    return validated_value(next(iter(values_by_target.values())), setting_name, origin)


def not_found_message(project, setting_name, origin):
    message = f"{setting_name} not found for {origin}"
    if has_base_configuration_files(project):
        message += ". Note: values from .xcconfig files are not evaluated by this step"
    return message


# MARK: - Entry point

def log(message):
    print(message, file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", required=True, help="Path to the .xcodeproj or the project file")
    parser.add_argument("--setting", required=True, help="Build setting name, e.g. MARKETING_VERSION")
    parser.add_argument("--configuration", default="", help="Build configuration (JSON format only)")
    parser.add_argument("--target", default="", help="Target name (JSON format only)")
    parser.add_argument("--info-plist", default="", help="Info.plist used to detect the target (JSON format only)")
    arguments = parser.parse_args()

    try:
        project_format, project_file = locate_project_file(arguments.project)
        log(f"Project file: {project_file} ({project_format})")
        if project_format == "json":
            value = read_json_setting(
                project_file, arguments.setting, arguments.configuration, arguments.target, arguments.info_plist
            )
        else:
            value = read_legacy_setting(project_file, arguments.setting)
    except ResolveError as error:
        log(f"Error: {error}")
        return 1

    print(value)
    return 0


if __name__ == "__main__":
    sys.exit(main())
