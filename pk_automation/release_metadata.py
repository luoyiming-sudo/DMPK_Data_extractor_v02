"""App identity strings: from generated branding (packaged) or brand_settings.json (dev)."""

from __future__ import annotations

from typing import Any

from pk_automation.branding_loader import load_brand_settings_file, repo_root_from_here, resolve_branding


def _load_branding() -> dict[str, Any]:
    try:
        from pk_automation import _branding_generated as g

        return {
            "show_promotional_content": bool(g.SHOW_PROMOTIONAL_CONTENT),
            "contact_email": str(g.CONTACT_EMAIL),
            "wechat_id": str(g.WECHAT_ID),
            "author_display_name": str(g.AUTHOR_DISPLAY_NAME),
            "version_label": str(g.VERSION_LABEL),
            "update_date_display": str(g.UPDATE_DATE_DISPLAY),
            "output_file_footer_line": str(g.OUTPUT_FILE_FOOTER_LINE),
            "about_dialog_text": str(g.ABOUT_DIALOG_TEXT),
            "footer_plain_text": str(g.FOOTER_PLAIN_TEXT),
        }
    except ImportError:
        pass
    data = load_brand_settings_file(repo_root_from_here() / "brand_settings.json")
    if not data:
        data = {"show_promotional_content": False}
    resolved = resolve_branding(data, build_variant=None)
    return dict(resolved)


_b = _load_branding()

SHOW_PROMOTIONAL_CONTENT: bool = bool(_b["show_promotional_content"])
CONTACT_EMAIL: str = str(_b["contact_email"])
WECHAT_ID: str = str(_b["wechat_id"])
AUTHOR_DISPLAY_NAME: str = str(_b["author_display_name"])
VERSION_LABEL: str = str(_b["version_label"])
UPDATE_DATE_DISPLAY: str = str(_b["update_date_display"])
OUTPUT_FILE_FOOTER_LINE: str = str(_b["output_file_footer_line"])
ABOUT_DIALOG_TEXT: str = str(_b["about_dialog_text"])
FOOTER_PLAIN_TEXT: str = str(_b["footer_plain_text"])
