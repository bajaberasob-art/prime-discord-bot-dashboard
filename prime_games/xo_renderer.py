"""Pillow board for the new tactical XO modes."""
from PIL import Image, ImageDraw
from game_engine import create_luxury_canvas, draw_status_avatar
from prime_games.classic_renderer import _text


def render_xo(session, names, avatars):
    state = session["state"]
    board = state["board"]
    size = 5 if state["xo_mode"] == "grand" else 3
    target = 4 if size == 5 else 3
    image = create_luxury_canvas(1200, 760, "NEON BATTLE" if size == 3 else "GRAND ARENA",
                                 f"PRIME XO / {size}x{size} / MOVE {state.get('moves', 0)}",
                                 accent="#43E4FA")
    draw = ImageDraw.Draw(image)
    players = session["players"]
    colors = {"X": "#43E4FA", "O": "#FB719D"}
    used = state.get("freeze_used", [])
    for n, mark in enumerate(("X", "O")):
        x = 170 if n == 0 else 1030
        color = colors[mark]
        draw.rounded_rectangle((x-126, 200, x+126, 625), radius=26, fill="#111A2C", outline=color, width=3)
        avatar = avatars[n] if n < len(avatars) else Image.new("RGBA", (72, 72), "#29324A")
        draw_status_avatar(image, avatar, (x-36, 225), 72, status="winner" if session.get("winner_id")==players[n] else "alive")
        _text(draw, (x, 320), names[n][:18] if n < len(names) else mark, 20, "#E7F5FF", anchor="mm", bold=True)
        _text(draw, (x, 380), mark, 60, color, anchor="mm", bold=True)
        _text(draw, (x, 442), f"{len(state['pieces'][mark])}/{target} PIECES", 19, color, anchor="mm")
        _text(draw, (x, 490), "FREEZE USED" if mark in used else "FREEZE READY", 17, "#94A5BD" if mark in used else "#A3F6FF", anchor="mm")
        if session.get("status")=="active" and session.get("current_player_id")==players[n]:
            _text(draw, (x, 570), "YOUR TURN", 20, color, anchor="mm", bold=True)
    cell = 140 if size == 3 else 88
    x0, y0 = 600-size*cell//2, 205
    oldest = {indices[0] for indices in state["pieces"].values() if len(indices) >= target}
    for i, mark in enumerate(board):
        x, y = x0+i%size*cell, y0+i//size*cell
        endx, endy = x+cell-8, y+cell-8
        frozen = i == state.get("blocked")
        won = i in state.get("winning_line", [])
        edge = "#79F2A4" if won else "#BCEBFF" if frozen else colors.get(mark, "#344766")
        draw.rounded_rectangle((x,y,endx,endy), radius=12, fill="#25465D" if frozen else "#142237", outline=edge, width=5 if won or i==state.get("last_move") else 2)
        _text(draw, ((x+endx)//2,(y+endy)//2), mark or ("ICE" if frozen else i+1),
              48 if mark else 22, edge, anchor="mm", bold=bool(mark))
        if i in oldest and not won:
            _text(draw, ((x+endx)//2,endy-12), "NEXT OUT", 11, "#FACC80", anchor="mm")
    status = session.get("status")
    footer = ("VICTORY " + ("X" if session.get("winner_id")==players[0] else "O")) if session.get("winner_id") else "DRAW" if status=="finished" else "CLOSED" if status!="active" else f"CONNECT {target} / ONE FREEZE PER PLAYER"
    _text(draw, (600, 700), footer, 24, "#79F2A4" if session.get("winner_id") else "#DCEEFF", anchor="mm", bold=True)
    return image
