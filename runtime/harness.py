"""Owner-supplied data only. A profile never contributes host code or bwrap flags."""

import json
import re
from pathlib import Path

PROFILE = ".farm/harness.json"


def validate(profile):
    if not isinstance(profile, dict) or profile.get("kind") not in ("command", "codex"):
        raise ValueError("请选择通用命令或内置 Codex")
    common = {"kind", "name", "model"}
    extra = {"command", "bundle", "provider", "stdin"} if profile["kind"] == "command" else {"effort"}
    if profile.keys() - (common | extra):
        raise ValueError("配置包含不支持的字段。禁止自定义挂载、环境变量或网络权限")
    for key in profile.keys() - {"command", "stdin"}:
        value = profile[key]
        if (
            not isinstance(value, str)
            or len(value) > 128
            or value.strip() != value
            or any(ord(c) < 32 for c in value)
        ):
            raise ValueError("请检查配置字段 " + key)
    if not profile.get("name"):
        raise ValueError("请输入 Agent 名称")
    if profile["kind"] == "codex":
        if profile.get("effort", "") not in ("", "minimal", "low", "medium", "high", "xhigh"):
            raise ValueError("不支持的推理强度")
        return profile
    argv = profile.get("command")
    if (
        not isinstance(argv, list)
        or not 1 <= len(argv) <= 128
        or any(not isinstance(s, str) or len(s) > 8192 or "\0" in s for s in argv)
        or not argv[0].strip()
    ):
        raise ValueError("command 应为 Linux 程序和参数组成的字符串数组")
    if any(
        re.search(r"(?i)(?:--(?:api[-_]?key|token|password|secret)(?:=|$)|\bsk-[a-z0-9_-]{12,})", s)
        for s in argv
    ):
        raise ValueError("请勿在命令中传入凭据。用模型代理引用本机密钥")
    if type(profile.get("stdin", False)) is not bool:
        raise ValueError("stdin 必须是布尔值")
    for key, pattern in (
        ("bundle", r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"),
        ("provider", r"[A-Z][A-Z0-9_]{0,39}"),
    ):
        if profile.get(key) and not re.fullmatch(pattern, profile[key]):
            raise ValueError("请检查本机别名 " + key)
    return profile


def load(folder):
    path = Path(folder) / PROFILE
    if not path.is_file():
        raise ValueError(
            "请先在「研究 Agent」设置托管命令或选择内置 Codex (ideafarm.py harness FIELD --config FILE)"
        )
    return validate(json.loads(path.read_text(encoding="utf-8-sig")))


def summary(profile):
    if profile["kind"] == "codex":
        access = "Codex 登录 · CLI 联网"
    elif profile.get("provider"):
        access = "模型代理 · " + profile["provider"]
    else:
        access = "离线"
    return {"name": profile["name"], "access": access, "kind": profile["kind"]}
