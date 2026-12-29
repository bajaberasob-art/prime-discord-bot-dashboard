"""Build the static Discord reference card with python -m aigon.art."""
import base64
import subprocess
import cairosvg
from . import ASSETS, COLORS


def ink(code):
    values = [int(code[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4) for v in values]
    return "#090a0e" if sum(c*v for c, v in zip((.2126, .7152, .0722), linear)) > .19 else "#fff"


def build():
    assert len(COLORS) == len(set(COLORS)) == 90
    coin = subprocess.check_output(["magick", str(ASSETS/"aigon.webp"), "png:-"])
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1500" height="1536">
<defs>
<radialGradient id="bg" cy="0" r="1"><stop stop-color="#392c18"/><stop offset=".42" stop-color="#151417"/><stop offset="1" stop-color="#08090c"/></radialGradient>
<linearGradient id="g"><stop stop-color="#885828"/><stop offset=".45" stop-color="#ffe7a7"/><stop offset="1" stop-color="#9e6b2b"/></linearGradient>
</defs><rect width="1500" height="1536" fill="url(#bg)"/>
<path d="M65 22H1435L1478 65V1471L1435 1514H65L22 1471V65Z" fill="none" stroke="url(#g)" stroke-width="3"/>
<g fill="none" stroke="url(#g)" stroke-width="2">
<path d="M63 135H295M1205 135H1437M63 1443H550M950 1443H1437"/>
<path d="M300 135l12 -12 12 12 -12 12Z M1176 135l12 -12 12 12 -12 12Z" fill="#f9ce76"/>
</g><image x="348" y="42" width="185" height="185" xlink:href="data:image/png;base64,{base64.b64encode(coin).decode()}"/>
<text x="571" y="126" font-size="82" font-family="DejaVu Serif" font-weight="bold" fill="#fff2d4">A I G E S</text>
<text x="576" y="185" font-size="33" font-family="DejaVu Sans" fill="#fbd48c">C O L O R   C O L L E C T I O N</text>
<text x="750" y="1456" font-size="34" font-family="DejaVu Sans" text-anchor="middle" fill="#f2cb87">✦   A I G O N   •   90   ✦</text>
<g font-family="DejaVu Sans" font-size="54" font-weight="bold" text-anchor="middle">''']
    for i, code in enumerate(COLORS):
        x, y = 66 + i%10*138, 260 + i//10*124
        parts.append(f'''<g transform="translate({x},{y})">
<rect y="5" width="126" height="108" rx="23" fill="#030406"/>
<rect width="126" height="108" rx="23" fill="{code}" stroke="#ffffff" stroke-opacity=".33" stroke-width="2"/>
<path d="M8 22Q10 7 25 7H99" stroke="#fff" opacity=".45" stroke-width="3" fill="none"/>
<text x="63" y="73" fill="{ink(code)}">{i+1}</text></g>''')
    parts.append("</g></svg>")
    cairosvg.svg2png(bytestring="".join(parts).encode(), write_to=str(ASSETS/"aigon-colors.png"))


if __name__ == "__main__":
    build()
