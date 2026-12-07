"""Load and save the local lesson's restricted SKILL.md format.

Use a UTF-8 SKILL.md in a directory named for the skill. Start with ``---``,
put exactly one plain scalar per line for name, description, tool, and
heading, then close with ``---`` and write the Markdown instructions.
The subset accepts printable one-line scalars with no YAML delimiters,
comments, tags, quoted values, or collections. It reads no extra resources.
"""

import re
import stat
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


SKILLS_ROOT = Path(__file__).resolve().parents[2] / "skills"
MAX_SKILL_BYTES = 16_384
ALLOWED_TOOL = "inventory_total"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
WINDOWS_DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])")
FIELDS = {"name": 64, "description": 300, "tool": 64, "heading": 80}
_access_lock = Lock()


@dataclass(frozen=True, slots=True)
class Skill:
    name: str
    description: str
    tool: str
    instructions: str
    heading: str


def _validate_name(name):
    if (not isinstance(name, str) or len(name) > FIELDS["name"] or not SLUG.fullmatch(name)
            or WINDOWS_DEVICE.fullmatch(name)):
        raise ValueError("技能名称须由小写英文字母、数字和单个连字符组成，最多 64 个字符。")


def _plain_scalar(field, value):
    if isinstance(value, str):
        value = value.strip(" ")
        if (value and len(value) <= FIELDS[field] and value.isprintable()
                and value[0] not in "-?:,[]{}`#&*!|>'\"%@" and not value.endswith(":")
                and ": " not in value and " #" not in value):
            return value
    raise ValueError(f"字段 {field} 须为最多 {FIELDS[field]} 个字符的单行纯文本。")


def _definition(directory_name, fields, instructions):
    missing = FIELDS.keys() - fields.keys()
    if missing:
        raise ValueError(f"缺少字段 {', '.join(sorted(missing))}。")
    values = {field: _plain_scalar(field, fields[field]) for field in FIELDS}
    if values["name"] != directory_name:
        raise ValueError("字段 name 须与技能目录名称一致。")
    if values["tool"] != ALLOWED_TOOL:
        raise ValueError(f"字段 tool 须为 {ALLOWED_TOOL}。")
    if not isinstance(instructions, str) or "\x00" in instructions or not instructions.strip():
        raise ValueError("请在元数据之后填写 Markdown 正文。")
    instructions = instructions.replace("\r\n", "\n").strip()
    return Skill(**values, instructions=instructions)


def _parse(name, content):
    lines = content.split("\n")
    if not lines or lines[0] != "---":
        raise ValueError("SKILL.md 的首行须为 ---。")
    fields = {}
    for index, line in enumerate(lines[1:], start=1):
        if line == "---":
            return _definition(name, fields, "\n".join(lines[index + 1:]))
        field, delimiter, value = line.partition(": ")
        if not delimiter or field not in FIELDS:
            raise ValueError(f"不支持的元数据字段 {field[:64]!r}。预期一行一个「字段: 值」。")
        if field in fields:
            raise ValueError(f"字段 {field} 重复。")
        fields[field] = value
    raise ValueError("需要使用 --- 结束技能元数据。")


def _existing_path(path, *, directory):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        raise ValueError("技能目录和 SKILL.md 不允许使用链接或重解析点。")
    if directory and not stat.S_ISDIR(info.st_mode):
        raise ValueError("技能路径须为目录。")
    if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise ValueError("SKILL.md 须为普通文件，且不能使用硬链接。")
    return True


def _read_skill(name):
    try:
        directory = SKILLS_ROOT / name
        path = directory / "SKILL.md"
        if not (_existing_path(SKILLS_ROOT, directory=True) and _existing_path(directory, directory=True)
                and _existing_path(path, directory=False)):
            raise ValueError("找不到 SKILL.md。")
        with path.open("rb") as stream:
            data = stream.read(MAX_SKILL_BYTES + 1)
        if len(data) > MAX_SKILL_BYTES:
            raise ValueError("SKILL.md 大小不得超过 16 KiB。")
        content = data.decode("utf-8-sig").replace("\r\n", "\n")
        return _parse(name, content)
    except UnicodeError:
        raise ValueError(f"技能 {name} 的 SKILL.md 须使用 UTF-8 编码。") from None
    except OSError:
        raise ValueError(f"无法读取技能 {name} 的 SKILL.md，请检查文件权限。") from None
    except ValueError as error:
        raise ValueError(f"技能 {name} 无法加载。{error}") from None


def load_skill(name):
    """Return a validated immutable skill definition for an exact directory slug."""
    _validate_name(name)
    with _access_lock:
        return _read_skill(name)


def list_skills():
    """Return sorted public metadata and report a malformed authored definition."""
    with _access_lock:
        try:
            if not _existing_path(SKILLS_ROOT, directory=True):
                return []
            entries = sorted(SKILLS_ROOT.iterdir())
        except OSError:
            raise ValueError("无法列出技能，请检查技能目录权限。") from None

        skills = []
        for entry in entries:
            try:
                info = entry.lstat()
            except OSError:
                raise ValueError(f"无法读取技能目录项 {entry.name!r}。") from None
            if not stat.S_ISREG(info.st_mode):
                _validate_name(entry.name)
                skill = _read_skill(entry.name)
                skills.append({"name": skill.name, "description": skill.description, "tool": skill.tool})
        return skills


def save_skill(name, description, heading, instructions):
    """Validate and atomically commit a local inventory skill under its slug."""
    _validate_name(name)
    fields = {"name": name, "description": description, "tool": ALLOWED_TOOL, "heading": heading}
    skill = _definition(name, fields, instructions)
    content = (
        f"---\nname: {skill.name}\ndescription: {skill.description}\ntool: {skill.tool}\n"
        f"heading: {skill.heading}\n---\n\n{skill.instructions}\n"
    )
    try:
        data = content.encode("utf-8")
    except UnicodeError:
        raise ValueError("技能须使用可编码为 UTF-8 的文本。") from None
    if len(data) > MAX_SKILL_BYTES:
        raise ValueError("SKILL.md 大小不得超过 16 KiB。")

    with _access_lock:
        directory = SKILLS_ROOT / name
        path = directory / "SKILL.md"
        try:
            if not _existing_path(SKILLS_ROOT, directory=True):
                SKILLS_ROOT.mkdir()
            if not _existing_path(directory, directory=True):
                directory.mkdir()
            _existing_path(path, directory=False)
            _write_skill(path, data)
        except OSError:
            raise ValueError(f"无法保存技能 {name}，请检查目录权限。") from None
    return skill


def _write_skill(path, data):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".skill-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
