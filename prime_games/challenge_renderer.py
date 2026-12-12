"""Compatibility entry for Eclipse skill challenges."""
from prime_games.eclipse_skills import challenge as render_challenge
from prime_games.visual_kit import THEMES as _THEMES
THEMES={k:(_THEMES[k].title,_THEMES[k].accent) for k in ("math","sequence","color")}
