"""Structural tests for the skill library.

Stdlib only. Run from the repo root:

    python3 -m unittest discover -s tests -v

These tests pin the contract the README and skills/README.md sell:
every skill directory is one installable unit with valid frontmatter,
the index lists exactly the skills on disk, presets only reference
skills that exist, and relative links resolve.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"

# Direktori lokal yang bukan isi repo. Tes link tidak boleh masuk ke sini.
EXCLUDED_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    ".venv",
    ".vercel",
    "__pycache__",
    "node_modules",
    "venv",
}

# Referensi file pendukung skill, termasuk di subdirektori references/.
REFERENCE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])references/(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+"
    r"\.(?:md|sh|py|ya?ml|json|toml|txt|ts|tsx|js|mjs|html|css|sql|svg|png|list|service|conf|example)"
    r"(?![A-Za-z0-9])"
)


def skill_dirs():
    return sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())


def parse_frontmatter(text):
    """Parse the small YAML subset skill frontmatter uses.

    Handles `key: value`, quoted values, and block scalars (`>` / `|`)
    with indented continuation lines. Only top-level keys are returned.
    Returns (fields, body) or (None, text) when there is no frontmatter.
    """
    match = re.match(r"---\n(.*?)\n---\n?", text, re.S)
    if not match:
        return None, text
    fields = {}
    lines = match.group(1).splitlines()
    i = 0
    while i < len(lines):
        key_match = re.match(r"^([A-Za-z_-]+):\s*(.*)$", lines[i])
        if not key_match:
            i += 1
            continue
        key, value = key_match.group(1), key_match.group(2).strip()
        if key in fields:
            # YAML asli menolak kunci duplikat. Parser ini juga harus menolak,
            # bukan menimpa nilai lama diam-diam.
            raise ValueError(f"duplicate frontmatter key: {key}")
        if value in (">", "|", ">-", "|-"):
            parts = []
            i += 1
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                parts.append(lines[i].strip())
                i += 1
            fields[key] = " ".join(p for p in parts if p)
            continue
        fields[key] = value.strip("\"'")
        i += 1
    return fields, text[match.end():]


def strip_code(text):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "", text)


def iter_markdown_files(root):
    """Semua file .md di bawah root, tanpa masuk direktori lokal.

    Ekstensi tidak peka huruf besar. Direktori symlink diikuti, tapi
    tiap direktori asli hanya dimasuki sekali supaya symlink melingkar
    tidak membuat walk berputar selamanya atau menggandakan file.
    """
    visited = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
        real = os.path.realpath(dirpath)
        if real in visited:
            dirnames[:] = []
            continue
        visited.add(real)
        kept = []
        for name in sorted(dirnames):
            if name in EXCLUDED_DIRS:
                continue
            if os.path.realpath(os.path.join(dirpath, name)) in visited:
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            if name.lower().endswith(".md"):
                yield Path(dirpath) / name


def relative_link_targets(text):
    """Target link relatif ke file ini: inline, reference-style, href HTML.

    Semua target relatif dikembalikan, termasuk yang memakai persen
    encoding, kurung sudut, atau karakter di luar ASCII. Hanya URL
    berskema, URL protocol-relative, path absolut, dan anchor murni
    yang dilewati. Target tidak boleh dibuang diam-diam hanya karena
    karakternya tidak cocok pola sempit.
    """
    targets = []
    for match in re.finditer(r"\]\(\s*", text):
        rest = text[match.end():]
        if rest.startswith("<"):
            end = rest.find(">")
            if end == -1:
                continue
            raw = rest[1:end]
        else:
            # Pindai manual supaya kurung seimbang di nama file, misalnya
            # docs/file(1).md, tidak memotong target di tengah.
            depth = 0
            chars = []
            for char in rest:
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        break
                    depth -= 1
                elif char.isspace() and depth == 0:
                    break
                chars.append(char)
            raw = "".join(chars)
        target = _relative_target(raw)
        if target:
            targets.append(target)
    # Definisi reference-style: [label]: tujuan "judul opsional".
    # Tujuan wajib berbentuk path atau URL (mengandung / atau ekstensi,
    # atau kurung sudut) supaya placeholder template seperti
    # "[ANSWER-FIRST]: state the section..." tidak dihitung link.
    for match in re.finditer(
        r"(?m)^ {0,3}\[(?!\^)[^\]]+\]:[ \t]*(<[^>\n]+>|\S+)", text
    ):
        raw = match.group(1)
        if raw.startswith("<"):
            target = _relative_target(raw[1:-1])
        elif "/" in raw or re.search(r"\.[A-Za-z0-9]+$", raw.split("#")[0]):
            target = _relative_target(raw)
        else:
            continue
        if target:
            targets.append(target)
    # href HTML, kutip ganda atau tunggal.
    for match in re.finditer(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)')""", text):
        target = _relative_target(match.group(1) or match.group(2) or "")
        if target:
            targets.append(target)
    return targets


def _relative_target(raw):
    """Target relatif bersih, atau None untuk skema/absolut/anchor."""
    target = raw.strip().split("#")[0].split("?")[0]
    if not target or target.startswith(("/", "//")):
        return None
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
        return None
    return unquote(target)


class FrontmatterParserTest(unittest.TestCase):
    """The validator itself, on synthetic input."""

    def test_plain_and_quoted_values(self):
        fields, body = parse_frontmatter(
            '---\nname: demo\ndescription: "Does a thing."\n---\n# Demo\n'
        )
        self.assertEqual(fields["name"], "demo")
        self.assertEqual(fields["description"], "Does a thing.")
        self.assertIn("# Demo", body)

    def test_block_scalar_description(self):
        fields, _ = parse_frontmatter(
            "---\nname: demo\ndescription: >\n  First line\n  second line.\nversion: 1.0.0\n---\n# Demo\n"
        )
        self.assertEqual(fields["description"], "First line second line.")
        self.assertEqual(fields["version"], "1.0.0")

    def test_missing_frontmatter_returns_none(self):
        fields, _ = parse_frontmatter("# No frontmatter\n")
        self.assertIsNone(fields)

    def test_duplicate_key_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_frontmatter("---\nname: demo\nname: other\n---\n# Demo\n")
        with self.assertRaises(ValueError):
            parse_frontmatter(
                "---\ndescription: >\n  First.\ndescription: Second.\n---\n# Demo\n"
            )


class SkillStructureTest(unittest.TestCase):
    def test_skill_library_is_not_empty(self):
        self.assertGreater(len(skill_dirs()), 0)

    def test_every_skill_has_skill_md(self):
        for skill in skill_dirs():
            with self.subTest(skill=skill.name):
                self.assertTrue((skill / "SKILL.md").is_file())

    def test_frontmatter_name_matches_directory(self):
        for skill in skill_dirs():
            with self.subTest(skill=skill.name):
                fields, _ = parse_frontmatter(
                    (skill / "SKILL.md").read_text(encoding="utf-8", errors="replace")
                )
                self.assertIsNotNone(fields, "missing frontmatter")
                self.assertEqual(fields.get("name"), skill.name)

    def test_frontmatter_description_is_present(self):
        for skill in skill_dirs():
            with self.subTest(skill=skill.name):
                fields, _ = parse_frontmatter(
                    (skill / "SKILL.md").read_text(encoding="utf-8", errors="replace")
                )
                self.assertIsNotNone(fields, "missing frontmatter")
                description = fields.get("description", "")
                self.assertGreaterEqual(
                    len(description), 10, "description missing or too short to trigger on"
                )

    def test_skill_body_has_heading_and_content(self):
        for skill in skill_dirs():
            with self.subTest(skill=skill.name):
                _, body = parse_frontmatter(
                    (skill / "SKILL.md").read_text(encoding="utf-8", errors="replace")
                )
                self.assertRegex(body, r"(?m)^# ")
                self.assertGreater(len(body.strip()), 50)

    def test_referenced_support_files_exist(self):
        # check.sh only warns on dangling references/ links; a published
        # skill must not point at a file this repo does not ship.
        # scripts/ and templates/ mentions are excluded on purpose: skills
        # also name scripts in the target project, which this repo cannot
        # ship or verify.
        for skill in skill_dirs():
            text = (skill / "SKILL.md").read_text(encoding="utf-8", errors="replace")
            for ref in sorted(set(REFERENCE_PATTERN.findall(text))):
                with self.subTest(skill=skill.name, ref=ref):
                    self.assertTrue((skill / ref).exists(), f"{skill.name} references missing {ref}")


class IndexAndPresetTest(unittest.TestCase):
    def test_index_lists_exactly_the_skills_on_disk(self):
        index = (SKILLS_DIR / "INDEX.md").read_text(encoding="utf-8")
        listed = re.findall(r"(?m)^- \*\*([a-z0-9-]+)\*\*", index)
        on_disk = {p.name for p in skill_dirs()}
        # Cek sebagai list dulu: entri duplikat harus gagal, bukan lolos
        # karena set membuang duplikatnya.
        self.assertEqual(len(listed), len(set(listed)), "index has duplicate entries")
        self.assertEqual(set(listed), on_disk)

    def test_index_count_matches_disk(self):
        index = (SKILLS_DIR / "INDEX.md").read_text(encoding="utf-8")
        match = re.search(r"(\d+) skills", index)
        self.assertIsNotNone(match, "INDEX.md does not state a skill count")
        self.assertEqual(int(match.group(1)), len(skill_dirs()))

    def test_presets_reference_existing_skills_without_duplicates(self):
        presets = sorted((ROOT / "presets").glob("*.list"))
        self.assertGreater(len(presets), 0)
        for preset in presets:
            names = [
                line.strip()
                for line in preset.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
            with self.subTest(preset=preset.name):
                self.assertGreater(len(names), 0, "preset is empty")
                self.assertEqual(len(names), len(set(names)), "preset has duplicates")
                for name in names:
                    self.assertTrue((SKILLS_DIR / name).is_dir(), f"missing skill {name}")


class LinkHelperTest(unittest.TestCase):
    """Helper link dan referensi, pada input sintetis."""

    def test_targets_outside_narrow_charset_are_kept(self):
        text = (
            "[a](docs/my%20file.md) [b](<docs/my file.md>) "
            "[c](docs/café.md) [d](docs/file(1).md) "
            "[e](docs/plain.md#anchor) [f](https://example.com/x.md) "
            "[g](mailto:a@example.com) [h](#anchor) [i](/abs.md)"
        )
        self.assertEqual(
            relative_link_targets(text),
            [
                "docs/my file.md",
                "docs/my file.md",
                "docs/café.md",
                "docs/file(1).md",
                "docs/plain.md",
            ],
        )

    def test_local_directories_are_not_walked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "keep.md").write_text("# keep\n", encoding="utf-8")
            for excluded in (".venv", "node_modules", ".git"):
                folder = root / excluded
                folder.mkdir()
                (folder / "skip.md").write_text("# skip\n", encoding="utf-8")
            found = [p.name for p in iter_markdown_files(root)]
            self.assertEqual(found, ["keep.md"])

    def test_reference_in_subdirectory_is_detected(self):
        found = REFERENCE_PATTERN.findall(
            "see `references/sub/file.md` and `references/top.md`"
        )
        self.assertEqual(found, ["references/sub/file.md", "references/top.md"])

    def test_reference_pattern_word_boundary_and_extensions(self):
        found = REFERENCE_PATTERN.findall(
            "`references/config.yaml` `references/data.json` "
            "`./references/top.md` xreferences/file.md "
            "my-references/file.md references/file.unknownext"
        )
        self.assertEqual(
            found,
            ["references/config.yaml", "references/data.json", "references/top.md"],
        )

    def test_reference_style_and_html_href_targets_are_kept(self):
        text = (
            "[a][panduan] [b](docs/inline.md)\n\n"
            "[panduan]: docs/panduan.md \"Judul\"\n"
            "[luar]: https://example.com/x.md\n"
            "[ANSWER-FIRST]: state the section point early\n"
            '<a href="docs/html.md">c</a> <a href=\'docs/tunggal.md\'>d</a> '
            '<a href="/abs.md">e</a> <a href="#anchor">f</a> '
            '<a href="https://example.com/y.md">g</a>'
        )
        self.assertEqual(
            relative_link_targets(text),
            ["docs/inline.md", "docs/panduan.md", "docs/html.md", "docs/tunggal.md"],
        )

    def test_uppercase_extension_and_symlink_dirs_are_walked_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "UPPER.MD").write_text("# upper\n", encoding="utf-8")
            real = root / "real"
            real.mkdir()
            (real / "inside.md").write_text("# inside\n", encoding="utf-8")
            try:
                os.symlink(real, root / "linkdir")
                os.symlink(root, root / "loop")
            except (OSError, NotImplementedError):
                self.skipTest("symlink tidak tersedia")
            found = sorted(p.name for p in iter_markdown_files(root))
            self.assertEqual(found, ["UPPER.MD", "inside.md"])


class LinkAndLayoutTest(unittest.TestCase):
    def test_relative_markdown_links_resolve(self):
        broken = []
        for md in iter_markdown_files(ROOT):
            text = strip_code(md.read_text(encoding="utf-8", errors="replace"))
            for target in relative_link_targets(text):
                if not (md.parent / target).exists():
                    broken.append(f"{md.relative_to(ROOT)} -> {target}")
        self.assertEqual(broken, [])

    def test_required_repo_files_exist(self):
        required = [
            "README.md",
            "LICENSE",
            "CONTRIBUTING.md",
            "STARTER.md",
            "docs/core-runtime-law.md",
            "templates/AGENTS.template.md",
            "templates/closeout-template.md",
            "skills/README.md",
            "skills/INDEX.md",
            "scripts/check.sh",
            "scripts/install-skills.sh",
            ".github/workflows/check.yml",
        ]
        for rel in required:
            with self.subTest(path=rel):
                self.assertTrue((ROOT / rel).is_file())


if __name__ == "__main__":
    unittest.main()
