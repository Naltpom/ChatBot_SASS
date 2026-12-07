"""Début de la notification « a rejoint la bêta » (routers/cm_launch.admin_notice) tiré du relevé anti-fraude
(services/signup_signals.py) : méthode, pays, risque, et les deux premières raisons d'un compte suspect. Jamais
l'adresse IP ni la ville : la notification s'affiche sur l'écran verrouillé.
"""
from functools import lru_cache
from typing import Optional

from src.models.signup_signal import SignupSignal
from src.models.user import User
from src.services.signup_signals import (
    AUTOMATION_UA, BURST, DISPOSABLE_EMAIL, GEO_MISMATCH, GUARD_WOULD_REJECT, LEVEL_LOW, LEVEL_SUSPECT, LEVEL_WATCH,
    NO_CAPTCHA, SAME_SUBNET, UNPROTECTED_CLIENT, is_suspect, level, method_of, tz_file,
)

METHOD_LABEL = {"email": ("E-mail", "Email"), "google": ("Google", "Google"), "apple": ("Apple", "Apple")}
LEVEL_LABEL = {LEVEL_LOW: ("risque faible", "low risk"), LEVEL_WATCH: ("à surveiller", "worth a look"),
               LEVEL_SUSPECT: ("suspect", "suspect")}
REASON_LABEL = {
    GUARD_WOULD_REJECT: ("anti-robot échoué", "failed bot check"),
    UNPROTECTED_CLIENT: ("client sans anti-robot", "client without bot check"),
    NO_CAPTCHA: ("sans captcha", "no captcha"),
    DISPOSABLE_EMAIL: ("adresse jetable", "disposable address"),
    SAME_SUBNET: ("même réseau", "same network"),
    BURST: ("rafale d'inscriptions", "signup burst"),
    GEO_MISMATCH: ("pays et fuseau différents", "country and time zone differ"),
    AUTOMATION_UA: ("navigateur automatisé", "automated browser"),
}
UNKNOWN_COUNTRY = ("pays inconnu", "unknown country")

# Noms français et anglais des pays les plus fréquents ; les autres prennent le nom anglais de iso3166.tab.
_COUNTRIES = """
AE|Émirats arabes unis|United Arab Emirates
AR|Argentine|Argentina
AT|Autriche|Austria
AU|Australie|Australia
BD|Bangladesh|Bangladesh
BE|Belgique|Belgium
BF|Burkina Faso|Burkina Faso
BG|Bulgarie|Bulgaria
BJ|Bénin|Benin
BR|Brésil|Brazil
BY|Biélorussie|Belarus
CA|Canada|Canada
CD|République démocratique du Congo|Democratic Republic of the Congo
CG|Congo|Republic of the Congo
CH|Suisse|Switzerland
CI|Côte d'Ivoire|Côte d'Ivoire
CL|Chili|Chile
CM|Cameroun|Cameroon
CN|Chine|China
CO|Colombie|Colombia
CY|Chypre|Cyprus
CZ|Tchéquie|Czechia
DE|Allemagne|Germany
DK|Danemark|Denmark
DZ|Algérie|Algeria
EE|Estonie|Estonia
EG|Égypte|Egypt
ES|Espagne|Spain
FI|Finlande|Finland
FR|France|France
GA|Gabon|Gabon
GB|Royaume-Uni|United Kingdom
GF|Guyane|French Guiana
GN|Guinée|Guinea
GP|Guadeloupe|Guadeloupe
GR|Grèce|Greece
HK|Hong Kong|Hong Kong
HR|Croatie|Croatia
HT|Haïti|Haiti
HU|Hongrie|Hungary
ID|Indonésie|Indonesia
IE|Irlande|Ireland
IL|Israël|Israel
IN|Inde|India
IQ|Irak|Iraq
IR|Iran|Iran
IS|Islande|Iceland
IT|Italie|Italy
JP|Japon|Japan
KE|Kenya|Kenya
KR|Corée du Sud|South Korea
LB|Liban|Lebanon
LT|Lituanie|Lithuania
LU|Luxembourg|Luxembourg
LV|Lettonie|Latvia
MA|Maroc|Morocco
MC|Monaco|Monaco
MG|Madagascar|Madagascar
ML|Mali|Mali
MQ|Martinique|Martinique
MT|Malte|Malta
MU|Maurice|Mauritius
MX|Mexique|Mexico
MY|Malaisie|Malaysia
NC|Nouvelle-Calédonie|New Caledonia
NG|Nigeria|Nigeria
NL|Pays-Bas|Netherlands
NO|Norvège|Norway
NZ|Nouvelle-Zélande|New Zealand
PE|Pérou|Peru
PF|Polynésie française|French Polynesia
PH|Philippines|Philippines
PK|Pakistan|Pakistan
PL|Pologne|Poland
PT|Portugal|Portugal
RE|La Réunion|Réunion
RO|Roumanie|Romania
RS|Serbie|Serbia
RU|Russie|Russia
SA|Arabie saoudite|Saudi Arabia
SE|Suède|Sweden
SG|Singapour|Singapore
SI|Slovénie|Slovenia
SK|Slovaquie|Slovakia
SN|Sénégal|Senegal
TG|Togo|Togo
TH|Thaïlande|Thailand
TN|Tunisie|Tunisia
TR|Turquie|Türkiye
TW|Taïwan|Taiwan
UA|Ukraine|Ukraine
US|États-Unis|United States
VN|Viêt Nam|Vietnam
YT|Mayotte|Mayotte
ZA|Afrique du Sud|South Africa
"""


@lru_cache(maxsize=1)
def _country_names() -> dict[str, tuple[str, str]]:
    names: dict[str, tuple[str, str]] = {}
    for line in (tz_file("iso3166.tab") or "").splitlines():
        cols = line.split("\t")
        if not line.startswith("#") and len(cols) >= 2:
            names[cols[0].strip().upper()] = (cols[1].strip(), cols[1].strip())
    for line in _COUNTRIES.strip().splitlines():
        code, fr, en = line.split("|")
        names[code] = (fr, en)
    return names


def country_name(code: Optional[str], lang: str = "fr") -> Optional[str]:
    """Nom du pays (code ISO à deux lettres) dans la langue demandée ; le code lui-même s'il est inconnu."""
    if not code:
        return None
    names = _country_names().get(code.strip().upper())
    return (names[1] if lang == "en" else names[0]) if names else code.strip().upper()


def notice_prefix(sig: Optional[SignupSignal], user: User, lang: str = "fr") -> str:
    """Début de la notification « a rejoint la bêta » : méthode · pays · risque, puis les deux premières raisons si le
    compte est suspect. Sans relevé : méthode d'après le fournisseur d'identité, pays inconnu, sans niveau. Jamais
    l'adresse IP ni la ville : la notification s'affiche sur l'écran verrouillé."""
    k = 1 if lang == "en" else 0
    method = METHOD_LABEL.get(sig.method if sig is not None else method_of(user), METHOD_LABEL["email"])[k]
    country = country_name(sig.country, lang) if sig is not None else None
    parts = [method, country or UNKNOWN_COUNTRY[k]]
    if sig is None:
        return " · ".join(parts)
    if is_suspect(sig):
        reasons = [REASON_LABEL[r["code"]][k] for r in (sig.reasons or []) if r.get("code") in REASON_LABEL][:2]
        label = LEVEL_LABEL[LEVEL_SUSPECT][k]
        parts.append(label + (": " if k else " : ") + ", ".join(reasons) if reasons else label)
    else:
        found = level(sig.score or 0)
        # Score de suspect mais marqué « Pas suspect » par un superadmin.
        parts.append(LEVEL_LABEL[LEVEL_WATCH if found == LEVEL_SUSPECT else found][k])
    return " · ".join(parts)
