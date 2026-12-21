"""Setting definitions of the identification app. A keyboard scanner can be configured to send something before and
after every code; the server removes it, so wedge scanners and the camera are treated alike (D-070)."""

from core.settings_registry.registry import SettingDef, SettingType, register

for part, word_en, word_bn in (("prefix", "before", "আগে"), ("suffix", "after", "পরে")):
    register(
        SettingDef(
            f"identification.scan_{part}",
            SettingType.TEXT,
            "",
            f"Characters your scanner sends {word_en} every code (removed before searching)",
            f"স্ক্যানার প্রতিটি কোডের {word_bn} যে অক্ষর পাঠায় (খোঁজার আগে বাদ যায়)",
            pattern=r".{0,10}",
        ),
    )
register(
    SettingDef(
        "identification.scan_session_hours",
        SettingType.INT,
        12,
        "Hours an unposted scan session is kept open",
        "পোস্ট না করা স্ক্যান সেশন কত ঘণ্টা খোলা থাকবে",
        minimum=1,
        maximum=168,
    ),
)
