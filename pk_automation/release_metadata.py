"""Green-build identity strings (hardcoded; not read from config)."""

CONTACT_EMAIL = "19521275503@163.com"

# Appended as the last line of generated .log.txt and user-saved logs from GUI.
OUTPUT_FILE_FOOTER_LINE = (
    "本报告由[Data Extractor V02]生成，如有疑问请联系[19521275503@163.com]。"
)

# Help → About dialog body (plain text).
ABOUT_DIALOG_TEXT = (
    "职场小吏\n"
    "邮箱：19521275503@163.com\n"
    "微信：jiaoliu233\n"
    "工具版本号：V02\n"
    "更新日期：2026/4/19"
)

# Status bar permanent widget (visible plain text; brackets kept as in spec).
FOOTER_PLAIN_TEXT = f"问题反馈 / 需求建议 → [{CONTACT_EMAIL}]"
