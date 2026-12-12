"""Single catalog for the existing real-time visual games, without duplicate cogs."""

LEGACY_GAMES={
    "roulette_royale":("روليت الملوك","RouletteRoyale",3,10,"#EAC35E","ROULETTE ROYALE"),
    "musical_chairs":("الكراسي الموسيقية","MusicalChairs",3,10,"#55E1BA","MUSICAL CHAIRS"),
    "mafia":("المافيا الملكية","Mafia",5,15,"#E65C7A","MAFIA ROYALE"),
    "uno_visual":("أونو المرئية","VisualUNO",2,8,"#F5B154","VISUAL UNO"),
    "buckshot":("المواجهة التكتيكية","Buckshot",2,6,"#A58BFF","TACTICAL DUEL"),
    "bank_heist":("عملية البنك","BankHeist",3,8,"#56B7FF","THE HEIST"),
    "blind_vaults":("مزاد الخزائن","BlindVaults",2,8,"#FFD274","BLIND VAULTS"),
    "connect4_power":("توصيل أربعة بالقدرات","Connect4Power",2,2,"#F36F9D","POWER CONNECT 4"),
}


def catalog_rows():
    return [{"key":key,"name":entry[0],"min_players":entry[2],"max_players":entry[3],"reward_coins":None,"runtime":"realtime"} for key,entry in LEGACY_GAMES.items()]
