#!/usr/bin/env python3
"""Make the two commits of a branded fork for the installed journey (#3474).

branded-journey.yml builds both commits, installs the first one from the
installer medium and updates it to the second one. The commits hold what
docs/ROLL_YOUR_OWN.md tells a fork to edit, and nothing else: tunaos.toml, the
files that `config.py generate-all` writes from it, a boot splash copied from
the tunaos theme, and a wallpaper.

  fork    the name, the addresses, one more package, the splash, the wallpaper
          and the registry of the fork
  update  the same fork after one more edit of tunaos.toml (the homepage)

The registry is one inside the CI job. Nothing here publishes an image.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "config_only_recipe", ROOT / "scripts/config-only-image-qualification.py")
RECIPE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(RECIPE)

THEME = "acmeos"
NAMESPACE = "acme"
UPDATED_HOMEPAGE = f"{RECIPE.HOMEPAGE}/second-release"
ASSETS = ROOT / "tests/fixtures/branded-journey-assets"
THEMES = Path("system_files/usr/share/plymouth/themes")
WALLPAPERS = Path("system_files/usr/share/backgrounds/tunaos")
VARIANTS = {item["family"]: item["variant"] for item in RECIPE.FAMILIES}
JourneyError = RECIPE.QualificationError
need = RECIPE.need


def fork_text(text: str, registry: str) -> str:
    """The tunaos.toml of the fork: the recipe of #3806, its theme and its registry."""
    text = RECIPE.recipe_text(text).replace(f'"{RECIPE.PLYMOUTH_THEME}"', f'"{THEME}"')
    need("\n[build.publish]\n" not in text, "tunaos.toml: [build.publish] already exists")
    return text + f'\n[build.publish]\nregistry = "{registry}"\nnamespace = "{NAMESPACE}"\n'


def update_text(text: str) -> str:
    """The later edit: a new homepage, which os-release shows as HOME_URL."""
    return RECIPE._replace_once(text, f'homepage = "{RECIPE.HOMEPAGE}"',
                                f'homepage = "{UPDATED_HOMEPAGE}"', "updated homepage")


def write_assets(root: Path, variant: str) -> list[str]:
    """Write the splash and the wallpaper of the fork; return their paths."""
    theme = root / THEMES / THEME
    need(not theme.exists(), f"{theme.relative_to(root)}: already exists")
    theme.mkdir()
    # As the guide says: copy a splash and edit it. The copy keeps the
    # password prompt of the script, which an encrypted disk needs.
    source = root / THEMES / "tunaos"
    script = (source / "tunaos.script").read_text(encoding="utf-8")
    script = RECIPE._replace_once(script, "FRAME_COUNT = 72;", "FRAME_COUNT = 1;", "splash frame count")
    script = RECIPE._replace_once(script, 'Image("fish-"', 'Image("acme-"', "splash frame name")
    (theme / f"{THEME}.script").write_text(script, encoding="utf-8")
    descriptor = (source / "tunaos.plymouth").read_text(encoding="utf-8")
    (theme / f"{THEME}.plymouth").write_text(
        descriptor.replace("themes/tunaos/tunaos.script", f"themes/{THEME}/{THEME}.script")
        .replace("themes/tunaos\n", f"themes/{THEME}\n"), encoding="utf-8")
    shutil.copyfile(ASSETS / "acme-0001.png", theme / "acme-0001.png")
    wallpaper = root / WALLPAPERS / f"{variant}.jpg"
    need(wallpaper.is_file(), f"{wallpaper.relative_to(root)}: missing in the stock tree")
    shutil.copyfile(ASSETS / "wallpaper.jpg", wallpaper)
    paths = [*theme.iterdir(), wallpaper]
    return sorted(path.relative_to(root).as_posix() for path in paths)


def commit(root: Path, message: str, allowed: set[str]) -> str:
    """Regenerate, check as `just check` does, and commit only ALLOWED paths."""
    RECIPE._generated_commands(root, "generate")
    RECIPE._generated_commands(root, "check")
    RECIPE.git(root, "add", "--all")
    changed = set(RECIPE.git(root, "diff", "--cached", "--name-only").splitlines())
    need("tunaos.toml" in changed and changed <= allowed,
         f"source: the fork changes other files: {sorted(changed - allowed)}")
    RECIPE.git(root, "-c", "user.name=branded-journey", "-c", "user.email=journey@invalid",
               "-c", "commit.gpgsign=false", "commit", "--no-verify", "--quiet", "-m", message)
    return RECIPE.git(root, "rev-parse", "HEAD")


def expected(homepage: str) -> dict:
    """What scripts/installer-e2e/fork_brand.py must read on the installed system."""
    digest = lambda name: RECIPE.sha256((ASSETS / name).read_bytes()).removeprefix("sha256:")
    return {"home_url": homepage, "theme": THEME, "package": RECIPE.PACKAGE,
            "splash_sha256": digest("acme-0001.png"), "wallpaper_sha256": digest("wallpaper.jpg")}


def prepare(root: Path, family: str, registry: str) -> dict:
    need(family in VARIANTS, f"family: expected one of {sorted(VARIANTS)}")
    root = root.resolve()
    need(not RECIPE.git(root, "status", "--porcelain", "--untracked-files=all"),
         "source: the checkout must be clean")
    variant = VARIANTS[family]
    stock = RECIPE.git(root, "rev-parse", "HEAD")
    config = root / "tunaos.toml"
    config.write_text(fork_text(config.read_text(encoding="utf-8"), registry), encoding="utf-8")
    generated = {"tunaos.toml", *RECIPE.GENERATED_PATHS}
    fork = commit(root, "Acme OS: name, splash, wallpaper, package and registry",
                  generated | set(write_assets(root, variant)))
    config.write_text(update_text(config.read_text(encoding="utf-8")), encoding="utf-8")
    update = commit(root, "Acme OS: second release", generated)
    RECIPE.git(root, "checkout", "--quiet", "--detach", fork)
    return {
        "family": family, "variant": variant, "cell": f"{variant}:gnome",
        "registry": registry, "repository": f"{registry}/{NAMESPACE}/{variant}",
        "stockCommit": stock, "forkCommit": fork, "updateCommit": update,
        "fork": expected(RECIPE.HOMEPAGE), "update": expected(UPDATED_HOMEPAGE),
    }


def bundle(root: Path, plan: dict, output: Path) -> None:
    """Keep the two commits of the fork. Nothing else holds them after the job."""
    ref = "refs/heads/branded-journey-update"
    RECIPE.git(root, "update-ref", ref, plan["updateCommit"])
    RECIPE.git(root, "bundle", "create", str(output.resolve()), ref, "^" + plan["stockCommit"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="a clean checkout; it gets two local commits")
    parser.add_argument("--family", choices=sorted(VARIANTS), required=True)
    parser.add_argument("--registry", required=True, help="registry host of the fork, such as host:5000")
    parser.add_argument("--output", type=Path, required=True, help="the JSON plan to write, outside the checkout")
    parser.add_argument("--bundle", type=Path, required=True,
                        help="the git bundle of the two commits to write, outside the checkout")
    args = parser.parse_args(argv)
    try:
        for name in ("output", "bundle"):
            need(not getattr(args, name).resolve().is_relative_to(args.source.resolve()),
                 f"{name}: must be outside the source checkout")
        plan = prepare(args.source, args.family, args.registry)
        bundle(args.source.resolve(), plan, args.bundle)
        args.output.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (ValueError, OSError) as exc:
        print(f"ERROR: branded journey: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
