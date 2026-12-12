"""Réponses automatiques par mot-clé (onglet Commentaires → Mot-clé).

Une règle = des mots (BETA, bêta…), des variantes du message privé ({pseudo} = la personne) et de la réponse
publique, chacune tirée au hasard, les comptes et groupes de comptes visés (toujours choisis : jamais « tous les
comptes »), ses déclencheurs (`triggers` : "comment", "dm") et un interrupteur « Auto ». Un commentaire correspond
quand il contient l'un des mots en mot entier, sans tenir compte des majuscules ni des accents : « BETA », « beta »,
« Bêta », « je veux la bêta ! » correspondent à BETA ; « alphabetaxx » non.

Comptes visables, canaux, longueurs, fenêtres et débits viennent de l'adaptateur. Canaux d'un commentaire : message privé si la plateforme et la règle le permettent, puis réponse
publique si la règle en a une ; sinon réponse publique seule ; rien à envoyer : état `no_public_reply`.

Auto : dès l'arrivée du commentaire (webhook → auto_due) et à chaque tour de la tâche planifiée (cm_jobs) en repli,
chaque personne qui a écrit le mot dans les PRIVATE_REPLY_DAYS derniers jours reçoit la réponse, une seule fois par
règle et par déclencheur (cm_keyword_sends). Un envoi refusé est noté et n'est pas retenté : la personne reste dans la
liste à contacter à la main.

- `match` : « word » (défaut, ci-dessus) ou « exact » : le commentaire, sans @mentions, émojis, ponctuation, formules
  de politesse (POLITE) ni mots d'une demande (FILLER), EST l'un des mots (« SHEET », « Sheet please »,
  « mándame la partitura », « 楽譜をください » ; pas « what is this sheet music ») ; il peut enchaîner plusieurs mots
  de la règle (« sheet pdf ») ; une règle a jusqu'à MAX_WORDS mots ;
- `flags` : la règle se déclenche aussi sur un commentaire qui porte l'une de ces étiquettes (mots OU étiquette) ;
- références : les messages citent {url_music}… (services/cm_references) ; sans valeur pour la publication du
  commentaire, la variante n'est pas utilisable ; aucune variante utilisable : rien n'est envoyé, aucun envoi noté
  (la règle enverra dès que la valeur sera posée) ;
- `per_post` : une fois par personne ET par publication ;
- un commentaire dont les étiquettes disent « personne ne répond » (reply_mode never) n'est jamais envoyé ;
- liens music.chapote.fr du message privé : un code de suivi ?b=… propre à la personne, déclaré dans la boutique à
  l'envoi (tracked_message ; l'aperçu et la liste à la main montrent le lien de la vidéo).
"""
import contextlib
import functools
import logging
import random
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmComment, CmGroup, CmGroupAccount, CmKeywordRule, CmKeywordSend
from src.services import cm_events
from src.services import cm_inbox as inbox
from src.services import cm_references as refs_svc
from src.services import cm_service as cm
from src.services import platforms
from src.services.cm_tenant import Tenant

logger = logging.getLogger("cm.keywords")

MAX_RULES = 20
MAX_WORDS = 80               # une règle « exacte » multilingue (SHEET dans 30 langues) en a besoin
MAX_VARIANTS = 10
SENDS_PER_TICK = 30          # par tour (1 min), pour toute l'instance : plateformes sans débit propre
AUTO_SYNC_EVERY = timedelta(minutes=5)
SCAN_CHUNK = 200             # commentaires lus par tranche (les écartés ne comptent pas dans la limite)


def fold(s: str) -> str:
    """Minuscules, sans accents (é → e, œ reste œ), espaces simplifiés."""
    s = unicodedata.normalize("NFKD", s or "").casefold().replace("ı", "i")   # turc : « NOTASI » = « notası »
    # Toutes les marques (Mn, Mc, Me) : les accents, mais aussi voyelles et tons du thaï ou du devanagari, qui sinon
    # coupaient le mot en deux (ce ne sont pas des \w). Le hangeul se décompose en jamos : comparé replié des deux côtés.
    return re.sub(r"\s+", " ", "".join(ch for ch in s if unicodedata.category(ch)[0] != "M")).strip()


def clean_words(words: Iterable[str]) -> list[str]:
    out, seen = [], set()
    for w in words or []:
        w = re.sub(r"\s+", " ", str(w or "")).strip()
        if len(w) < 2 or fold(w) in seen:
            continue
        seen.add(fold(w))
        out.append(w[:40])
    return out[:MAX_WORDS]


def _pattern(words: Iterable[str]) -> Optional[re.Pattern]:
    parts = [re.escape(fold(w)) for w in words if fold(w)]
    if not parts:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(parts, key=len, reverse=True)) + r")(?!\w)")


def matches(text: Optional[str], words: Iterable[str]) -> bool:
    p = _pattern(words)
    return bool(p and text and p.search(fold(text)))


MATCH_MODES = ("word", "exact")

# Mode « exact » (03/12/2026 : toutes les langues courantes). Le commentaire, replié, sans @mentions, émojis ni
# ponctuation, puis sans les formules de politesse (POLITE), puis sans les mots d'une demande (FILLER), doit n'être
# fait QUE des mots de la règle (« partitura por favor », « mándame la partitura », « 楽譜をください », « 악보 주세요 »).
# Les listes sont écrites telles qu'on les tape : elles sont repliées comme le commentaire (casse, accents, apostrophes,
# hangeul en jamos, dakuten…). Garde-fous (revue du 03/12/2026, aucun faux positif sur les vrais commentaires) :
# - un remerciement n'est pas une demande : merci AVANT le mot (« thanks for the sheet », « merci pour la partition »,
#   « 谢谢乐谱 »), ou merci japonais / coréen (verbe en fin : « 악보 감사합니다 », « 楽譜ありがとう »), sans « s'il te
#   plaît » ni verbe de demande : pas de correspondance (« sheet, thanks », « die Noten, danke », « 樂譜謝謝 » : oui) ;
# - mots de la demande jamais ENTRE deux mots de la règle (« nota per nota », « nota a nota » = note pour note) ;
# - mot ambigu (AMBIGUOUS : « notes », « nota », « hoja », « tab »…) : seul (« Notes? ») ou avec une formule ou un verbe
#   de demande (« notas por favor ») ; avec seulement un article ou un émoji de réaction, non (« les notes »,
#   « notes 🔥 ») ;
# - verbes qui font aussi un constat (« kann », « hast », « tiene », « 有 ») : seulement en tête (« Kannst du die Noten
#   schicken? » oui, « ich kann die Noten » non) ; jamais « have », « got », « like », « is », « where », « easy »…
PLEASE = (
    # anglais
    "please", "pls", "plz", "plis", "pliz", "pleas", "pleez", "pretty please", "kindly",
    # langues romanes (pas « pf » seul : « pfff » = agacement)
    "por favor", "porfavor", "porfa", "porfis", "pfv", "pfvr", "xfa", "x favor", "per favore", "perfavore", "per piacere",
    "s'il vous plaît", "s'il te plaît", "sil vous plait", "sil te plait", "svp", "stp", "te rog", "vă rog",
    # germaniques, nordiques
    "bitte", "bitte schön", "bitteschön", "alsjeblieft", "alstublieft", "aub", "a.u.b.", "graag", "snälla",
    "vær så snill", "venligst",
    # slaves, grec, turc, hongrois
    "proszę", "prosím", "prosíme", "пожалуйста", "пж", "пжл", "пожалуйсто", "плиз", "плз", "будь ласка", "будьласка",
    "παρακαλώ", "lütfen", "kérem", "légyszi", "légyszíves", "légy szíves",
    # sémitiques, indiennes, Asie du Sud-Est
    "من فضلك", "لو سمحت", "رجاء", "رجاءً", "בבקשה", "कृपया", "tolong", "mohon", "xin", "po",   # pas « ạ » (vietnamien) : replié, il devient « a »
    "กรุณา", "ครับ", "คับ", "ค่ะ", "คะ", "จ้า", "หน่อย", "ด้วย",
    # japonais, coréen, chinois (écrits sans espaces : retirés là où ils sont, voir _NOSPACE)
    "ください", "下さい", "お願いします", "お願い致します", "お願いいたします", "お願い", "おねがいします", "おねがい",
    "よろしくお願いします", "よろしく", "宜しく",
    "주세요", "부탁해요", "부탁드려요", "부탁드립니다", "부탁합니다", "부탁", "제발",
    "请", "請", "麻烦", "麻煩", "拜托", "拜託",
)
THANKS = (
    "thanks", "thank you", "thankyou", "thank u", "thanks a lot", "thanks in advance", "thx", "tnx", "ty", "tysm", "tyvm",
    "tq", "gracias", "muchas gracias", "obrigado", "obrigada", "valeu", "grazie", "grazie mille", "merci",
    "merci beaucoup", "mulțumesc", "mersi", "danke", "danke schön", "dankeschön", "vielen dank", "dank je", "dank u",
    "bedankt", "tack", "takk", "tak", "dziękuję", "dzięki", "děkuji", "díky", "ďakujem", "спасибо", "дякую",
    "ευχαριστώ", "teşekkürler", "teşekkür ederim", "sağol", "sağ ol", "köszi", "köszönöm", "شكرا", "شكراً", "תודה",
    "धन्यवाद", "terima kasih", "makasih", "cảm ơn", "salamat", "ขอบคุณ",
    "谢谢", "謝謝", "感谢", "感謝", "多谢", "多謝",
) + (THANKS_AFTER := ("ありがとう", "ありがとうございます", "감사합니다", "감사해요", "고맙습니다", "고마워요"))
# THANKS_AFTER : verbe en fin de phrase, « 악보 감사합니다 » = merci pour la partition (jamais une demande seul).
POLITE = PLEASE + THANKS
REQUEST = (
    # anglais
    "can", "could", "would", "may", "send", "send me", "give", "give me", "share", "dm", "dm me", "inbox", "link", "drop",
    "post", "upload", "want", "wanna", "need", "would like", "i'd like", "can i have", "could i have", "may i have",
    "can i get", "could i get", "do you have", "have you got", "is there", "any",
    # français
    "veux", "voudrais", "aimerais", "peux", "pourrais", "pourriez", "pouvez", "envoie", "envoies", "envoyer", "envoyez",
    "donne", "donner", "donnez", "partage", "partager", "partagez", "avoir", "possible", "est-ce que",
    # espagnol, portugais, italien
    "quiero", "quisiera", "puedes", "podrías", "podría", "pasar", "pasa", "pasas", "pásame", "manda", "mandas", "mandar",
    "mándame", "envía", "enviar", "envíame", "dame", "darme", "compartir", "comparte", "compartes", "hay",
    "quero", "queria", "pode", "podes", "poderia", "mande", "envie", "passa", "compartilha", "tem",
    "voglio", "vorrei", "puoi", "potresti", "mandami", "mandare", "mandi", "inviami", "invia", "inviare", "dammi", "c'è",
    # allemand, néerlandais, nordiques
    "möchte", "hätte", "gern", "gerne", "schick", "schicke", "schicken", "schickst", "gib", "gibt es", "haben", "bekommen",
    "wil", "mag", "mag ik", "kun", "kunt", "stuur", "sturen", "få", "skicka",
    # polonais, tchèque, slovaque
    "poproszę", "poprosić", "daj", "dajcie", "wyślij", "wyślijcie", "mogę", "można", "poprosím", "pošlete", "pošli",
    "dejte", "dej", "můžete", "můžu",
    # russe, ukrainien, grec, turc, roumain, hongrois
    "скинь", "скиньте", "скинешь", "скинете", "дай", "дайте", "можно", "пришли", "пришлите", "есть", "нужны", "хочу",
    "будут", "можна", "є", "надішліть", "στείλε", "στείλτε", "μπορείς", "μπορείτε", "θέλω",
    "atar mısın", "atarmısın", "atar mısınız", "atabilir misin", "atabilir misiniz", "var mı", "varmı",
    "vreau", "poți", "puteți", "trimite", "trimiteți", "kérek", "küldd", "küldd el",
    # arabe, hébreu, hindi, indonésien, vietnamien, tagalog, thaï
    "ممكن", "أبي", "ابغى", "أريد", "ارسل", "أرسل", "عندك", "אפשר", "שלח", "תשלח", "भेजो", "भेजिए", "दो", "दीजिए",
    "minta", "boleh", "ada", "bagi", "kirim", "cho", "gửi", "được không", "pahingi", "pwede", "pakisend", "ขอ",
    # japonais, coréen, chinois
    "くれ", "ほしい", "欲しい", "ほしいです", "欲しいです", "が欲しい", "がほしい", "が欲しいです", "がほしいです", "ありますか", "ありませんか", "送って",
    "おくって", "もらえますか", "いただけますか", "頂けますか",
    "줘", "보내", "보내줘", "공유", "공유해", "공유해주세요", "있나요", "있어요", "있을까요",
    "求", "给我", "給我", "我要", "我想要", "想要", "可以", "能", "分享", "发", "發", "吗", "嗎", "呢", "有没有", "有沒有",
)
NEUTRAL = (
    # articles, pronoms, prépositions, liaisons (jamais « this », « my », « easy » : « this sheet 🔥 », « my notes »,
    # « easy notes 😂 » jugent ; jamais « where », « free », « sind », « da »…)
    "the", "a", "an", "for", "of", "to", "me", "i", "id", "i'd", "this song", "song", "you", "u", "and", "but", "too",
    "also", "again", "on",
    "je", "j'", "tu", "vous", "moi", "m'", "le", "la", "les", "l'", "un", "une", "des", "de", "du", "d'", "pour", "et",
    "aussi", "en",
    "el", "los", "las", "lo", "del", "para", "y", "también", "o", "os", "as", "do", "das", "dos", "um", "uma", "pra",
    "pro", "e", "il", "gli", "uno", "della", "dello", "dei", "degli", "delle", "per", "anche",
    "ich", "mir", "die", "der", "das", "den", "dem", "ein", "eine", "einen", "für", "du", "auch", "und",
    "ik", "het", "een", "voor", "jij", "jeg", "jag", "til", "till", "na",
    "мне", "на", "для", "а", "мені", "τις", "την", "τα", "το", "τη", "για", "için", "îmi", "pentru", "az", "el",
    "את", "dong", "kak", "bang", "min", "untuk", "mình", "em", "với", "nhé", "nha", "ad", "ng", "pa", "naman", "ของ",
    "を", "の", "は", "좀", "를", "을", "요", "一下", "的",
)
DETAILS = (
    # instrument, niveau, version : précisent une demande (« Noten für Klavier », « notas para violão »)
    "level", "expert", "beginner", "full", "complete", "version", "full version",
    "piano", "guitar", "violin", "drums", "drum", "ukulele", "keyboard", "flute", "cello", "sax", "saxophone", "bass",
    "guitare", "violon", "batterie", "complète", "guitarra", "batería", "violín", "completa", "completo", "versión",
    "violão", "teclado", "chitarra", "pianoforte", "violino", "batteria", "klavier", "gitarre", "geige", "schlagzeug",
    "gitaar", "viool", "gitar", "pianino", "gitara", "gitarę", "skrzypce", "klavír", "kytara",
    "пианино", "фортепиано", "гитара", "гитары", "гитару", "скрипка", "скрипки", "фортепіано", "гітара",
    "πιάνο", "κιθάρα", "βιολί", "piyano", "keman", "pian", "chitară", "vioară", "zongora", "gitár", "hegedű",
    "بيانو", "جيتار", "פסנתר", "גיטרה", "पियानो", "เปียโน", "กีตาร์",
    "ピアノ", "ギター", "バイオリン", "ドラム", "피아노", "기타", "钢琴", "鋼琴", "吉他", "小提琴", "鼓",
)
FILLER = REQUEST + NEUTRAL + DETAILS
# Verbes qui font aussi un constat : demande seulement en tête du commentaire (ordre de la question).
START_ONLY = ("kann", "kannst", "hast", "könntest", "könnten", "kan", "tienes", "tiene", "tenés", "有")
# Mots de règle qui sont aussi des mots de tous les jours (« notes », « nota » = note scolaire, « hoja » = feuille…).
AMBIGUOUS = ("notes", "note", "nota", "notas", "noten", "noter", "noder", "hoja", "hojas", "folha", "folhas", "foglio",
             "tab", "tabs", "cifra", "cifras", "notalar", "νότες", "नोट्स")
# Émojis qui accompagnent une demande ; tout autre symbole (🔥 😍 😂 👏…) fait d'un mot ambigu seul une réaction.
REQUEST_EMOJIS = frozenset("🙏🙌🥺🥹👉👇📩📨📥📄📃📝🎼🎵🎶🎹🎸🥁🎻❓❔✉")
_EXACT_MAX = 200             # au-delà (replié), ce n'est plus « le mot » : pas de correspondance exacte
_MARK = "\x01"               # place d'un mot de demande retiré (interdit entre deux mots de la règle)

# Écritures sans espaces entre les mots (et hangeul, dont les particules se collent au mot) : formules retirées là où
# elles sont, pas en mot entier. Hangeul en jamos (fold) : jamais au milieu d'une syllabe (pas suivi d'une voyelle
# ou d'une finale).
_NOSPACE_CH = r"฀-๿ᄀ-ᇿ぀-ヿ㄰-㆏㐀-䶿一-鿿가-힣豈-﫿"
_NOSPACE_RE = re.compile(f"[{_NOSPACE_CH}]")


def _norm(s: Optional[str], run: int = 2) -> str:
    """Repli + ponctuation, émojis et _ en espaces + lettres répétées ramenées à `run` (2 : « sheeeet » → « sheet » ;
    1 : « notesss » → « notes »)."""
    t = re.sub(r"[^\w\s]|_", " ", fold(s or ""))
    t = re.sub(r"(\w)\1{2,}", r"\1" * run, t)
    return re.sub(r"\s+", " ", t).strip()


def _strip_re(terms: Iterable[str], elongated: bool = False):
    """(motif en mot entier, motif sans espaces) qui retirent ces formules, repliées ; `elongated` : aussi la variante à
    dernière lettre doublée (« plss », « porfaa » ; pas pour FILLER : « to » donnerait « too »)."""
    spaced, nospace = set(), set()
    for w in terms:
        n = _norm(w)
        if not n:
            continue
        for v in ((n, n + n[-1]) if elongated else (n,)):
            (nospace if all(_NOSPACE_RE.match(ch) or ch == " " for ch in v) else spaced).add(v)

    def alt(xs):
        return "|".join(re.escape(x) for x in sorted(xs, key=len, reverse=True)) or r"(?!x)x"
    return (re.compile(r"(?<!\w)(?:" + alt(spaced) + r")(?!\w)"),
            re.compile(r"(?:" + alt(nospace) + r")(?![ᅠ-ᇿ])"))


_POLITE_RES = _strip_re(POLITE, elongated=True)
_PLEASE_RES = _strip_re(PLEASE, elongated=True)
_THANKS_RES = _strip_re(THANKS, elongated=True)
_THANKS_AFTER = frozenset(_norm(w) for w in THANKS_AFTER)
_FILLER_RES = _strip_re(FILLER)
_REQUEST_RES = _strip_re(REQUEST)
_DETAILS_RES = _strip_re(DETAILS)
_START_RE = re.compile(r"^(?:" + "|".join(re.escape(_norm(w)) + ("" if _NOSPACE_RE.match(w[-1]) else r"(?!\w)")
                                          for w in START_ONLY) + ")")
_AMBIGUOUS = frozenset(_norm(w) for w in AMBIGUOUS)


def _strip(t: str, res, mark: str = " ") -> str:
    for rx in reversed(res):                     # d'abord les écritures sans espaces, puis les mots entiers
        t = rx.sub(f" {mark} " if mark.strip() else " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _forms(text: Optional[str], mentions: bool = True, run: int = 2) -> list[str]:
    """Le texte replié (sans @mentions), puis sans politesse, puis sans les mots d'une demande (verbe de constat retiré
    seulement en tête ; chaque mot retiré laisse _MARK, ôté aux deux bouts : il en reste un ENTRE deux mots)."""
    t = fold(text or "")
    if mentions:
        t = re.sub(r"@[\w.]+", " ", t)
    light = _norm(t, run)
    polite = _strip(light, _POLITE_RES)
    marked = _strip(_START_RE.sub(_MARK, polite, count=1), _FILLER_RES, _MARK)
    return [light, polite, re.sub(f"{_MARK}(?:\\s*{_MARK})+", _MARK, marked).strip(f" {_MARK}")]


def bare(text: Optional[str]) -> str:
    """Texte réduit pour la correspondance exacte : replié (casse, accents), sans @mentions, émojis, ponctuation,
    formules de politesse ni mots d'une demande."""
    return re.sub(r"\s+", " ", _forms(text)[-1].replace(_MARK, " ")).strip()


def _variants(w: str) -> set[str]:
    """Graphies d'un mot de règle : telle quelle, ä/ö/ü en ae/oe/ue (« Notenblaetter »), arabe avec ou sans article
    collé (ال, بال, وال) et ة ou ه final (« النوته », « بالنوتة »)."""
    out = {w}
    lw = w.lower()
    if re.search("[äöü]", lw):
        out.add(lw.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue"))
    if re.fullmatch(r"[ؠ-ي]+", w):
        base = w[2:] if w.startswith("ال") and len(w) > 3 else w
        stems = {base}
        if base[-1] in "ةه":
            stems |= {base[:-1] + "ة", base[:-1] + "ه"}
        out |= {p + s for s in stems for p in ("", "ال", "بال", "وال")}
    return out


@functools.lru_cache(maxsize=256)
def _keys(words: tuple) -> frozenset:
    """Formes d'un mot de règle acceptées : telle quelle, sans politesse, sans mots d'une demande (un mot de règle qui
    EST une formule, « merci », « piano », reste trouvable tel quel)."""
    return frozenset(f for w in words for v in _variants(w) for f in _forms(v, mentions=False)
                     if f and _MARK not in f)


def _covered(t: str, keys: frozenset) -> bool:
    """`t` n'est fait que de mots de règle (séparés par une espace ; collés seulement contre une écriture sans
    espaces : « 楽譜pdf », pas « sheetsheet »)."""
    n, todo, seen = len(t), [0], {0}
    while todo:
        i = todo.pop()
        for k in keys:
            if not t.startswith(k, i):
                continue
            j = i + len(k)
            if j == n:
                return True
            nxt = j + 1 if t[j] == " " else (j if _NOSPACE_RE.match(t[j - 1]) or _NOSPACE_RE.match(t[j]) else None)
            if nxt is not None and nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return False


def _first(t: str, res) -> Optional[re.Match]:
    found = [m for m in (rx.search(t) for rx in res) if m]
    return min(found, key=lambda m: m.start()) if found else None


def _reaction(text: str) -> bool:
    """Un émoji ou symbole de réaction (🔥 😍 😂…), pas un émoji de demande (🙏 📩 🎹…)."""
    return any(unicodedata.category(ch) == "So" and ch not in REQUEST_EMOJIS for ch in text)


def _is_request(text: str, light: str, polite: str, final: str, direct: bool) -> bool:
    """Le reste n'est que des mots de règle : est-ce bien une demande ? (voir les garde-fous en tête de POLITE)."""
    please = _first(light, _PLEASE_RES) is not None
    request = _first(polite, _REQUEST_RES) is not None or bool(_START_RE.match(polite))
    thanks = None if direct else _first(light, _THANKS_RES)
    if thanks and not (please or request):
        before = _strip(_strip(light[:thanks.start()], _POLITE_RES), _FILLER_RES)
        if thanks.group() in _THANKS_AFTER or not before:
            return False                     # « thanks for the sheet », « 谢谢乐谱 », « 악보 감사합니다 »
    if please or request or thanks or _first(polite, _DETAILS_RES):
        return True
    reaction = _reaction(re.sub(r"@[\w.]+", " ", text))
    if light != final and reaction:
        return False                         # seulement un article et un émoji de réaction : « the sheet 🔥 »
    if final and all(tok in _AMBIGUOUS for tok in final.split()) and (light != final or reaction):
        return False                         # « les notes », « notes 🔥 », « la nota »
    return True


def matches_exact(text: Optional[str], words: Iterable[str]) -> bool:
    keys = _keys(tuple(words or ()))
    if not keys or not text or len(text) > 5 * _EXACT_MAX:     # un long commentaire n'est jamais « le mot »
        return False
    for run in (2, 1):                       # « sheeeet » (→ sheet), « notesss » (→ notes)
        light, polite, marked = _forms(text, run=run)
        if not light or len(light) > _EXACT_MAX:
            return False
        if _covered(light, keys):
            return _is_request(text, light, light, light, direct=True)
        for form in (polite, marked):
            if form and _MARK not in form and _covered(form, keys):
                return _is_request(text, light, polite, form, direct=False)
    return False


def exact_terms(words: Iterable[str]) -> list[str]:
    """Pour le filtre SQL d'une règle exacte : les mots ET leurs autres formes (réduites : « 求谱 » → « 谱 », que
    « 钢琴谱 » contient sans contenir « 求谱 » ; « notasi » pour « notası » ; « النوته »…), recomposées (NFC : le
    hangeul replié est en jamos, la base non)."""
    words = [w for w in words or [] if w]
    known = {unicodedata.normalize("NFC", w.lower()) for w in words}
    out = {unicodedata.normalize("NFC", k) for k in _keys(tuple(words))} - known
    return [*words, *sorted(out)]


def matches_rule(text: Optional[str], r: CmKeywordRule) -> bool:
    """Les mots de la règle, selon son mode (word : mot entier ; exact : tout le commentaire)."""
    words = r.words or []
    if not words:
        return False
    return matches_exact(text, words) if (r.match or "word") == "exact" else matches(text, words)


def _pg_regex(term: str) -> str:
    """Motif POSIX (~*) d'un mot : chaque lettre peut être répétée (« sheeeet », « notesss »), σ et ς confondus
    (lower('ΝΌΤΕΣ') = 'νότεσ'), espaces multiples."""
    out = []
    for ch in unicodedata.normalize("NFC", term.lower()):
        if ch.isspace():
            out.append(r"\s+")
        elif ch in "σς":
            out.append("[σς]+")
        elif ch.isalnum():
            out.append(ch + "+")
        else:
            out.append("\\" + ch + "+")
    return "".join(out)


def sql_prefilter(words: Iterable[str]):
    """Filtre SQL large (contient l'un des mots, sans accents ni casse) ; `matches` fait le tri fin (mot entier)."""
    from src.services import cm_paging as paging
    conds = [func.unaccent(CmComment.text).ilike(func.unaccent(paging.like(w)), escape="\\") for w in words]
    return or_(*conds) if conds else None


def sql_prefilter_exact(words: Iterable[str]):
    """Filtre SQL large d'une règle exacte : contient l'un des mots ou l'une de leurs formes, lettres répétées
    comprises ; `matches_exact` fait le tri fin."""
    terms = [t for t in exact_terms(words) if t.strip()]
    if not terms:
        return None
    pattern = "(?:" + "|".join(_pg_regex(t) for t in terms) + ")"
    return func.unaccent(CmComment.text).op("~*")(func.unaccent(pattern))


def render(template: Optional[str], author: Optional[str], refs: Optional[dict] = None) -> Optional[str]:
    """{pseudo} = la personne (sans @) ; {cle} = référence de la publication (None si elle manque)."""
    return refs_svc.render(template, author, refs)


def clean_variants(items: Iterable[str], size: int) -> list[str]:
    out = []
    for x in items or []:
        x = str(x or "").strip()[:size]
        if x and x not in out:
            out.append(x)
    return out[:MAX_VARIANTS]


DM_MAX, PUBLIC_MAX = 1000, 300


def usable(variants: Optional[list[str]], author: Optional[str], refs: Optional[dict] = None,
           size: Optional[int] = None) -> list[str]:
    """Variantes rendues utilisables : toutes leurs références ont une valeur, et pas trop longues une fois rendues."""
    out = []
    for x in variants or []:
        if not x:
            continue
        t = render(x, author, refs)
        if t and (size is None or len(t) <= size):
            out.append(t)
    return out


def pick(variants: Optional[list[str]], author: Optional[str], refs: Optional[dict] = None,
         size: Optional[int] = None) -> Optional[str]:
    """Une variante utilisable tirée au hasard (None : aucune)."""
    v = usable(variants, author, refs, size)
    return random.choice(v) if v else None


def missing_refs(variants: Optional[list[str]], refs: Optional[dict]) -> list[str]:
    """Références citées par les variantes et sans valeur (dans l'ordre)."""
    out: list[str] = []
    for x in variants or []:
        for k in refs_svc.missing_in(x, refs):
            if k not in out:
                out.append(k)
    return out


def author_key(c: CmComment) -> str:
    return str(c.author_id or (c.author or "").lower() or f"c{c.id}")[:150]


def scope_key(r: CmKeywordRule, c: CmComment) -> str:
    """Portée d'un envoi : '' (une fois par personne) ; règle par publication : le média du commentaire."""
    return (c.media_id or "")[:100] if r.per_post else ""


def rule_keys(r: CmKeywordRule) -> list[str]:
    """Références citées par les messages de la règle."""
    return refs_svc.ref_keys_of([*(r.messages or []), *(r.public_replies or []), *(r.public_replies_new or [])])


def rule_out(r: CmKeywordRule, stats: Optional[dict] = None) -> dict:
    s = stats or {}
    return {"id": r.id, "words": r.words or [], "match": r.match or "word", "flags": r.flags or [],
            "per_post": bool(r.per_post), "references": rule_keys(r),
            "messages": r.messages or [], "public_replies": r.public_replies or [],
            "public_replies_new": r.public_replies_new or [],
            "accounts": r.accounts or [], "groups": r.groups or [], "triggers": triggers_of(r), "auto": bool(r.auto), "sent": s.get("sent", 0), "failed": s.get("failed", 0),
            "last_sent_at": s.get("last"), "created_at": cm.iso(r.created_at)}


async def stats(db: AsyncSession, rule_ids: list[int]) -> dict[int, dict]:
    if not rule_ids:
        return {}
    rows = (await db.execute(select(CmKeywordSend.rule_id, CmKeywordSend.error.is_(None), func.count(), func.max(CmKeywordSend.sent_at))
                             .where(CmKeywordSend.rule_id.in_(rule_ids))
                             .group_by(CmKeywordSend.rule_id, CmKeywordSend.error.is_(None)))).all()
    out: dict[int, dict] = {}
    for rid, ok, n, last in rows:
        d = out.setdefault(rid, {"sent": 0, "failed": 0, "last": None})
        d["sent" if ok else "failed"] += n
        if ok and last:
            d["last"] = cm.iso(last)
    return out


TRIGGERS = ("comment", "dm")
DAY = timedelta(hours=24)


def triggers_of(r: CmKeywordRule) -> list[str]:
    """Nul tant que la règle n'est pas enregistrée : les commentaires, comme le défaut de la colonne."""
    return [t for t in (["comment"] if r.triggers is None else r.triggers) if t in TRIGGERS]


def keyword_adapters() -> list:
    return [a for a in platforms.ALL if a.keyword_triggers]


def _drawer(r: CmKeywordRule) -> Tenant:
    return Tenant(r.organization_id, r.owner_user_id, None)


async def rule_targets(db: AsyncSession, r: CmKeywordRule) -> list[tuple]:
    """(adaptateur, compte) actifs visés, cochés ou dans ses groupes. Groupes relus à chaque appel : un compte ajouté
    au groupe est visé, un compte retiré ne l'est plus. Rien de coché : aucun compte (jamais « tous »)."""
    adapters = {a.name: a for a in keyword_adapters()}
    keep: set[tuple[str, int]] = set()
    for k in r.accounts or []:
        p, _, i = str(k).partition(":")
        if p in adapters and i.isdigit():
            keep.add((p, int(i)))
    gids = [int(g) for g in (r.groups or []) if str(g).isdigit()]
    if gids and adapters:
        rows = (await db.execute(
            select(CmGroupAccount.platform, CmGroupAccount.account_id)
            .join(CmGroup, CmGroup.id == CmGroupAccount.group_id).where(CmGroupAccount.group_id.in_(gids), CmGroupAccount.platform.in_(list(adapters)),
                   _drawer(r).where(CmGroup)))).all()
        keep |= {(p, a) for p, a in rows}
    out: list[tuple] = []
    for a in adapters.values():
        ids = sorted(i for p, i in keep if p == a.name)
        if not ids:
            continue
        m = a.model
        q = select(m).where(m.id.in_(ids), m.revoked_at.is_(None), _drawer(r).where(m)).order_by(m.id)
        out += [(a, acc) for acc in (await db.execute(q)).scalars().all()]
    return out


def comment_channels(a, r: CmKeywordRule) -> tuple[bool, bool]:
    """(message privé, réponse publique) : canal offert par la plateforme ET texte dans la règle."""
    replies = a.keyword_replies.get("comment", ())
    private = "dm" in replies and bool(r.messages)
    public = "public" in replies and bool(r.public_replies or (private and r.public_replies_new))
    return private, public


def pick_public(a, variants: Optional[list[str]], author: Optional[str], refs: Optional[dict] = None) -> Optional[str]:
    v = [t for t in usable(variants, author, refs, PUBLIC_MAX) if a.reply_max is None or a.reply_len(t) <= a.reply_max]
    return random.choice(v) if v else None


def first_text(a, r: CmKeywordRule, author: Optional[str], refs: Optional[dict]) -> tuple[Optional[str], Optional[str]]:
    """Message privé, sinon réponse publique seule ; sans texte : (None, missing_reference:<clé> | message_too_long |
    no_public_reply)."""
    private, public = comment_channels(a, r)
    if private:
        variants, text = r.messages, pick(r.messages, author, refs, DM_MAX)
    elif public:
        variants, text = r.public_replies, pick_public(a, r.public_replies, author, refs)
    else:
        return None, "no_public_reply"
    if text is None:
        miss = missing_refs(variants, refs)
        return None, f"missing_reference:{miss[0]}" if miss else "message_too_long"
    return text, None


def _own(a, acc, c: CmComment) -> bool:
    mine = (getattr(acc, "username", None) or "").lstrip("@").lower()
    return bool(mine) and (c.author or "").lstrip("@").lower() == mine or a.is_own_comment(acc, c)


def sql_trigger(r: CmKeywordRule):
    """Filtre SQL large du déclencheur : contient l'un des mots, OU porte l'une des étiquettes de la règle."""
    from src.services import cm_flags
    conds = []
    words = r.words or []
    pre = sql_prefilter_exact(words) if (r.match or "word") == "exact" else sql_prefilter(words)
    if pre is not None:
        conds.append(pre)
    if r.flags:
        conds.append(cm_flags.has_flags(list(r.flags)))
    return or_(*conds) if conds else None


class Scan:
    """Résultat d'un passage d'une règle : `ok` = [(commentaire, compte, références, premier texte)] à envoyer
    maintenant ; `skipped` = [(commentaire, raison)] : missing_reference:<clé> | reply_never | already_sent |
    message_too_long | no_public_reply."""

    def __init__(self):
        self.ok: list[tuple] = []
        self.skipped: list[tuple] = []


async def scan(db: AsyncSession, r: CmKeywordRule, limit: int = 100, *,
               comment_ids: Optional[list[int]] = None, targets: Optional[list[tuple]] = None) -> Scan:
    """Commentaires pas encore traités, de moins de PRIVATE_REPLY_DAYS jours, qui déclenchent la règle (mots selon son
    mode, ou étiquette), une ligne par personne (et par publication si per_post), personnes déjà contactées, compte
    lui-même et « never » exclus, premier texte rendu avec les références de la publication (sans texte possible :
    écarté AVANT de compter dans `limit`, pour ne pas affamer les autres). `comment_ids` : seulement ceux-là (état
    d'une page de commentaires)."""
    from src.services import cm_flags
    out = Scan()
    if "comment" not in triggers_of(r):
        return out
    if targets is None:
        targets = await rule_targets(db, r)
    accs = {(a.name, acc.id): (a, acc) for a, acc in targets if "comment" in a.keyword_triggers}
    trigger = sql_trigger(r)
    if not accs or trigger is None:
        return out
    by_platform: dict[str, list[int]] = {}
    for p, i in accs:
        by_platform.setdefault(p, []).append(i)
    aimed = or_(*(and_(CmComment.platform == p, CmComment.account_id.in_(ids)) for p, ids in by_platform.items()))
    since = utcnow() - timedelta(days=inbox.PRIVATE_REPLY_DAYS) + timedelta(minutes=5)
    base = select(CmComment).where(
        aimed, CmComment.parent_external_id.is_(None),
        CmComment.status == "new", CmComment.private_replied_at.is_(None), _no_pending(),
        # Déjà traité sur la plateforme par un agent (jeton de service : le statut reste « new ») : masqué, répondu.
        CmComment.replied_at.is_(None),
        or_(CmComment.agent_action.is_(None), CmComment.agent_action.not_in(inbox.AGENT_STRONG)),
        CmComment.published_at >= since, trigger)
    if comment_ids is not None:
        base = base.where(CmComment.id.in_(comment_ids or [-1]))
    done = await _done_keys(db, r)
    keys = rule_keys(r)
    seen: set = set()
    after = None
    while True:
        stmt = base
        if after is not None:
            stmt = stmt.where(tuple_(CmComment.published_at, CmComment.id) > tuple_(*after))
        stmt = stmt.order_by(CmComment.published_at.asc(), CmComment.id.asc())
        if comment_ids is None:
            stmt = stmt.limit(SCAN_CHUNK)
        rows = (await db.execute(stmt)).scalars().all()
        if not rows:
            return out
        after = (rows[-1].published_at, rows[-1].id)
        ids = [c.id for c in rows]
        flagged = await cm_flags.flagged_with(db, ids, r.flags or [])
        modes = await cm_flags.reply_modes(db, ids)
        values = await refs_svc.resolve(db, rows, keys) if keys else {}
        for c in rows:
            a, acc = accs[(c.platform, c.account_id)]
            if not (c.id in flagged or matches_rule(c.text, r)):
                continue
            if _own(a, acc, c):
                continue
            k = (c.platform, c.account_id, author_key(c), scope_key(r, c))
            if k in done:
                out.skipped.append((c, "already_sent"))
                continue
            if k in seen:
                continue
            if modes.get(c.id) == "never":
                out.skipped.append((c, "reply_never"))
                continue
            vals = values.get(c.id, {})
            text, why = first_text(a, r, c.author, vals)
            if text is None:
                out.skipped.append((c, why))
                continue
            seen.add(k)
            out.ok.append((c, acc, vals, text))
            if comment_ids is None and len(out.ok) >= limit:
                return out
        if comment_ids is not None or len(rows) < SCAN_CHUNK:
            return out


async def _done_keys(db: AsyncSession, r: CmKeywordRule) -> set[tuple]:
    """Envois déjà notés pour cette règle, dans la portée ACTUELLE de la règle (per_post a pu changer) : une fois par
    personne → (plateforme, compte, personne, '') pour tout envoi, quelle que soit sa portée ; par publication →
    (plateforme, compte, personne, média), le média d'un envoi « une fois par personne » étant celui de son
    commentaire."""
    from src.models.cm import CmComment as C
    rows = (await db.execute(
        select(CmKeywordSend.platform, CmKeywordSend.account_id, CmKeywordSend.author_key, CmKeywordSend.scope_key,
               C.media_id)
        .outerjoin(C, C.id == CmKeywordSend.comment_id)
        .where(CmKeywordSend.rule_id == r.id, CmKeywordSend.trigger == "comment"))).all()
    if not r.per_post:
        return {(p, a, k, "") for p, a, k, _sk, _m in rows}
    return {(p, a, k, sk or (m or "")[:100]) for p, a, k, sk, m in rows}


def _no_pending():
    """Pas d'action en file pour la routine (colonne JSON : NULL SQL ou null JSON, posé quand l'action est faite)."""
    from sqlalchemy import Text, cast
    return func.coalesce(cast(CmComment.pending_action, Text), "null") == "null"


async def candidates(db: AsyncSession, r: CmKeywordRule, limit: int = 100) -> list[tuple]:
    """Commentaires à envoyer maintenant pour cette règle (voir scan)."""
    return [(c, acc) for c, acc, _v, _m in (await scan(db, r, limit)).ok]


def public_for(r: CmKeywordRule, first: Optional[bool]) -> list[str]:
    """Premier contact (ou inconnu) : les variantes « demandes de messages » si la règle en a ; sinon les autres."""
    if first is not False and r.public_replies_new:
        return r.public_replies_new
    return r.public_replies or []


# --------------------------------------------------------------------------
# Liens music.chapote.fr : un code de suivi par personne (?b=…), déclaré dans la boutique
# --------------------------------------------------------------------------

TRACK_SOURCE = "cm_rule"
_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_URL_TRAIL = ".,;:!?)]}»…'\""


def music_host() -> str:
    """Hôte du site de partitions (settings.MUSIC_URL), en minuscules ; '' si non configuré."""
    from urllib.parse import urlsplit
    from src.core.config import settings
    try:
        return (urlsplit(settings.MUSIC_URL or "").netloc or "").lower()
    except ValueError:
        return ""


def _music_urls(text: Optional[str]) -> list[tuple[int, int]]:
    """Positions (début, fin) des liens du site de partitions dans le texte (ponctuation finale exclue)."""
    from urllib.parse import urlsplit
    host = music_host()
    out = []
    if not host or not text:
        return out
    for m in _URL_RE.finditer(text):
        url = m.group(0).rstrip(_URL_TRAIL)
        try:
            if (urlsplit(url).netloc or "").lower() == host:
                out.append((m.start(), m.start() + len(url)))
        except ValueError:
            continue
    return out


def with_track_code(url: str, code: str) -> str:
    """Le lien avec ?b=<code> (le b= existant remplacé, sinon ajouté) ; les autres paramètres (code=…, i=…) et le
    fragment restent tels quels."""
    base, hash_, frag = url.partition("#")
    path, q, query = base.partition("?")
    parts = [x for x in query.split("&") if x] if q else []
    done, out = False, []
    for x in parts:
        if x == "b" or x.startswith("b="):
            if not done:
                out.append(f"b={code}")
                done = True
            continue
        out.append(x)
    if not done:
        out.append(f"b={code}")
    return f"{path}?{'&'.join(out)}" + (hash_ + frag if hash_ else "")


def track_music_links(text: Optional[str], code: str) -> Optional[str]:
    """Le texte avec ce code de suivi dans chaque lien du site de partitions (les autres liens ne changent pas)."""
    spans = _music_urls(text)
    if not spans:
        return text
    out, last = [], 0
    for a, b in spans:
        out.append(text[last:a])
        out.append(with_track_code(text[a:b], code))
        last = b
    out.append(text[last:])
    return "".join(out)


async def sheet_ref_of(db: AsyncSession, c: CmComment) -> Optional[str]:
    """Référence (« compte/id ») de la publication cm du commentaire, celle de la publication principale pour une
    version d'essai (= source_ref de la partition) ; None pour un média sans publication cm."""
    if not c.media_id:
        return None
    from src.models.cm import CmPost
    pid = (await refs_svc.posts_of_media(db, {(c.platform, c.account_id, c.media_id)})).get(
        (c.platform, c.account_id, c.media_id))
    if pid is None:
        return None
    ref, parent = (await db.execute(select(CmPost.ref, CmPost.variant_of).where(CmPost.id == pid))).one()
    if parent is not None:
        ref = (await db.execute(select(CmPost.ref).where(CmPost.id == parent))).scalar_one_or_none() or ref
    return (ref or "")[:120] or None


async def shop_drawer(db: AsyncSession, r: CmKeywordRule) -> bool:
    """La règle est dans un tiroir de la boutique (music.chapote.fr n'a qu'un propriétaire) : tiroir personnel d'un
    super-admin, ou organisation de settings.MUSIC_CM_ORG_IDS. Les autres tiroirs (autres clients de cm, accès
    partagés) n'écrivent jamais dans music_track_links."""
    from src.core.config import settings
    from src.models.user import User
    if r.owner_user_id is not None:
        from src.services import memberships
        u = await db.get(User, r.owner_user_id)
        return bool(u is not None and await memberships.is_admin_db(db, u, "music"))
    orgs = {x.strip() for x in (settings.MUSIC_CM_ORG_IDS or "").split(",") if x.strip()}
    return r.organization_id is not None and str(r.organization_id) in orgs


async def _reload(db: AsyncSession, *objs) -> None:
    """Après un rollback (qui expire tout) : les objets relus, pour que l'appelant puisse encore envoyer."""
    for o in objs:
        await db.refresh(o)


async def tracked_message(db: AsyncSession, r: CmKeywordRule, send: CmKeywordSend, c: CmComment,
                          acc, message: str) -> str:
    """Message privé dont les liens music.chapote.fr portent un code de suivi propre à la personne (?b=…), déclaré
    dans la boutique comme POST /api/music/ingest/links (pseudo, source « cm_rule », référence de la publication) et
    gardé sur la ligne d'envoi (un envoi repris réutilise son code). Message inchangé (lien de la vidéo) : sans lien
    de la boutique, règle hors tiroir de la boutique (shop_drawer), message qui dépasserait DM_MAX avec le code, ou
    déclaration impossible (le message n'est jamais bloqué). Après un échec en base, r, c et acc sont relus."""
    if not _music_urls(message):
        return message
    rule_id = send.rule_id
    from src.models.music import MusicTrackLink
    from src.services import music_service as ms
    try:
        if not await shop_drawer(db, r):
            return message
        # Le code a toujours la même longueur : la limite du message se vérifie avant de déclarer quoi que ce soit.
        if len(track_music_links(message, "0" * len(send.tracking_code or ms.new_track_code()))) > DM_MAX:
            logger.info("cm : mot-clé %s, message trop long avec le code de suivi ; lien de la vidéo envoyé", rule_id)
            return message
        # SAVEPOINT : un échec n'annule que la déclaration, pas les objets déjà lus par l'appelant.
        async with db.begin_nested():
            code = send.tracking_code
            if not code:
                code = ms.new_track_code()
                for _ in range(5):                   # déjà pris (très rare) : un autre
                    if await db.get(MusicTrackLink, code) is None:
                        break
                    code = ms.new_track_code()
            if await ms.register_track_link(db, code, (c.author or "").lstrip("@") or None, TRACK_SOURCE,
                                            await sheet_ref_of(db, c)) is None:
                raise ValueError("code de suivi invalide")
            send.tracking_code = code
        await db.commit()                            # déclaré avant d'envoyer
    except Exception as e:
        logger.warning("cm : code de suivi du mot-clé %s non déclaré (%s) ; lien de la vidéo envoyé",
                       rule_id, type(e).__name__)
        try:
            await db.commit()                        # savepoint annulé : termine la transaction (rien d'écrit)
        except Exception:
            await db.rollback()
            await _reload(db, r, c, acc)
        return message
    return track_music_links(message, code)


async def _act(db: AsyncSession, r: CmKeywordRule, c: CmComment, acc, kind: str, text: str) -> Optional[str]:
    try:
        await inbox.act(db, c, acc, kind, text, r.created_by_user_id, via=f"rule:{r.id}")
    except HTTPException as e:
        d = e.detail
        return (d.get("message") if isinstance(d, dict) else str(d))[:500]
    except Exception as e:                          # réseau, jeton… : noté, pas retenté
        return type(e).__name__
    return None


async def send_one(db: AsyncSession, r: CmKeywordRule, c: CmComment, acc,
                   refs: Optional[dict] = None) -> Optional[str]:
    """Réponse privée puis réponse publique, ou réponse publique seule ; l'envoi est noté (une fois par personne, et
    par publication si per_post). `refs` : références de la publication (relues si absentes). Renvoie l'erreur, sinon
    None. Aucun texte possible : rien n'est envoyé ni noté, la raison est rendue."""
    a = platforms.get(c.platform)
    if refs is None:
        keys = rule_keys(r)
        refs = (await refs_svc.resolve(db, [c], keys)).get(c.id, {}) if keys else {}
    private, _public = comment_channels(a, r)
    text, why = first_text(a, r, c.author, refs)
    if text is None:
        return why.partition(":")[0]
    send = CmKeywordSend(rule_id=r.id, comment_id=c.id, platform=c.platform, account_id=c.account_id,
                         author_key=author_key(c), author=c.author, scope_key=scope_key(r, c), trigger="comment",
                         sent_at=utcnow())
    db.add(send)
    try:
        await db.commit()                           # réservé avant d'envoyer : jamais deux messages à la même personne
    except IntegrityError:                          # webhook et tâche planifiée en même temps : l'autre envoie
        await db.rollback()
        return None
    send_id = send.id
    first = None
    if private:
        message = await tracked_message(db, r, send, c, acc, text)   # lien music.chapote.fr : code propre à la personne
        first = await a.dm_first_contact(db, acc, c.author_id)       # avant l'envoi : après, la conversation existe
        err = await _act(db, r, c, acc, "private_reply", message)
        public = pick_public(a, public_for(r, first), c.author, refs)
        if err is None and public and not c.pending_action:
            # Compte « routine » : une seule action en file par commentaire (la réponse privée) ; sinon réponse publique.
            try:
                await inbox.act(db, c, acc, "reply", public, r.created_by_user_id, via=f"rule:{r.id}")
            except Exception as e:
                logger.info("cm : réponse publique du mot-clé %s non envoyée (%s)", r.id, type(e).__name__)
                await db.rollback()
    else:
        err = await _act(db, r, c, acc, "reply", text)
    await db.rollback()
    row = await db.get(CmKeywordSend, send_id)
    if row is not None:
        row.error, row.first_contact = err, first
        if err is None:
            await cm_events.emit(db, "community.keyword.sent", drawer=c, subject=("comment", row.comment_id),
                                 data={"rule_id": row.rule_id, "platform": row.platform, "account_id": row.account_id},
                                 dedup=f"keyword:{send_id}:sent")
    await db.commit()
    return err


async def _sent_24h(db: AsyncSession, a) -> int:
    return (await db.execute(select(func.count()).select_from(CmKeywordSend).where(
        CmKeywordSend.platform == a.name, CmKeywordSend.sent_at >= utcnow() - DAY))).scalar_one()


async def daily_left(db: AsyncSession, a) -> Optional[int]:
    """None : pas de plafond. Compté en base pour toute l'instance, échecs compris : le quota de la plateforme est
    celui du projet, et un envoi refusé l'a consommé."""
    cap = a.keyword_daily_max()
    return None if cap is None else cap - await _sent_24h(db, a)


class Budget:
    """Envois d'un tour : débit propre de la plateforme, sinon budget commun ; plus le plafond de 24 h."""

    def __init__(self):
        self.common = SENDS_PER_TICK
        self.own = {a.name: a.keyword_sends_per_tick for a in platforms.ALL if a.keyword_sends_per_tick is not None}
        self.daily: dict[str, Optional[int]] = {}

    def left(self) -> int:
        return self.common + sum(self.own.values())

    async def take(self, db: AsyncSession, a) -> bool:
        if (self.own[a.name] if a.name in self.own else self.common) <= 0:
            return False
        if a.name not in self.daily:
            self.daily[a.name] = await daily_left(db, a)
        day = self.daily[a.name]
        if day is not None:
            if day <= 0:
                return False
            self.daily[a.name] = day - 1
        if a.name in self.own:
            self.own[a.name] -= 1
        else:
            self.common -= 1
        return True


async def auto_due(db: AsyncSession, account_ids: Optional[Iterable[tuple[str, int]]] = None) -> None:
    """Réponses des règles « Auto » : à l'arrivée d'un commentaire (webhook, `account_ids` : paires (plateforme, id))
    et à chaque tour de la tâche planifiée (repli si le webhook n'arrive pas)."""
    only = set(account_ids) if account_ids is not None else None
    rules = (await db.execute(select(CmKeywordRule).where(CmKeywordRule.auto.is_(True)).order_by(CmKeywordRule.id))).scalars().all()
    budget = Budget()
    for r in rules:
        if budget.left() <= 0:
            return
        for c, acc, vals, _text in (await scan(db, r, limit=budget.left())).ok:
            if only is not None and (c.platform, acc.id) not in only:
                continue
            a = platforms.get(c.platform)
            if not can_auto_send(c.platform, acc, "private_reply" if comment_channels(a, r)[0] else "reply"):
                continue
            if not await budget.take(db, a):
                continue
            await send_one(db, r, c, acc, vals)


def can_auto_send(platform: str, acc, kind: str = "private_reply") -> bool:
    """La règle peut faire elle-même l'action `kind` (private_reply | reply) : par l'API (permission accordée), ou par
    la routine quand c'est elle qui remonte les commentaires de ce compte (compte « routine », ou compte officiel sans
    la permission de lire les commentaires : inbox.effective_caps le confie alors à la routine, comme inbox.act). Un
    compte dont cm lit lui-même les commentaires sans pouvoir faire l'action n'a pas forcément de routine : rien n'est
    tenté (l'envoi unique n'est pas consommé), la personne reste dans la liste à contacter à la main."""
    caps = inbox.capabilities(platform, acc)
    if caps.get(kind):
        return True
    return not caps.get("read") and bool(inbox.effective_caps(platform, acc, kind).get(kind))


async def auto_accounts(db: AsyncSession) -> set[tuple[str, int]]:
    """Comptes visés par une règle « Auto » sur les commentaires : relus plus souvent."""
    out: set[tuple[str, int]] = set()
    for r in (await db.execute(select(CmKeywordRule).where(CmKeywordRule.auto.is_(True)))).scalars().all():
        if "comment" in triggers_of(r):
            out |= {(a.name, acc.id) for a, acc in await rule_targets(db, r) if "comment" in a.keyword_triggers}
    return out


# État d'une règle pour une page de commentaires (GET /inbox/comments → keyword) : la routine sait, sans recopier les
# règles d'éligibilité de cm, si un commentaire va recevoir le message de la règle (et ne doit donc pas y répondre).
STATE_RANK = {"queued": 0, "sent": 1, "failed": 2, "will_send": 3, "missing_reference": 4, "reply_never": 5,
              "already_sent": 6, "message_too_long": 7, "manual": 8, "no_public_reply": 9}


def _rank(state: str) -> int:
    return STATE_RANK.get(state.partition(":")[0], 99)


async def states(db: AsyncSession, comments: list[CmComment]) -> dict[int, dict]:
    """{commentaire: {rule_id, state}} pour les commentaires concernés par une règle de leur tiroir.
    state : will_send (règle « Auto », partira au prochain tour) | manual (règle sans « Auto ») |
    missing_reference:<clé> | reply_never | already_sent | message_too_long | no_public_reply (rien ne partira) |
    queued (en file pour la routine) | sent | failed:<erreur>. Plusieurs règles : la plus parlante (envoi existant d'abord)."""
    mine_all = [c for c in comments or []
                if (a := platforms.find(c.platform)) is not None and "comment" in a.keyword_triggers]
    out: dict[int, dict] = {}
    if not mine_all:
        return out
    ids = [c.id for c in mine_all]
    sends: dict[tuple, CmKeywordSend] = {}
    for x in (await db.execute(select(CmKeywordSend).where(CmKeywordSend.comment_id.in_(ids)))).scalars().all():
        sends[(x.rule_id, x.comment_id)] = x
    drawers: dict[tuple, list[CmComment]] = {}
    for c in mine_all:
        drawers.setdefault((c.owner_user_id, None) if c.owner_user_id is not None else (None, c.organization_id), []).append(c)

    def put(cid: int, rid: int, state: str) -> None:
        cur = out.get(cid)
        if cur is None or _rank(state) < _rank(cur["state"]):
            out[cid] = {"rule_id": rid, "state": state}
    for (owner, org), group in drawers.items():
        cond = CmKeywordRule.owner_user_id == owner if owner is not None else CmKeywordRule.organization_id == org
        for r in (await db.execute(select(CmKeywordRule).where(cond).order_by(CmKeywordRule.id))).scalars().all():
            if "comment" not in triggers_of(r):
                continue
            targets = await rule_targets(db, r)
            aimed = {(a.name, acc.id) for a, acc in targets}
            mine = [c for c in group if (c.platform, c.account_id) in aimed]
            if not mine:
                continue
            rest = []
            for c in mine:
                x = sends.get((r.id, c.id))
                if x is None:
                    rest.append(c.id)
                elif x.error:
                    put(c.id, r.id, f"failed:{x.error[:120]}")
                elif str((c.pending_action or {}).get("via") or "") == f"rule:{r.id}":
                    put(c.id, r.id, "queued")
                else:
                    put(c.id, r.id, "sent")
            if not rest:
                continue
            res = await scan(db, r, comment_ids=rest, targets=targets)
            for c, _a, _v, _m in res.ok:
                put(c.id, r.id, "will_send" if r.auto else "manual")
            for c, why in res.skipped:
                put(c.id, r.id, why)
    return out


def dm_usable(messages: Optional[list[str]]) -> bool:
    """Une variante sans {pseudo} ni référence : un message privé reçu ne donne ni le pseudo ni la publication."""
    return any(v and not refs_svc.placeholders([v]) for v in messages or [])


def dm_text(r: CmKeywordRule) -> tuple[Optional[str], Optional[str]]:
    """Le pseudo n'est pas connu dans un message privé, et aucune publication n'y donne de référence : les variantes
    qui les citent sont écartées."""
    variants = [v for v in r.messages or [] if v]
    if not variants:
        return None, "no_message"
    keep = [v for v in variants if "pseudo" not in refs_svc.placeholders([v])]
    text = pick(keep, None, {}, DM_MAX)
    if text is not None:
        return text, None
    if not keep:
        return None, "missing_reference:pseudo"
    miss = missing_refs(keep, {})
    return None, f"missing_reference:{miss[0]}" if miss else "message_too_long"


async def _dm_quota(db: AsyncSession, a, drawer_key: str) -> bool:
    from src.services import cm_inbox_actions as actions   # cycle : cm_inbox_actions importe ce module
    left = await daily_left(db, a)
    if left is not None and left <= 0:
        return False
    return await actions.reply_limiter.check(drawer_key)


async def _aims(db: AsyncSession, r: CmKeywordRule, platform: str, acc_id: int) -> bool:
    """Le compte (déjà chargé, actif) est coché ou dans un groupe de la règle, sans charger ses autres comptes."""
    if f"{platform}:{acc_id}" in (r.accounts or []):
        return True
    gids = [int(g) for g in (r.groups or []) if str(g).isdigit()]
    return bool(gids) and bool(await db.scalar(
        select(CmGroupAccount.group_id).join(CmGroup, CmGroup.id == CmGroupAccount.group_id)
        .where(CmGroupAccount.group_id.in_(gids), CmGroupAccount.platform == platform,
               CmGroupAccount.account_id == acc_id, _drawer(r).where(CmGroup)).limit(1)))


async def _reply_dm(db: AsyncSession, a, rule_id: int, drawer_key: str, acc, sender_id: str, text: str,
                    mid: Optional[str], at: Optional[datetime]) -> str:
    author = str(sender_id)[:150]
    if await db.scalar(select(CmKeywordSend.id).where(
            CmKeywordSend.rule_id == rule_id, CmKeywordSend.platform == a.name, CmKeywordSend.account_id == acc.id,
            CmKeywordSend.author_key == author, CmKeywordSend.scope_key == "", CmKeywordSend.trigger == "dm")):
        return "already_sent"
    # Refus avant tout appel à la plateforme : rien n'est noté, la personne aura sa réponse à son prochain message.
    if not a.dm_window_open(at):
        return "failed:dm_window_closed"
    if not await _dm_quota(db, a, drawer_key):
        return "failed:quota"
    send = CmKeywordSend(rule_id=rule_id, comment_id=None, platform=a.name, account_id=acc.id, author_key=author,
                         author=None, scope_key="", trigger="dm", sent_at=utcnow())
    db.add(send)
    try:
        await db.commit()
    except IntegrityError:                          # même message traité en parallèle
        await db.rollback()
        await _reload(db, acc)
        return "already_sent"
    err = None
    try:
        await a.dm_reply(db, acc, sender_id, text, at)
    except HTTPException as e:
        d = e.detail
        err = str((d.get("code") or d.get("message")) if isinstance(d, dict) else d)[:500]
    except Exception as e:
        from src.services import cm_inbox_actions as actions   # cycle : cm_inbox_actions importe ce module
        err = actions.platform_error(e)[1]
    if err is not None:
        logger.info("cm : mot-clé %s, réponse au message %s non envoyée (%s)", rule_id, mid, err)
        send.error = err
        await db.commit()
    return "sent" if err is None else f"failed:{err}"


async def on_dm_events(db: AsyncSession, platform: str, events: list[tuple]) -> None:
    """Webhook : (compte, expéditeur, texte, mid, heure) par message reçu ; un échec n'arrête pas les suivants."""
    model = platforms.get(platform).model
    for acc_id, sender_id, text, mid, at in events:
        try:
            acc = await db.get(model, acc_id)       # relu : un rollback précédent a expiré les comptes chargés
            if acc is not None:
                await on_dm(db, platform, acc, sender_id, text, mid, at)
        except Exception as exc:  # noqa: BLE001
            with contextlib.suppress(Exception):
                await db.rollback()
            logger.warning("cm : réponse par mot-clé à un message reçu impossible (%s %s) : %s", platform, acc_id,
                           type(exc).__name__)


async def on_dm(db: AsyncSession, platform: str, acc, sender_id: Optional[str], text: Optional[str],
                mid: Optional[str], at: Optional[datetime]) -> dict[int, str]:
    """Règles « Auto » à déclencheur "dm" qui visent ce compte : une réponse par personne et par règle. Les textes ne
    sont jamais gardés ni journalisés. Pas de community.keyword.sent : son sujet est un commentaire."""
    a = platforms.find(platform)
    if a is None or "dm" not in a.keyword_triggers or not sender_id or not (text or "").strip():
        return {}
    if getattr(acc, "revoked_at", None) is not None:
        return {}
    caps = inbox.capabilities(platform, acc)
    if caps.get("source") != "api" or not caps.get("messages"):
        return {}
    drawer = Tenant(acc.organization_id, acc.owner_user_id, None)
    rules = (await db.execute(select(CmKeywordRule).where(drawer.where(CmKeywordRule), CmKeywordRule.auto.is_(True))
                              .order_by(CmKeywordRule.id))).scalars().all()
    todo = [r for r in rules if "dm" in triggers_of(r) and matches_rule(text, r) and await _aims(db, r, platform, acc.id)]
    # Lu avant tout envoi : un rollback (envoi en parallèle) expirerait les règles.
    plan = [(r.id, _drawer(r).key, *dm_text(r)) for r in todo]
    out: dict[int, str] = {}
    for rule_id, drawer_key, reply, why in plan:
        out[rule_id] = why if reply is None else await _reply_dm(db, a, rule_id, drawer_key, acc, sender_id, reply,
                                                                 mid, at)
    return out
