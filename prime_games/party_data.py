"""Curated party puzzles. Never put answers in the visible filename."""
import random
import re
import unicodedata
from dataclasses import dataclass

GAMES={
    "geo":"Geo Hunt · اكتشف الموقع",
    "flag":"Flag Rush · خمن العلم",
    "scramble":"Word Shuffle · رتب الحروف",
    "trivia":"Trivia Rush · معلومات عامة",
    "reverse":"Mirror Words · اعكس الكلمة",
    "math":"Math Sprint · سرعة الحساب",
    "odd":"Odd One Out · المختلف",
    "cipher":"Secret Code · فك الشفرة",
    "sequence":"Next Up · أكمل المتتالية",
    "type":"Type Race · سباق الكتابة",
    "split":"Letter Split · فكك",
    "memory":"Flash Memory · ذاكرة خاطفة",
    "spot":"Spot the Difference · اكتشف الاختلاف",
    "count":"Shape Count · عد الأشكال",
    "hidden":"Hidden Symbol · الرمز المختلف",
}
# Representative coordinates for country guesses, not precise borders or centroids.
COUNTRIES={
    "co":("كولومبيا","Colombia",4.71,-74.07),
    "br":("البرازيل","Brazil",-15.79,-47.88),
    "ar":("الأرجنتين","Argentina",-34.60,-58.38),
    "pe":("بيرو","Peru",-12.05,-77.04),
    "cl":("تشيلي","Chile",-33.45,-70.67),
    "mx":("المكسيك","Mexico",19.43,-99.13),
    "us":("الولايات المتحدة","USA",38.90,-77.04),
    "ca":("كندا","Canada",45.42,-75.70),
    "fr":("فرنسا","France",48.86,2.35),
    "gb":("بريطانيا","United Kingdom",51.51,-0.13),
    "de":("ألمانيا","Germany",52.52,13.40),
    "it":("إيطاليا","Italy",41.90,12.49),
    "es":("إسبانيا","Spain",40.42,-3.70),
    "pt":("البرتغال","Portugal",38.72,-9.14),
    "gr":("اليونان","Greece",37.98,23.73),
    "nl":("هولندا","Netherlands",52.37,4.90),
    "no":("النرويج","Norway",59.91,10.75),
    "se":("السويد","Sweden",59.33,18.07),
    "fi":("فنلندا","Finland",60.17,24.94),
    "ch":("سويسرا","Switzerland",46.95,7.45),
    "tr":("تركيا","Turkey",39.93,32.86),
    "eg":("مصر","Egypt",30.04,31.24),
    "ma":("المغرب","Morocco",34.02,-6.84),
    "dz":("الجزائر","Algeria",36.75,3.06),
    "tn":("تونس","Tunisia",36.81,10.18),
    "sa":("السعودية","Saudi Arabia",24.71,46.68),
    "ye":("اليمن","Yemen",15.37,44.19),
    "ae":("الإمارات","UAE",24.45,54.38),
    "om":("عمان","Oman",23.59,58.41),
    "qa":("قطر","Qatar",25.29,51.53),
    "kw":("الكويت","Kuwait",29.38,47.99),
    "jo":("الأردن","Jordan",31.95,35.93),
    "iq":("العراق","Iraq",33.31,44.36),
    "jp":("اليابان","Japan",35.68,139.69),
    "kr":("كوريا الجنوبية","South Korea",37.57,126.98),
    "cn":("الصين","China",39.90,116.40),
    "in":("الهند","India",28.61,77.21),
    "pk":("باكستان","Pakistan",33.69,73.06),
    "th":("تايلاند","Thailand",13.76,100.50),
    "id":("إندونيسيا","Indonesia",-6.21,106.85),
    "my":("ماليزيا","Malaysia",3.14,101.69),
    "au":("أستراليا","Australia",-35.28,149.13),
    "nz":("نيوزيلندا","New Zealand",-41.29,174.78),
    "ke":("كينيا","Kenya",-1.29,36.82),
    "za":("جنوب أفريقيا","South Africa",-25.75,28.19),
    "ng":("نيجيريا","Nigeria",9.08,7.49),
    "ru":("روسيا","Russia",55.76,37.62),
    "et":("إثيوبيا","Ethiopia",9.03,38.74),
    "bi":("بوروندي","Burundi",-3.43,29.93),
    "mg":("مدغشقر","Madagascar",-18.88,47.51),
    "ug":("أوغندا","Uganda",0.35,32.58),
    "rw":("رواندا","Rwanda",-1.94,30.06),
    "tz":("تنزانيا","Tanzania",-6.16,35.75),
    "sn":("السنغال","Senegal",14.69,-17.44),
    "gh":("غانا","Ghana",5.56,-0.20),
    "uy":("أوروغواي","Uruguay",-34.90,-56.16),
    "be":("بلجيكا","Belgium",50.85,4.35),
}
ALIASES={"us":("أمريكا","امريكا","United States","US"),"gb":("المملكة المتحدة","UK","انجلترا","إنجلترا"),"sa":("المملكة العربية السعودية","KSA"),"ae":("الامارات العربية المتحدة","United Arab Emirates"),"kr":("كوريا","Korea"),"tr":("Türkiye",)}
# Public landmarks; exact site coordinates approximate, country guesses use the
# representative point above. Source titles are verified Commons file pages.
LOCATIONS=(
    ("co","كارتاخينا",10.423,-75.551,"Cartagena001.jpg"),
    ("co","بوغوتا",4.598,-74.076,"Vista del centro historico de Bogotá.jpg"),
    ("fr","برج إيفل",48.8584,2.2945,"EiffelTower.jpg"),
    ("jp","تقاطع شيبويا",35.6595,139.7005,"Shibuya Crossing in Tokyo.jpg"),
    ("it","الكولوسيوم",41.8902,12.4922,"Colosseum, Rome.jpg"),
    ("eg","أهرامات الجيزة",29.9792,31.1342,"The Pyramids of Giza in Egypt.jpg"),
    ("au","دار أوبرا سيدني",-33.8568,151.2153,"SydneyOperaHouse.jpg"),
)
TRIVIA=(
    ("ما أكبر محيط في العالم؟",("الهادئ","المحيط الهادئ","Pacific")),
    ("كم عدد أضلاع المثلث؟",("3","ثلاثة","ثلاث")),
    ("ما عاصمة اليابان؟",("طوكيو","Tokyo")),
    ("ما الكوكب المعروف بالكوكب الأحمر؟",("المريخ","Mars")),
    ("ما العنصر الكيميائي الذي رمزه O؟",("الأكسجين","Oxygen","اكسجين")),
    ("ما أسرع حيوان بري؟",("الفهد","الشيتا","Cheetah")),
    ("كم دقيقة في ساعتين؟",("120","مئة وعشرون")),
    ("أي دولة تقع فيها مدينة البتراء؟",("الأردن","Jordan")),
    ("ما أكبر كوكب في المجموعة الشمسية؟",("المشتري","Jupiter")),
    ("كم ضلعاً للسداسي؟",("6","ستة","ست")),
    ("ما عاصمة كندا؟",("أوتاوا","Ottawa")),
    ("ما الغاز الأكثر وفرة في الغلاف الجوي للأرض؟",("النيتروجين","Nitrogen")),
    ("ما عاصمة البرتغال؟",("لشبونة","Lisbon")),
    ("ما اسم أقرب نجم إلى الأرض؟",("الشمس","Sun")),
    ("في أي قارة تقع كينيا؟",("أفريقيا","Africa")),
)
TRIVIA += (
    ("ما عاصمة المغرب؟",("الرباط","Rabat")),
    ("ما عاصمة سلطنة عمان؟",("مسقط","Muscat")),
    ("ما عاصمة كينيا؟",("نيروبي","Nairobi")),
    ("أي كوكب تحيط به حلقات بارزة؟",("زحل","Saturn")),
    ("كم عدد الكواكب في النظام الشمسي؟",("8","ثمانية","ثمان")),
    ("ما رمز عنصر الحديد؟",("Fe",)),
    ("ما رمز عنصر الذهب؟",("Au",)),
    ("كم عدد أيام الأسبوع؟",("7","سبعة")),
    ("كم ثانية في الدقيقة؟",("60","ستون")),
    ("كم عدد أضلاع المثمن؟",("8","ثمانية")),
    ("ما ناتج تربيع العدد 9؟",("81",)),
    ("في أي قارة تقع تشيلي؟",("أمريكا الجنوبية","South America")),
    ("في أي دولة يقع تاج محل؟",("الهند","India")),
    ("في أي دولة تقع مدينة برشلونة؟",("إسبانيا","Spain")),
    ("ما عاصمة فنلندا؟",("هلسنكي","Helsinki")),
    ("ما عاصمة نيوزيلندا؟",("ويلينغتون","ويلنجتون","Wellington")),
    ("ما العضو الذي يضخ الدم؟",("القلب","Heart")),
    ("ما اسم عملية تحول السائل إلى غاز؟",("التبخر","Evaporation")),
    ("أي حاسة يستخدمها الأنف؟",("الشم","Smell")),
    ("كم ضلعًا للمربع؟",("4","أربعة")),
    ("ما أكبر قارة من حيث المساحة؟",("آسيا","Asia")),
    ("ما اللغة الرسمية الأساسية في البرازيل؟",("البرتغالية","Portuguese")),
    ("أي محيط يقع بين أفريقيا وأستراليا؟",("الهندي","المحيط الهندي","Indian Ocean")),
    ("في أي دولة تقع مدينة جاكرتا؟",("إندونيسيا","Indonesia")),
    ("ما وحدة قياس شدة التيار الكهربائي؟",("أمبير","امبير","Ampere")),
)
WORDS=("مكتبة","حاسوب","مغامرة","كريستال","منافسة","موسيقى","مجرة","تلسكوب","برتقال","فراشة","محيط","سفينة","منطاد","مفاتيح","صاروخ","جزيرة","كنز","مطرقة","سحاب","بوصلة","فانوس","حديقة","زرافة","منارة")
ODD=(
    ("تفاح · موز · برتقال · سيارة","سيارة"),
    ("حديد · ذهب · نحاس · قطن","قطن"),
    ("أسد · نمر · فهد · بطريق","بطريق"),
    ("مربع · مثلث · دائرة · كتاب","كتاب"),
    ("الرياض · القاهرة · طوكيو · المحيط","المحيط"),
    ("أحمر · أزرق · أخضر · اثنان","اثنان"),
    ("قلم · دفتر · ممحاة · جبل","جبل"),
    ("صيف · شتاء · خريف · صباح","صباح"),
)
WORDS += ("أطلس","مرجان","مذنب","موسيقي","مسرح","كوكب","بركان","محيط","شلال","منجم","شعاع","نجمة","بستان","رحالة","متحف","كمان","قرطاس","مخترع","حصان","غيمة","سنجاب","زمرد","نخلة","مرصد","سروال","مظلة","حداد","فلكي","مدرسة","جوهرة")
WORDS=tuple(dict.fromkeys(WORDS))
ODD += (("مريخ · زحل · عطارد · حوت","حوت"),("حاسوب · هاتف · لوح رقمي · تفاحة","تفاحة"),("ساعة · دقيقة · ثانية · متر","متر"),("أسطوانة · مكعب · كرة · قمر صناعي","قمر صناعي"))
TYPE=("المنافسة تبدأ الآن","السرعة تحتاج إلى تركيز","كل خطوة تصنع الفرق","المجرة مليئة بالأسرار","برايم تجمع الأصدقاء","الصبر مفتاح الفوز","النجوم تضيء طريقنا")


TYPE += ("المغامرة تنتظر من يجرؤ","الفكرة الصغيرة تصنع الفرق","تتألق السماء عند الغروب","لنبدأ تحدي الأبطال","الهدوء يساعد على التركيز","كل سؤال فرصة جديدة","تعاون الفريق سر النجاح")


def normalize(value):
    value=unicodedata.normalize("NFKC",str(value)).casefold()
    value="".join(c for c in value if unicodedata.category(c)!="Mn" and c!="ـ")
    value=value.translate(str.maketrans("أإآٱىة","اااايه"))
    value="".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
    return " ".join(re.sub(r"[^\w\s]"," ",value).split())


def country_aliases(code):
    ar,en,_,_=COUNTRIES[code]
    return (ar,en,*ALIASES.get(code,()))


def parse_guess(text):
    # Country name or decimal latitude,longitude; never eval user input.
    key=normalize(text)
    for code,(ar,en,lat,lon) in COUNTRIES.items():
        if key in {normalize(x) for x in country_aliases(code)}:
            return ar,lat,lon
    m=re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,،]\s*(-?\d+(?:\.\d+)?)\s*",text)
    if m:
        lat,lon=map(float,m.groups())
        if -90<=lat<=90 and -180<=lon<=180:
            return f"{lat:.2f}, {lon:.2f}",lat,lon
    return None


@dataclass(frozen=True)
class Puzzle:
    prompt:str
    answers:tuple
    image_key:str=""
    location:tuple=()
    flash:str=""
    visual:tuple=()
    image_text:str=""


def puzzles_for(game,count,rng=None):
    rng=rng or random
    if game=="geo":
        return [Puzzle("في أي دولة أو موقع التقطت هذه الصورة؟ اكتب اسم الدولة أو إحداثيات lat,lon. تخمين واحد لكل لاعب.",(),location=row) for row in rng.sample(LOCATIONS,min(count,len(LOCATIONS)))]
    if game=="flag":
        return [Puzzle("ما الدولة التي يمثلها هذا العلم؟",country_aliases(code),image_key=code) for code in rng.sample(list(COUNTRIES),count)]
    if game=="trivia":
        return [Puzzle(q,a) for q,a in rng.sample(TRIVIA,count)]
    if game=="odd":
        return [Puzzle("اختر المختلف: "+q,(a,)) for q,a in rng.sample(ODD,min(count,len(ODD)))]
    if game=="type":
        return [Puzzle("اكتب العبارة الظاهرة في الصورة.",(s,),image_text=s) for s in rng.sample(TYPE,min(count,len(TYPE)))]
    if game=="split":
        return [Puzzle("اكتب حروف الكلمة في الصورة مفصولة بمسافات وبالترتيب.",(" ".join(word),),image_text=word) for word in rng.sample(WORDS,count)]
    if game in {"scramble","reverse","cipher"}:
        result=[]
        for word in rng.sample(WORDS,count):
            if game=="scramble":
                chars=list(word)
                for _ in range(20):
                    rng.shuffle(chars)
                    if "".join(chars)!=word:break
                prompt="رتب الحروف: "+" · ".join(chars)
                answer=word
            elif game=="reverse":
                prompt="أعد الكلمة إلى ترتيبها الصحيح: "+word[::-1]
                answer=word
            else:
                letters="ابتثجحخدذرزسشصضطظعغفقكلمنهوي"
                plain=normalize(word)
                shift=rng.randint(1,5)
                enc="".join(letters[(letters.index(c)+shift)%len(letters)] if c in letters else c for c in plain)
                prompt=f"فك الشفرة: {enc} — أعد كل حرف {shift} للخلف في هذا الترتيب: {letters}"
                answer=plain
            result.append(Puzzle(prompt,(answer,)))
        return result
    result=[]
    for _ in range(count):
        if game=="math":
            a,b=rng.randint(3,30),rng.randint(2,12)
            op=rng.choice(("+","−","×"))
            value={"+":a+b,"−":a-b,"×":a*b}[op]
            result.append(Puzzle(f"{a} {op} {b} = ?",(str(value),)))
        elif game=="sequence":
            a,b=rng.randint(1,20),rng.randint(2,12)
            nums=[a+b*i for i in range(5)]
            result.append(Puzzle(" · ".join(map(str,nums[:4]))+" · ?",(str(nums[4]),)))
        elif game=="spot":
            grid=tuple(rng.randrange(4) for _ in range(16))
            idx=rng.randrange(16)
            other=list(grid);other[idx]=(other[idx]+1)%4
            result.append(Puzzle("أي خانة تغيرت بين اللوحتين؟ اكتب رقمها.",(str(idx+1),),visual=("spot",grid,tuple(other))))
        elif game=="count":
            grid=tuple(rng.randrange(4) for _ in range(36))
            target=rng.randrange(4)
            names=("الدوائر","المربعات","المثلثات","المعينات")
            result.append(Puzzle(f"كم عدد {names[target]} في اللوحة؟",(str(grid.count(target)),),visual=("count",grid,target)))
        elif game=="hidden":
            value=rng.randrange(4);idx=rng.randrange(25)
            grid=[value]*25;grid[idx]=(value+1)%4
            result.append(Puzzle("اكتب رقم الخانة التي تحتوي الرمز المختلف.",(str(idx+1),),visual=("hidden",tuple(grid),None)))
        elif game=="memory":
            value="".join(rng.choices("23456789",k=6))
            result.append(Puzzle("اكتب الرقم الذي ظهر قبل قليل",(value,),flash=value))
        else:
            raise ValueError("invalid_game")
    return result
