"""Stable English Discord role names for AIGON color slots.

Slot IDs remain the purchase keys; names are cosmetic and never used to
identify, bind or grant a role.
"""
from functools import lru_cache

from . import COLORS

# One distinct name per original swatch, in the original published order.
PALETTE_NAMES = (
    "Yellow", "Amber", "Golden Orange", "Dark Orange", "Tangerine",
    "Vermilion", "Coral Red", "Cherry Red", "Raspberry", "Crimson",
    "Buttercream", "Vanilla", "Apricot", "Peach", "Sandy Orange",
    "Salmon", "Rose Pink", "Bubblegum Pink", "Cotton Candy", "Blush Pink",
    "Burgundy", "Carmine", "Ruby Pink", "Hot Pink", "Electric Pink",
    "Magenta", "Orchid", "Amethyst", "Royal Purple", "Deep Violet",
    "Lavender Mist", "Lilac Mist", "Light Orchid", "Soft Lavender", "Lilac",
    "Periwinkle", "Soft Indigo", "Cornflower Blue", "Powder Blue", "Ice Blue",
    "Deep Indigo", "Indigo", "Royal Blue", "Ultramarine", "Azure",
    "Bright Blue", "Cerulean", "Sky Blue", "Deep Sky Blue", "Cyan Blue",
    "Deep Teal", "Petrol Blue", "Dark Cyan", "Teal", "Turquoise",
    "Aqua Green", "Aquamarine", "Mint Green", "Seafoam", "Pale Mint",
    "Forest Green", "Emerald", "Leaf Green", "Kelly Green", "Spring Green",
    "Lime Green", "Chartreuse", "Yellow Green", "Lemon Lime", "Light Yellow",
    "Saddle Brown", "Copper", "Caramel", "Bronze", "Sand",
    "Wheat", "Cream", "Ivory Pink", "Dusty Rose", "Taupe",
    "White", "Pearl Gray", "Silver", "Cool Gray", "Slate Gray",
    "Steel Gray", "Charcoal", "Dark Slate", "Midnight Gray", "Off Black",
)

# Familiar pure shades not present in the original palette help name custom
# colors naturally (e.g. #FF0000 is Red, not the closest coral or pink).
_STANDARD_SWATCHES = (
    ("#FF0000", "Red"), ("#00FF00", "Green"), ("#0000FF", "Blue"),
    ("#FFFF00", "Yellow"), ("#FFA500", "Orange"), ("#800080", "Purple"),
    ("#FFC0CB", "Pink"), ("#000000", "Black"), ("#808080", "Gray"),
    ("#A52A2A", "Brown"), ("#00FFFF", "Cyan"), ("#000080", "Navy Blue"),
    ("#FFD700", "Gold"), ("#008000", "Dark Green"),
)

def _rgb(code):
    return tuple(int(code[i:i+2], 16) for i in (1, 3, 5))


@lru_cache(maxsize=512)
def _nearest_name(code):
    """Weighted RGB distance, deterministic for the same configured color."""
    rgb = _rgb(code)
    candidates = (*zip(COLORS, PALETTE_NAMES), *_STANDARD_SWATCHES)

    def distance(candidate):
        r, g, b = _rgb(candidate[0])
        red_mean = (rgb[0] + r) / 2
        return ((2 + red_mean / 256) * (rgb[0] - r)**2
                + 4 * (rgb[1] - g)**2
                + (2 + (255 - red_mean) / 256) * (rgb[2] - b)**2)

    return min(candidates, key=distance)[1]


def color_role_name(key, rule=None):
    """Resolve an English role name without changing the numbered catalog."""
    rule = rule or {}
    number = int(key)
    primary = PALETTE_NAMES[number - 1] if 1 <= number <= len(PALETTE_NAMES) else _nearest_name(rule["hex"].upper())
    secondary = rule.get("secondary_hex")
    if not secondary:
        return primary
    second = _nearest_name(secondary.upper())
    return f"{primary} Gradient" if primary == second else f"{primary} to {second} Gradient"


def catalog_color_names(items):
    return {key: color_role_name(key, rule) for key, rule in items.items() if key.isdecimal()}
