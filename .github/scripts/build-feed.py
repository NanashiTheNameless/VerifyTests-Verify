"""Builds a static NuGet v3 feed from this repository's GitHub Releases.

The feed holds only metadata: a service index and one registration index per package. Each
package's download link points at the .nupkg attached to its GitHub Release, so the site never
stores packages and stays small however many builds are released.

Usage: build-feed.py <releases.json> <feed base url> <output directory>

releases.json is the output of `gh api --paginate --slurp repos/<owner>/<repo>/releases`.
"""

import json
import re
import sys
from pathlib import Path

# Fork builds are tagged v<major>.<minor>.<patch>.<build>.
TAG = re.compile(r"^v(\d+\.\d+\.\d+\.\d+)$")


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def collect(releases):
    """Maps lower-cased package id to {"id", "versions": {version: download url}}."""
    packages = {}
    for page in releases:
        for release in page if isinstance(page, list) else [page]:
            if release.get("draft"):
                continue
            match = TAG.match(release.get("tag_name", ""))
            if not match:
                continue
            version = match.group(1)
            suffix = f".{version}.nupkg"
            for asset in release.get("assets", []):
                name = asset["name"]
                if not name.endswith(suffix):
                    continue
                package_id = name[: -len(suffix)]
                entry = packages.setdefault(package_id.lower(), {"id": package_id, "versions": {}})
                entry["versions"][version] = asset["browser_download_url"]
    return packages


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def build(releases, base_url, output):
    base_url = base_url.rstrip("/") + "/"
    registration_base = f"{base_url}registration/"
    packages = collect(releases)

    # NuGet clients look for one of these type names; listing all of them covers old and new ones.
    registration_types = [
        "RegistrationsBaseUrl",
        "RegistrationsBaseUrl/3.0.0-beta",
        "RegistrationsBaseUrl/3.0.0-rc",
        "RegistrationsBaseUrl/3.4.0",
        "RegistrationsBaseUrl/3.6.0",
        "RegistrationsBaseUrl/Versioned",
    ]
    write_json(output / "index.json", {
        "version": "3.0.0",
        "resources": [{"@id": registration_base, "@type": kind} for kind in registration_types],
    })

    for lower_id, entry in packages.items():
        package_base = f"{registration_base}{lower_id}/"
        versions = sorted(entry["versions"], key=version_key)
        leaves = []
        for version in versions:
            leaf_url = f"{package_base}{version}.json"
            content = entry["versions"][version]
            leaves.append({
                "@id": leaf_url,
                "@type": "Package",
                "packageContent": content,
                "catalogEntry": {
                    "@id": leaf_url,
                    "@type": "PackageDetails",
                    "id": entry["id"],
                    "version": version,
                    "listed": True,
                    "packageContent": content,
                },
            })
            write_json(output / "registration" / lower_id / f"{version}.json", {
                "@id": leaf_url,
                "listed": True,
                "packageContent": content,
                "registration": f"{package_base}index.json",
            })
        index_url = f"{package_base}index.json"
        write_json(output / "registration" / lower_id / "index.json", {
            "@id": index_url,
            "count": 1,
            "items": [{
                "@id": f"{index_url}#page/{versions[0]}/{versions[-1]}",
                "@type": "catalog:CatalogPage",
                "count": len(leaves),
                "lower": versions[0],
                "upper": versions[-1],
                "items": leaves,
            }],
        })

    print(f"Feed: {len(packages)} packages, "
          f"{sum(len(e['versions']) for e in packages.values())} versions")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    releases_path, feed_url, output_dir = sys.argv[1:]
    build(json.loads(Path(releases_path).read_text(encoding="utf-8")), feed_url, Path(output_dir))
