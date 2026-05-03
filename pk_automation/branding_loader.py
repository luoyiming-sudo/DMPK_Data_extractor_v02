"""Resolve promotional / neutral branding from brand_settings.json (dev) or generated module (frozen builds)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, TypedDict


class BrandingDict(TypedDict):
    show_promotional_content: bool
    contact_email: str
    wechat_id: str
    author_display_name: str
    version_label: str
    update_date_display: str
    output_file_footer_line: str
    about_dialog_text: str
    footer_plain_text: str


def _neutral_block(data: Dict[str, Any]) -> Dict[str, str]:
    nb = data.get("neutral_build")
    if not isinstance(nb, dict):
        nb = {}
    return {
        "version_label": str(nb.get("version_label", data.get("version_label", "V02"))).strip() or "V02",
        "update_date_display": str(
            nb.get("update_date_display", data.get("update_date_display", "2026/4/19"))
        ).strip()
        or "2026/4/19",
        "output_footer_line": str(
            nb.get("output_footer_line", "本报告由 PK Data Extractor 生成。")
        ).strip()
        or "本报告由 PK Data Extractor 生成。",
    }


def resolve_branding(
    data: Dict[str, Any],
    *,
    build_variant: Optional[str] = None,
) -> BrandingDict:
    """build_variant: None = follow JSON ``show_promotional_content``; ``ads`` / ``noads`` force packaged build mode."""
    show = bool(data.get("show_promotional_content", True))
    if build_variant == "noads":
        show = False
    elif build_variant == "ads":
        show = True

    neutral = _neutral_block(data)

    if not show:
        vl, ud = neutral["version_label"], neutral["update_date_display"]
        footer_line = neutral["output_footer_line"]
        about = f"PK Data Extractor\n工具版本号：{vl}\n更新日期：{ud}"
        return BrandingDict(
            show_promotional_content=False,
            contact_email="",
            wechat_id="",
            author_display_name="",
            version_label=vl,
            update_date_display=ud,
            output_file_footer_line=footer_line,
            about_dialog_text=about,
            footer_plain_text="",
        )

    email = str(data.get("contact_email", "")).strip()
    wechat = str(data.get("wechat_id", "")).strip()
    author = str(data.get("author_display_name", "")).strip()
    vl = str(data.get("version_label", neutral["version_label"])).strip() or neutral["version_label"]
    ud = str(data.get("update_date_display", neutral["update_date_display"])).strip() or neutral[
        "update_date_display"
    ]

    if email:
        output_footer = f"本报告由[Data Extractor {vl}]生成，如有疑问请联系[{email}]。"
    else:
        output_footer = f"本报告由[Data Extractor {vl}]生成。"

    about_lines = []
    if author:
        about_lines.append(author)
    if email:
        about_lines.append(f"邮箱：{email}")
    if wechat:
        about_lines.append(f"微信：{wechat}")
    about_lines.append(f"工具版本号：{vl}")
    about_lines.append(f"更新日期：{ud}")
    about = "\n".join(about_lines)

    footer_plain = f"问题反馈 / 需求建议 → [{email}]" if email else ""

    return BrandingDict(
        show_promotional_content=True,
        contact_email=email,
        wechat_id=wechat,
        author_display_name=author,
        version_label=vl,
        update_date_display=ud,
        output_file_footer_line=output_footer,
        about_dialog_text=about,
        footer_plain_text=footer_plain,
    )


def load_brand_settings_file(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def repo_root_from_here() -> Path:
    return Path(__file__).resolve().parents[1]
