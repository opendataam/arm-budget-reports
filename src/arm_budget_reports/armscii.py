"""Repair of Armenian text typed in legacy ArmSCII-8 fonts and stored as Latin-1 characters."""

LETTERS = "ԱաԲբԳգԴդԵեԶզԷէԸըԹթԺժԻիԼլԽխԾծԿկՀհՁձՂղՃճՄմՅյՆնՇշՈոՉչՊպՋջՌռՍսՎվՏտՐրՑցՒւՓփՔքՕօՖֆ"
MAPPING = {0xB2 + index: char for index, char in enumerate(LETTERS)}
MAPPING.update({
    0xA0: "\u00a0", 0xA2: "և", 0xA3: "։", 0xA4: ")", 0xA5: "(", 0xA6: "»", 0xA7: "«",
    0xA8: "և", 0xA9: ".", 0xAA: "՝", 0xAB: ",", 0xAC: "-", 0xAD: "֊", 0xAE: "…",
    0xAF: "՜", 0xB0: "՛", 0xB1: "՞", 0xFE: "՚",
    # The fonts used for the budget documents (Arial Armenian, Times Armenian, ArialLatArm) put the ligature "և"
    # at 0xA8, where ArmSCII-8 has an em dash; "և" is the common word "and". PDF text layers name 0xB5 "mu" and
    # report it as the Greek letter instead of the micro sign.
    0x03BC: "բ",
})
# Version of MAPPING; caches made with an older one are re-mapped when loaded (see cache.ARMSCII_VERSION).
VERSION = 2
MARKERS = set("³ÝÛáõñï»ÃÐÛÝ")


def normalize_armscii(value, force: bool = False):
    if not isinstance(value, str):
        return value, False
    if not force and any("Ա" <= char <= "Ֆ" for char in value):
        return value, False
    extended = [char for char in value if 0xA0 <= ord(char) <= 0xFF]
    markers = sum(char in MARKERS for char in extended)
    if not force and (len(extended) < 4 or markers < 2 or markers / max(len(extended), 1) < 0.12):
        return value, False
    normalized = "".join(MAPPING.get(ord(char), char) for char in value)
    return normalized, normalized != value
