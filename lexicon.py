"""Catalogue-derived vocabularies and general English + Hindi-Roman shopping lexicons."""
import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

CATALOGUE_PATH = Path(__file__).resolve().with_name("catalogue.csv")


class CatalogueLexicon:
    """Builds vocabularies from catalogue.csv at start-up plus generalisable synonym/lexicon tables."""

    def __init__(self, catalogue_path: Path = CATALOGUE_PATH):
        self.categories: Set[str] = set()
        self.colours: Set[str] = set()
        self.brands: Set[str] = set()
        self.sizes: Set[str] = set()
        self.brand_lower_to_canon: Dict[str, str] = {}
        self.colour_lower_to_canon: Dict[str, str] = {}
        self.category_lower_to_canon: Dict[str, str] = {}
        self.size_lower_to_canon: Dict[str, str] = {}

        self.category_has_size: Dict[str, bool] = defaultdict(bool)
        self.category_sizes: Dict[str, Set[str]] = defaultdict(set)
        self.brand_categories: Dict[str, Set[str]] = defaultdict(set)
        self.descriptor_tokens: Set[str] = set()
        self.min_price: int = 10**9
        self.max_price: int = 0

        self._load_catalogue(catalogue_path)
        self._build_lexicons()

    def _load_catalogue(self, path: Path) -> None:
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                cat = row["category"].strip()
                col = row["colour"].strip()
                brand = row["brand"].strip()
                size = row["size"].strip()
                price = int(row["price"])

                self.categories.add(cat)
                self.colours.add(col)
                self.brands.add(brand)
                if size:
                    self.sizes.add(size)
                    self.category_has_size[cat] = True
                    self.category_sizes[cat].add(size.upper())
                else:
                    self.category_has_size.setdefault(cat, False)

                self.category_lower_to_canon[cat.lower()] = cat
                self.colour_lower_to_canon[col.lower()] = col
                self.brand_lower_to_canon[brand.lower()] = brand
                if size:
                    self.size_lower_to_canon[size.lower()] = size

                self.brand_categories[brand.lower()].add(cat)
                self.min_price = min(self.min_price, price)
                self.max_price = max(self.max_price, price)

                # Extract title/description words as optional search query boosters
                for field in ("title", "description"):
                    for tok in row[field].lower().replace(",", " ").split():
                        tok = tok.strip(".,;:!?()[]\"'")
                        if len(tok) >= 3 and tok.isalnum():
                            self.descriptor_tokens.add(tok)

    def _build_lexicons(self) -> None:
        # 1. Category synonyms (multi-word phrases and single words, longest matched first in parser)
        self.category_synonyms: Dict[str, Tuple[str, float]] = {}

        def add_cat_syns(canon: str, high_conf: List[str], med_conf: List[str] = ()):
            for phrase in high_conf:
                self.category_synonyms[phrase.lower()] = (canon, 0.96)
            for phrase in med_conf:
                self.category_synonyms[phrase.lower()] = (canon, 0.72)

        # Canonical names & singulars from catalogue
        for cat in self.categories:
            c_low = cat.lower()
            self.category_synonyms[c_low] = (cat, 0.98)
            if c_low.endswith("s") and not c_low.endswith("ss"):
                self.category_synonyms[c_low[:-1]] = (cat, 0.96)
        # "dresses" -> "dress"
        self.category_synonyms["dress"] = ("dresses", 0.96)

        add_cat_syns("running shoes", [
            "running shoes", "running shoe", "running sneaker", "running sneakers",
            "runners", "runner", "jogging shoes", "jogging shoe", "marathon shoes",
            "sports shoes", "athletic shoes", "trail shoes", "track shoes",
        ])
        add_cat_syns("sneakers", [
            "sneakers", "sneaker", "casual shoes", "casual shoe", "casual sneakers",
            "trainers", "trainer", "kicks", "canvas shoes", "skate shoes",
            "street shoes", "court shoes", "retro sneakers",
        ])
        add_cat_syns("sandals", [
            "sandals", "sandal", "slides", "slide", "floaters", "floater",
            "chappal", "chappals", "flip flop", "flip flops", "flip-flop",
            "flip-flops", "slippers", "slipper", "sandle", "sandles",
        ])
        add_cat_syns("t-shirts", [
            "t-shirts", "t-shirt", "tshirts", "tshirt", "t shirts", "t shirt",
            "tees", "tee", "polo tee", "polo t-shirt", "v-neck t-shirt",
        ])
        add_cat_syns("shirts", [
            "shirts", "shirt", "casual shirt", "casual shirts", "formal shirt",
            "formal shirts", "linen shirt", "poplin shirt", "denim shirt",
            "corduroy shirt", "button down", "button-down", "mandarin collar shirt",
        ])
        add_cat_syns("hoodies", [
            "hoodies", "hoodie", "hooded sweatshirt", "hooded sweatshirts",
            "sweatshirt", "sweatshirts", "pullover hoodie", "zip hoodie",
            "zip-through hoodie", "fleece hoodie",
        ])
        add_cat_syns("jackets", [
            "jackets", "jacket", "windcheater", "windbreaker", "bomber jacket",
            "puffer jacket", "rain jacket", "denim jacket", "quilted jacket",
            "bomber", "puffer", "overcoat",
        ], med_conf=["coat"])
        add_cat_syns("jeans", [
            "jeans", "jean", "denims", "pair of jeans", "denim pants",
            "skinny jeans", "slim jeans", "straight jeans", "relaxed jeans",
            "tapered jeans",
        ], med_conf=["denim"])
        add_cat_syns("track pants", [
            "track pants", "track pant", "trackpants", "trackpant",
            "joggers", "jogger", "sweatpants", "sweatpant",
            "track bottoms", "track bottom", "gym pants", "jogging pants",
            "lowers",
        ])
        add_cat_syns("kurtas", [
            "kurtas", "kurta", "kurtis", "kurti", "pathani kurta", "pathani",
            "chikankari kurta",
        ])
        add_cat_syns("dresses", [
            "dresses", "dress", "midi dress", "wrap dress", "shirt dress",
            "halterneck dress", "draped dress", "gown", "frock",
        ])
        add_cat_syns("backpacks", [
            "backpacks", "backpack", "bag pack", "bagpack", "bag packs",
            "bagpacks", "rucksack", "rucksacks", "daypack", "daypacks",
            "school bag", "laptop bag", "travel bag",
        ])
        add_cat_syns("caps", [
            "caps", "cap", "baseball cap", "trucker cap", "running cap",
            "corduroy cap", "hat", "hats", "snapback", "topi",
        ])
        add_cat_syns("headphones", [
            "headphones", "headphone", "headsets", "headset",
            "earphones", "earphone", "wireless headphones",
            "over-ear headphones", "gaming headphones", "on-ear headphones", "earbuds",
        ])
        add_cat_syns("watches", [
            "watches", "watch", "wrist watch", "wrist watches", "wristwatch",
            "wristwatches", "timepiece", "smartwatch", "analog watch",
            "chronograph watch", "digital watch", "ghadi",
        ])
        add_cat_syns("wallets", [
            "wallets", "wallet", "bifold wallet", "trifold wallet",
            "card holder", "cardholder", "billfold", "purse", "batua",
        ])

        # Weak/generic cues (kept below MIN_CATEGORY_CONF unless refined)
        self.weak_category_hints: Dict[str, str] = {
            "shoes": "running shoes",
            "shoe": "running shoes",
            "jooti": "sandals",
            "jutti": "sandals",
            "joote": "sneakers",
            "joota": "sneakers",
            "bag": "backpacks",
        }

        # 2. Brand aliases (handle multi-word 'Kesar Loom' and lowercase matching)
        self.brand_synonyms: Dict[str, str] = {b.lower(): b for b in self.brands}

        # 3. Colour synonyms (English variants + multi-word + Hindi-Roman)
        self.colour_synonyms: Dict[str, str] = {c.lower(): c for c in self.colours}
        self.colour_synonyms.update({
            "gray": "grey",
            "charcoal": "grey",
            "charcoal grey": "grey",
            "slate": "grey",
            "ash": "grey",
            "slati": "grey",
            "saleti": "grey",
            "navy blue": "navy",
            "dark blue": "navy",
            "midnight blue": "navy",
            "olive green": "olive",
            "army green": "olive",
            "mehendi": "olive",
            "off white": "white",
            "off-white": "white",
            "ivory": "white",
            "safed": "white",
            "svet": "white",
            "kaala": "black",
            "kala": "black",
            "kaali": "black",
            "kali": "black",
            "kale": "black",
            "laal": "red",
            "lal": "red",
            "crimson": "red",
            "scarlet": "red",
            "neela": "blue",
            "neeli": "blue",
            "neele": "blue",
            "nila": "blue",
            "nili": "blue",
            "sky blue": "blue",
            "royal blue": "blue",
            "cobalt": "blue",
            "hara": "green",
            "hari": "green",
            "hare": "green",
            "peela": "yellow",
            "peeli": "yellow",
            "peele": "yellow",
            "pila": "yellow",
            "pili": "yellow",
            "mustard": "yellow",
            "gulabi": "pink",
            "gulaabi": "pink",
            "rose": "pink",
            "magenta": "pink",
            "bhura": "brown",
            "bhoora": "brown",
            "bhuri": "brown",
            "bhoori": "brown",
            "chocolate": "brown",
            "coffee": "brown",
            "cream": "beige",
            "khaki": "beige",
            "sand": "beige",
            "badami": "beige",
            "burgundy": "maroon",
            "wine": "maroon",
            "camel": "tan",
            "golden": "gold",
            "sunehra": "gold",
            "sunahra": "gold",
            "chandi": "silver",
            "chaandi": "silver",
        })

        # 4. Size synonyms
        self.letter_size_phrases: Dict[str, str] = {
            "extra small": "XS",
            "x small": "XS",
            "x-small": "XS",
            "xs": "XS",
            "small": "S",
            "s": "S",
            "medium": "M",
            "med": "M",
            "m": "M",
            "large": "L",
            "l": "L",
            "extra large": "XL",
            "x large": "XL",
            "x-large": "XL",
            "xl": "XL",
            "double xl": "XXL",
            "double extra large": "XXL",
            "xx large": "XXL",
            "xx-large": "XXL",
            "2xl": "XXL",
            "xxl": "XXL",
        }

        self.numeric_size_words: Dict[str, str] = {
            "6": "6", "six": "6", "chhe": "6", "che": "6",
            "7": "7", "seven": "7", "saat": "7",
            "8": "8", "eight": "8", "aath": "8",
            "9": "9", "nine": "9", "nau": "9",
            "10": "10", "ten": "10", "das": "10",
            "11": "11", "eleven": "11", "gyarah": "11",
            "28": "28", "twenty eight": "28", "athais": "28",
            "30": "30", "thirty": "30", "tees": "30",
            "32": "32", "thirty two": "32", "battis": "32",
            "34": "34", "thirty four": "34", "chautis": "34",
            "36": "36", "thirty six": "36", "chhattis": "36",
        }

        # 5. Number lexicons for price parsing (English + Hindi-Roman)
        self.num_units: Dict[str, float] = {
            "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
            "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
            "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
            # Hindi-Roman
            "ek": 1, "do": 2, "teen": 3, "chaar": 4, "char": 4,
            "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7,
            "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "baarah": 12,
            "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16,
            "satrah": 17, "satarah": 17, "atharah": 18, "unnis": 19,
        }
        self.num_tens: Dict[str, float] = {
            "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
            "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
            # Hindi-Roman
            "bees": 20, "pachees": 25, "pachis": 25, "tees": 30, "paintees": 35,
            "chaalis": 40, "chalis": 40, "pachaas": 50, "pachas": 50,
            "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
            # Common Hindi compound numbers around catalogue range
            "baais": 22, "teis": 23, "chaubis": 24, "chhabbis": 26, "sattais": 27,
            "athais": 28, "untees": 29, "battis": 32, "chautis": 34, "chhattis": 36,
            "paintalis": 45, "pachpan": 55, "painsath": 65, "pachhattar": 75, "pachasi": 85,
        }
        self.num_multipliers: Dict[str, int] = {
            "hundred": 100, "sau": 100, "sao": 100,
            "thousand": 1000, "hazaar": 1000, "hazar": 1000, "k": 1000,
        }
        # Hindi fractional prefixes
        self.hindi_fractions: Dict[str, Tuple[str, float]] = {
            "dedh": ("abs", 1.5),
            "dhai": ("abs", 2.5),
            "saadhe": ("add", 0.5),
            "sadhe": ("add", 0.5),
            "sava": ("add", 0.25),
            "paune": ("sub", 0.25),
        }

        # Max phrase lengths for greedy matching
        self.max_cat_len = max(len(k.split()) for k in self.category_synonyms)
        self.max_col_len = max(len(k.split()) for k in self.colour_synonyms)
        self.max_brand_len = max(len(k.split()) for k in self.brand_synonyms)
        self.max_size_len = max(
            max(len(k.split()) for k in self.letter_size_phrases),
            max(len(k.split()) for k in self.numeric_size_words),
        )
