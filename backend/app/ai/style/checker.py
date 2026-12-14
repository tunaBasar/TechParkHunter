"""Yapay zeka kokusu denetimi: yasaklı kalıplar (TR/EN), parantez içi
açıklama/çeviri, uzun tire, şablon açılış/kapanışlar ve örnek havuzuyla
8 kelimelik örtüşme.

`check_style(text, lang)` sorun listesi döner; boş liste = geçti.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from app.ats.engine import fold

# Kalıplar fold() edilmiş metinde aranır (küçük harf, Türkçe karakter sadeleşmiş).
# Kök biçimler kullanılır: "tutku" -> tutkulu, tutkuyla, tutkum...
BANNED_TR = [
    r"tutku\w*", r"heyecan\w*", r"dinamik ekib\w*", r"dinamik bir ekip\w*",
    r"ekibinizin bir parcasi", r"ekibinize katkida bulun\w*", r"deger katmak", r"deger kat\w*",
    r"katma deger", r"sinerji\w*", r"vizyoner", r"en iyi versiyon\w*",
    r"kendimi gelistirmeye acik", r"surekli ogrenmeye acik", r"ogrenmeye ac\w*",
    r"hizli ogrenen", r"takim oyuncusu", r"problem cozme yetenegi\w*",
    r"analitik dusunme yetenegi\w*", r"sonuc odakli", r"detay odakli", r"cozum odakli",
    r"yuksek motivasyon\w*", r"motive bir", r"sizinle tanismak\w*",
    r"degerli vaktiniz\w*", r"degerli zamaniniz\w*", r"ilginiz icin tesekkur\w*",
    r"basvurumu degerlendirmeniz\w*", r"olumlu donus\w*", r"geri donusunuzu bekliyor\w*",
    r"saygilarimla arz ederim", r"bicilmis kaftan",
    r"musait oldugunuz bir zamanda", r"kariyer yolculug\w*", r"yolculugum\w*",
    r"en buyuk hayal\w*", r"hayalimdeki", r"ilham verici", r"son teknoloji",
    r"yenilikci cozumler", r"fark yarat\w*", r"etkileyici", r"essiz", r"benzersiz",
    r"oncu bir", r"lider bir sirket", r"sektorunun lider\w*", r"guclu bir altyapi",
    r"derinlemesine", r"kapsamli bir sekilde", r"uzerine basa basa", r"sunu belirtmek isterim",
    r"belirtmek isterim ki", r"ozetle", r"sonuc olarak", r"ayrica belirtmeliyim",
    r"merakla bekliyorum", r"bu firsat icin",
    r"umarim iyisinizdir", r"umarim iyisiniz", r"karsima cikt\w*", r"bunyenizde\w*",
    r"araniza katil\w*", r"aramiza katil\w*",
    r"uzun suredir takip ediyorum", r"vizyonunuz\w*", r"misyonunuz\w*",
    r"basariniza katki\w*", r"kendimi [\w ]{1,40} olarak goruyorum",
    r"sirket kulturunuz\w*", r"ekibinizin bir parcasi olmak",
    # adı verilmeyen içi boş eksik cümlesi ("Eksiklerim de var.")
    r"eksik(?:lerim|yanlarim|yonlerim|lerim olsa da) (?:de |da )?(?:var|olabilir)\b(?!\s*:)",
]

BANNED_EN = [
    r"i am writing to express", r"i'?m writing to express", r"i am writing to apply",
    r"i am excited to apply", r"i'?m excited to apply", r"i am thrilled", r"i'?m thrilled",
    r"thrilled to", r"excited to (?:apply|join|bring|contribute)", r"passion\w*",
    r"leverag\w*", r"delv\w*", r"fast[- ]paced", r"dynamic team", r"dynamic environment",
    r"team player", r"go[- ]getter", r"self[- ]starter", r"results[- ]driven",
    r"detail[- ]oriented", r"hard[- ]working", r"synerg\w*", r"cutting[- ]edge",
    r"state[- ]of[- ]the[- ]art", r"innovative solutions", r"tapestry", r"testament to",
    r"in today'?s (?:fast|ever|rapidly|digital|competitive)\w*", r"ever[- ]evolving",
    r"rapidly evolving", r"landscape", r"realm", r"navigat\w* the", r"embark\w*",
    r"journey", r"seamless\w*", r"robust", r"spearhead\w*", r"elevat\w*", r"empower\w*",
    r"unlock\w*", r"harness\w*", r"foster\w*", r"pivotal", r"paramount", r"myriad",
    r"plethora", r"meticulous\w*", r"showcas\w*", r"underscore\w*", r"bolster\w*",
    r"perfect fit", r"ideal candidate", r"unique blend", r"wealth of experience",
    r"proven track record", r"hit the ground running", r"value[- ]add\w*", r"add value",
    r"make a meaningful impact", r"meaningful impact", r"strong work ethic",
    r"think outside the box", r"wear many hats", r"i believe i would be",
    r"i am confident that", r"i'?m confident that", r"look(?:ing)? forward to hearing from you",
    r"thank you for (?:your )?(?:time and )?consideration", r"thank you for considering",
    r"please do not hesitate", r"don'?t hesitate to", r"to whom it may concern",
    r"dear sir or madam", r"esteemed", r"i would welcome the opportunity",
    r"would love the opportunity", r"aligns? (?:perfectly )?with my", r"deeply resonat\w*",
    r"resonates? with me", r"it is worth noting", r"moreover", r"furthermore",
    r"in conclusion", r"additionally,",
    r"i hope (?:this|my) (?:e-?mail|message) finds you well", r"hope you'?re (?:doing )?well",
    r"i came across", r"eager to (?:contribute|join|learn|apply)", r"valuable asset",
    r"thrive in", r"throughout my (?:career|studies|academic)", r"i have come to understand",
    r"what i have found most", r"what drew me", r"i admire your", r"your (?:company'?s )?mission",
    r"innovative culture", r"i look forward to the opportunity",
    r"would be a great fit", r"great fit for", r"keen interest", r"genuinely excited",
    r"i (?:also |still )?have (?:some )?(?:gaps|weaknesses|areas to improve)\b(?!\s*:)",
]

TEMPLATE_OPENINGS = {
    "tr": [r"^\s*(?:sayin|degerli) (?:yetkili|ik|insan kaynaklari)\w*",
           r"^\s*ilaninizi (?:buyuk )?(?:bir )?(?:ilgiyle|heyecanla)",
           r"^\s*ben \w+(?: \w+)?,? \w+ (?:mezunu|ogrencisi)"],
    "en": [r"^\s*dear hiring manager", r"^\s*my name is \w+",
           r"^\s*i am (?:a|an) (?:highly )?(?:motivated|passionate|dedicated)",
           r"^\s*hello,? i'?m reaching out"],
}
TEMPLATE_CLOSINGS = {
    "tr": [r"geri donusunuzu (?:sabirsizlikla )?bekliyorum\W*$",
           r"vakit ayirdiginiz icin tesekkur ederim\W*$"],
    "en": [r"i look forward to hearing from you\W*$", r"thank you for your time\W*$",
           r"best of luck\W*$"],
}

_EM_DASH = re.compile(r"[—―]|(?<=\w) ?-- ?(?=\w)")
_EN_DASH_PUNCT = re.compile(r"\s–\s")
_PAREN = re.compile(r"\(([^()]{1,200})\)")
# İzinli parantez içerikleri: kısaltma (AWS), sayı/yıl (2023), yüzde, ölçü.
_PAREN_OK = re.compile(r"^\s*(?:[A-Z0-9][A-Z0-9.+#&/ -]{0,9}|[\d.,%+\- /–]+)\s*$")
_WORD = re.compile(r"[\w'’+#]+", re.U)


@dataclass
class StyleIssue:
    kind: str       # banned_phrase | parenthetical | dash | template_opening | template_closing | overlap
    match: str
    message: str
    start: int = -1

    def to_dict(self) -> dict:
        return asdict(self)


def _compile(patterns):
    return [re.compile(r"(?<![a-z0-9])(?:" + p + r")(?![a-z0-9])") for p in patterns]


_BANNED = {"tr": _compile(BANNED_TR), "en": _compile(BANNED_EN)}


def banned_patterns(lang: str) -> list[str]:
    return BANNED_TR if lang == "tr" else BANNED_EN


def check_style(text: str, lang: str = "en", examples: list[str] | None = None,
                overlap_n: int = 8) -> list[StyleIssue]:
    """Sorunları döner. Her iki dilin yasaklı listesi de taranır (karışık
    metinlerde de kokuyu yakalamak için); şablon kontrolü metnin diline göre."""
    issues: list[StyleIssue] = []
    folded = fold(text)
    for lg in ("tr", "en"):
        for pat in _BANNED[lg]:
            for m in pat.finditer(folded):
                issues.append(StyleIssue("banned_phrase", text[m.start():m.end()],
                                         f"Yasaklı/klişe ifade: '{text[m.start():m.end()]}'",
                                         m.start()))
    for m in _PAREN.finditer(text):
        inner = m.group(1)
        if not _PAREN_OK.match(inner) and re.search(r"[^\W\d_]", inner):
            issues.append(StyleIssue("parenthetical", m.group(0),
                                     "Parantez içinde açıklama/çeviri kullanma", m.start()))
    for m in _EM_DASH.finditer(text):
        issues.append(StyleIssue("dash", m.group(0), "Uzun tire (—) kullanma", m.start()))
    en_dashes = list(_EN_DASH_PUNCT.finditer(text))
    if len(en_dashes) > 1:
        issues.append(StyleIssue("dash", "–", "Cümle içinde tireyi bu kadar sık kullanma",
                                 en_dashes[0].start()))
    lg = "tr" if lang == "tr" else "en"
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    last = next((ln for ln in reversed(text.splitlines()) if ln.strip()), "")
    for pat in TEMPLATE_OPENINGS[lg]:
        if re.search(pat, fold(first)):
            issues.append(StyleIssue("template_opening", first.strip()[:80],
                                     "Şablon açılış; doğrudan konuya gir", 0))
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    tail = fold(" ".join(paras[-2:]) if paras else last)
    for pat in TEMPLATE_CLOSINGS[lg]:
        for line in tail.splitlines():
            if re.search(pat, line.strip()):
                issues.append(StyleIssue("template_closing", line.strip()[:80],
                                         "Şablon kapanış cümlesi", -1))
    if examples:
        hit = find_overlap(text, examples, overlap_n)
        if hit:
            issues.append(StyleIssue("overlap", hit,
                                     f"Örnek metinle {overlap_n}+ kelimelik örtüşme; kopya olamaz"))
    return issues


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(fold(text))]


def ngrams(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def find_overlap(text: str, examples: list[str], n: int = 8) -> str | None:
    """Metinle herhangi bir örnek arasında n kelimelik ortak dizi varsa onu döner."""
    grams = ngrams(_words(text), n)
    if not grams:
        return None
    for ex in examples:
        common = grams & ngrams(_words(ex), n)
        if common:
            return " ".join(sorted(common)[0])
    return None


def style_rules(lang: str) -> str:
    """Yazım görevlerinin sistem mesajına eklenen kurallar."""
    sample = ", ".join(p.replace("\\w*", "").replace("(?:", "").replace(")", "")
                       for p in banned_patterns(lang)[:25])
    if lang == "tr":
        return ("Yazım kuralları: sade, somut, insan gibi yaz. Klişe ve abartılı sıfat kullanma "
                f"(ör. {sample}). Parantez içinde açıklama ya da çeviri yazma. Uzun tire (—) "
                "kullanma. Şablon açılış/kapanış cümlesi kurma; doğrudan konuya gir. Somut "
                "olguları (proje, teknoloji, sonuç) kısa cümlelerle anlat. Aynı olguyu iki kez söyleme. "
                "Eksik yönden söz edeceksen somut adını ver, yoksa hiç yazma. İmza, e-posta ya da "
                "telefon satırı yazma.")
    return ("Writing rules: plain, specific, human. No cliches or inflated adjectives "
            f"(e.g. {sample}). No parenthetical explanations or translations. No em dashes. "
            "No template openings or closings; get to the point. State concrete facts "
            "(projects, technologies, results) in short sentences. Do not state a fact twice. "
            "Mention a gap only by naming it concretely, otherwise leave it out. Do not write "
            "signature, email or phone lines.")
