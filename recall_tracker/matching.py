"""Decides which recalls may cover a device, and how sure we are. It does no I/O.

A device gets a score from 0 to 1 against each recall by the same manufacturer:

    30%  the manufacturer matches
    40%  the model number appears in the recall
    30%  the words in the device's name appear in the recall, rare words counting most

A device with no model number on the list gets up to 50% from its name instead.
If the recall lists the device's exact serial number, the score is 1. Otherwise it stops at 0.95.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

from rapidfuzz import fuzz

from .db import Device, Recall

FIRM_WEIGHT, MODEL_WEIGHT, NAME_WEIGHT = 0.3, 0.4, 0.3
NAME_ONLY_WEIGHT = 0.5
WITHOUT_SERIAL = 0.95  # Only a listed serial number is certain.
LIKELY = 0.7  # The right manufacturer and the exact model are enough.
POSSIBLE = 0.5
TYPO = 85  # How alike two words must be, out of 100, to count as a misspelling.

# Words that don't tell one company from another.
FIRM_NOISE = set(
    "inc incorporated llc ltd limited corp corporation co company gmbh ag sa bv nv lp plc usa us "
    "america american north the and of med medical healthcare healthineers health care systems "
    "system technologies technology products international group manufacturing solutions".split()
)
# Names a hospital uses for a company that recalls under another name.
FIRM_ALIASES = {
    "abbott": ["thoratec", "st jude"],
    "bard": ["medivance", "becton dickinson"],
    "baxter": ["hill rom", "welch allyn", "gambro", "vantive"],
    "bd": ["becton dickinson", "carefusion", "bard"],
    "becton dickinson": ["bd", "carefusion", "bard"],
    "carefusion": ["becton dickinson", "bd"],
    "covidien": ["medtronic"],
    "ge": ["datex ohmeda"],
    "getinge": ["datascope", "maquet"],
    "hill rom": ["hillrom", "baxter"],
    "hillrom": ["hill rom", "baxter"],
    "hospira": ["icu"],
    "maquet": ["getinge", "datascope"],
    "medtronic": ["covidien"],
    "physio control": ["stryker"],
    "respironics": ["philips"],
    "smiths": ["icu"],
    "stryker": ["physio control"],
    "welch allyn": ["hill rom", "baxter"],
}


@dataclass
class Result:
    device: Device
    recall: Recall
    score: float
    reasons: list[str]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def squeeze(code: str) -> str:
    return "".join(words(code))


def mentions(text: str, code: str, start_only: bool = False) -> bool:
    """Whether the text has this exact model or serial number: "MX40" finds "MX-40", not "MX400"."""
    letters = squeeze(code)
    pattern = r"(?<![a-z0-9])" + r"[^a-z0-9]?".join(letters)
    if not start_only:
        pattern += r"(?![a-z0-9])"
    return bool(letters) and re.search(pattern, text, re.IGNORECASE) is not None


def firm_key(name: str) -> str:
    kept = [word for word in words(name) if word not in FIRM_NOISE]
    return " ".join(kept or words(name))


def same_firm(ours: str, theirs: str) -> bool:
    """Compares two names that firm_key has already cleaned."""
    their_words = set(theirs.split())
    for name in [ours, *FIRM_ALIASES.get(ours, [])]:
        if name and set(name.split()) <= their_words:
            return True
    return fuzz.ratio(ours, theirs) >= TYPO


class Matcher:
    def __init__(self, recalls: Sequence[Recall], devices: Sequence[Device]):
        self.our_codes = {squeeze(code) for d in devices for code in (d.serial, d.model)}
        self.listed_codes = {}
        self.by_firm = defaultdict(list)
        self.product_words = {}
        self.word_counts = Counter()
        for recall in recalls:
            self.by_firm[firm_key(recall.firm)].append(recall)
            self.product_words[recall.number] = set(words(recall.product))
            self.word_counts.update(self.product_words[recall.number])
        self.firm_cache = {}

    def find(self, device: Device) -> list[Result]:
        """The recalls that may cover the device."""
        firm = firm_key(device.manufacturer)
        if firm not in self.firm_cache:
            self.firm_cache[firm] = [key for key in self.by_firm if same_firm(firm, key)]
        results = [
            self.compare(device, recall)
            for key in self.firm_cache[firm]
            for recall in self.by_firm[key]
        ]
        return [result for result in results if result.score >= POSSIBLE]

    def compare(self, device: Device, recall: Recall) -> Result:
        """Scores a device against a recall already known to be by the same firm."""
        reasons = [f"Manufacturer matches {recall.firm}"]
        listed = self.listed(recall)
        serial = squeeze(device.serial)
        if len(serial) >= 5 and serial in listed:
            reasons.append(f"Serial number {device.serial} is listed in the recall")
            return Result(device, recall, 1.0, reasons)

        name, found = self.name_score(device.name, self.product_words[recall.number])
        if device.model:
            model = model_score(device.model, recall.product, listed)
            verb = "appears" if model else "was not found"
            reasons.append(f"Model {device.model} {verb} in the recall")
            score = FIRM_WEIGHT + MODEL_WEIGHT * model + NAME_WEIGHT * name
        else:
            reasons.append("Your list has no model number for this device")
            score = FIRM_WEIGHT + NAME_ONLY_WEIGHT * name
        if found:
            reasons.append("Shared words: " + ", ".join(found))
        return Result(device, recall, min(round(score, 3), WITHOUT_SERIAL), reasons)

    def listed(self, recall: Recall) -> set[str]:
        """Which of our serial and model numbers are in the recall's list of codes.

        Some lists have a million entries, so each one is read once for all our devices.
        """
        if recall.number not in self.listed_codes:
            entries = re.split(r"[\s,;:()/]+", recall.codes.lower())
            tidy = re.sub(r"[^a-z0-9 ]", "", " ".join(entries))  # "AB-12" becomes "ab12".
            self.listed_codes[recall.number] = self.our_codes.intersection(tidy.split())
        return self.listed_codes[recall.number]

    def name_score(self, name: str, product_words: set[str]) -> tuple[float, list[str]]:
        """The share of the name's words found in the product, weighted towards rare words."""
        found, weight_found, weight_all = [], 0.0, 0.0
        for word in dict.fromkeys(words(name)):
            rarity = math.log((len(self.product_words) + 1) / (self.word_counts[word] + 1))
            weight = rarity**2 + 0.1  # Squared, so a brand name outweighs words like "system".
            weight_all += weight
            if any(same_word(word, other) for other in product_words):
                weight_found += weight
                found.append(word)
        return (weight_found / weight_all if weight_all else 0.0), found


@cache
def same_word(ours: str, theirs: str) -> bool:
    if ours == theirs:
        return True
    if len(ours) < 4 or not ours.isalpha():
        return False
    # "defib" for "defibrillator", or a misspelling such as "infusoin".
    return theirs.startswith(ours) or (len(ours) > 4 and fuzz.ratio(ours, theirs) >= TYPO)


def model_score(model: str, product: str, listed: set[str]) -> float:
    code = squeeze(model)
    if len(code) < 2:
        return 0.0
    if mentions(product, code):
        return 1.0
    # A plain number could be part of a lot or serial list, so only trust it in the description.
    if not code.isdigit() and code in listed:
        return 1.0
    # "P7900" when the recall lists full part numbers such as "P7900B000001".
    if len(code) >= 5 and mentions(product, code, start_only=True):
        return 0.8
    # "Alaris 8100" or "PB980" when the recall only says "8100" or "980".
    numbers = [number for number in re.findall(r"\d+", model) if len(number) >= 3]
    return 0.8 if any(mentions(product, number) for number in numbers) else 0.0
