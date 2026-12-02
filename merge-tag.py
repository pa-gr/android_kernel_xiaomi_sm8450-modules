#!/usr/bin/env python3

"""
SPDX-FileCopyrightText: 2024 Adithya R
SPDX-License-Identifier: MIT
"""

import requests
import subprocess
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET

if len(sys.argv) != 2:
    print("Usage:\n\t./merge-tag.py <tag>")
    sys.exit(1)

tag = sys.argv[1]

modules = {
    "audio-kernel": "https://git.codelinaro.org/clo/la/platform/vendor/qcom/opensource/audio-kernel-ar",
    "camera-kernel": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/camera-kernel",
    "cvp-kernel": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/cvp-kernel",
    "dataipa": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/dataipa",
    "datarmnet": "https://git.codelinaro.org/clo/la/platform/vendor/qcom/opensource/datarmnet",
    "datarmnet-ext": "https://git.codelinaro.org/clo/la/platform/vendor/qcom/opensource/datarmnet-ext",
    "display-drivers": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/display-drivers",
    "eva-kernel": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/eva-kernel",
    "mmrm-driver": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/mmrm-driver",
    "video-driver": "https://git.codelinaro.org/clo/la/platform/vendor/opensource/video-driver",
    "wlan/fw-api": "https://git.codelinaro.org/clo/la/platform/vendor/qcom-opensource/wlan/fw-api",
    "wlan/qca-wifi-host-cmn": "https://git.codelinaro.org/clo/la/platform/vendor/qcom-opensource/wlan/qca-wifi-host-cmn",
    "wlan/qcacld-3.0": "https://git.codelinaro.org/clo/la/platform/vendor/qcom-opensource/wlan/qcacld-3.0",
}

# These are in a separate manifest
separated_techpacks = {
    "camera-kernel": "camera",
    "display-drivers": "display",
    "mmrm-driver": "video",
    "video-driver": "video",
}

# Raw file URL via the GitLab API: the /-/raw/ web route is aggressively
# rate-limited (HTTP 429) for non-browser clients, the API is not
def raw_url(project, file, ref="release"):
    project = urllib.parse.quote(project, safe="")
    file = urllib.parse.quote(file, safe="")
    return f"https://git.codelinaro.org/api/v4/projects/{project}/repository/files/{file}/raw?ref={ref}"

# GET with retries for transient errors
def fetch(url, retries=6):
    for attempt in range(retries):
        response = requests.get(url)
        if response.status_code not in (429, 500, 502, 503, 504):
            break
        delay = int(response.headers.get("Retry-After", 0)) or 10 * (attempt + 1)
        print(f"HTTP {response.status_code} from server, retrying in {delay}s...")
        time.sleep(delay)
    if response.status_code != 200:
        print(f"HTTP {response.status_code} for {url}")
    return response

# Input revision from user - fallback
# for that facepalm moment when they forget to release a manifest xml
def get_revision_from_user():
    i = input("Enter custom tag or revision to proceed, or s to skip: ")
    return None if i.casefold() == 's' else i

# Parses the module revision from a vendor manifest
def get_revision_from_manifest(tag, path, techpack=None):
    if techpack is None:
        root = manifest_root
    else:
        response = fetch(raw_url(f"clo/la/techpack/{techpack}/manifest", f"{tag}.xml"))
        if response.status_code != 200:
            print("Failed to load", techpack, "manifest!")
            return get_revision_from_user()
        root = ET.fromstring(response.content)

    for project in root.findall('project'):
        repo_path = project.get('path')
        if repo_path is not None and repo_path.endswith(path):
            return project.get('revision')

    if techpack is None:
        print("Failed to obtain revision from vendor manifest!")
    else:
        print("Failed to obtain revision from", techpack, "techpack manifest!")

    return get_revision_from_user()

# Obtains the tag for the given techpack manifest from vendor manifest
def get_techpack_tag(techpack):
    refs = manifest_root.find('refs')
    if refs is not None:
        for image in refs:
            project = image.get('project')
            if project == "techpack/" + techpack + "/manifest":
                return image.get('tag')

    print("Failed to obtain", techpack, "techpack tag from manifest!")

# Returns (actual_revision, display_revision)
def get_revision(path):
    if path in separated_techpacks.keys():
        techpack = separated_techpacks.get(path)
        tp_tag = get_techpack_tag(techpack)
        if tp_tag is not None:
            print("Techpack tag:", tp_tag)
            return (get_revision_from_manifest(tp_tag, path, techpack), tp_tag)
    else:
        return (get_revision_from_manifest(tag, path), tag)

# HERE IT BEGINS
response = fetch(raw_url("clo/la/la/vendor/manifest", f"{tag}.xml"))
if response.status_code != 200:
    print("Failed to load vendor manifest!")
    sys.exit(1)

# print(response.content)
manifest_root = ET.fromstring(response.content)

for path, url in modules.items():
    print("\nMerging", path)

    revs = get_revision(path)
    if revs is None:
        print("Failed to obtain revision, bailing!")
        continue

    rev, display_rev = revs
    if rev is None:
        print("No revision obtained, skipping!")
        continue

    print("URL:", url)
    print("Revision:", rev)

    commit_msg = f"{path}: Merge tag \'{display_rev}\'"
    if display_rev != tag:
        commit_msg += f"\n\nFrom vendor tag: \'{tag}\'"

    try:
        subprocess.run([
            "git",
            "fetch",
            url,
            rev
        ], check=True)
        subprocess.run([
            "git",
            "merge",
            "FETCH_HEAD",
            "-Xsubtree=qcom/opensource/" + path,
            "-m",
            commit_msg,
            "--log=100"
        ], check=True)
    except subprocess.CalledProcessError as e:
        print("Failed to merge!")
        break

    print("Succesfully merged!")
