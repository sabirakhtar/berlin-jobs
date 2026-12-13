"""Finance title classification, city, remote and German detection."""

import re

AGENCY = (r"(consulting|personal|recruit|staffing|hays|"
          r"randstad|michael page|robert half|experis|"
          r"gulp|solcom|arbeitsvermitt|^dis ag|perzukunft|amoria|darwin|huzzle|talent)")

INVALID = (r"^initiativbewerbung|initiativbewerbung|talentpool|"
           r"^deine aufgaben|^\"+title|^zum \d|^wachstum durch")

ENTRY = (r"\bausbildung\b|duales? studium|dualer bachelor|"
         r"\bwerkstudent|werkstudierend|\bpraktikum\b|\bpraktikant|"
         r"\btrainee\b|traineeprogramm|bachelor thesis|"
         r"master student|studienkolleg|bachelor of science|"
         r"\bdhbw\b|\bhwr\b|b\.\s?a\.\s+in\b|"
         r"^b\.\s?a\.|abschlussarbeit")

# Accounting, tax and audit work, unless the title also says
# controlling or FP&A.
BOOKKEEPING = (r"buchhalt|accountant|accounting|accounts (payable|receivable)|"
               r"kreditor|debitor|payroll|lohn|steuer|\btax\b|\baudit|"
               r"revision|wirtschaftspruef|credit controll|treasury")

# "Controller" also means hardware, software, documents and tickets.
NOT_FINANCE = (r"embedded|firmware|hardware|software|engineer|entwickler|"
               r"developer|ingenieur|\bsps\b|\bplc\b|motion|flight|air traffic|"
               r"document|quality|qualitaet|fahrausweis|kontrolleur|"
               r"finanzberat|financial advisor|versicherung|immobilienmakler|"
               r"vertriebsmitarbeiter|sales representative")

# The order is the classifier: the most specific family first.
ORDER = [
    ("finance data & systems",
     r"finan\w*[\s\-&/]*(bi\b|data|system|transformation|analytics|"
     r"automation|digital)|(bi|data|systems?) (analyst|manager|lead)\b.*"
     r"(finance|controlling)|sap[\s\-/]*(s/4\s*)?(fi\b|co\b|fico|fi/co)"),
    ("supply chain finance",
     r"(supply chain|operations|logisti\w*|produktion\w*|production|werk\w*|"
     r"plant|inventory|procurement|einkauf\w*|cost|kosten\w*)"
     r"[\s\-&/]*([a-z]+[\s\-&/]+)?(controll\w*|finance|fp&a)|"
     r"werkscontroll|kostencontroll|operational finance"),
    ("fp&a", r"fp\s*&\s*a|\bfpa\b|financial planning|finanzplanung"),
    ("business partnering",
     r"(finance|financial) business partner|business partner\w* "
     r"(finance|controlling)|finance partner|finance\s*(&|and|und)\s*business partner|"
     r"commercial (finance|controll\w*)|"
     r"vertriebscontroll|sales controll"),
    ("strategy & analysis",
     r"strategic finance|finance strateg|financial analyst|finance analyst|"
     r"finanzanalyst|business analyst.*finance|commercial analyst|"
     r"analyst\W+(\(?m/w/d\)?\W+)?(of |in )?finance"),
    ("controlling",
     r"controll(er|ing)|finance manager|finance lead|head of finance|"
     r"leit(er|ung) finanz|finance director|director finance|"
     r"manager\W+finance"),
]

KEEP = [family for family, _ in ORDER]

# Stated in the title or the visible part of the description. "Hybrid"
# and a bare "Homeoffice" perk deliberately do not count.
REMOTE = re.compile(
    r"\bremote\b(?!\s+sensing)|fully[\s\-]remote|remote[\s\-]first|"
    r"100\s?%\s?(im\s)?(remote|home[\s\-]?office)|"
    r"ortsunabhaengig|full[\s\-]?remote")


def fold(s):
    s = (s or "").lower().strip()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


def classify(title):
    n = fold(title)
    if re.search(INVALID, n):
        return "invalid"
    if re.search(ENTRY, n):
        return "entry programme"
    if re.search(NOT_FINANCE, n):
        return "other"
    if re.search(BOOKKEEPING, n) and not re.search(r"controll|fp\s*&\s*a", n):
        return "bookkeeping"
    for family, rx in ORDER:
        if re.search(rx, n):
            return family
    return "other"


def role_group(family):
    return "finance" if family in KEEP else "excluded"


def seniority(title):
    n = fold(title)
    if re.search(r"\b(senior|sr\.?|lead|teamlead|teamleit\w*|leiter\w*|"
                 r"leitung|principal|head|director|chief|cfo)\b", n):
        return "senior"
    if re.search(r"\b(junior|jr\.?|entry|graduate|absolvent|"
                 r"einsteiger|associate)\b|absolvent|einsteiger|assisten[tz]|"
                 r"sachbearbeiter|verwaltungsangestellt", n):
        return "junior"
    return "mid"


# An advert that asks for more than basic German, against folded text.
_DE = (r"\b(?:deutsch(?!\w)|deutschkenntniss\w*|deutschniveau|german\b|"
       r"deutsche[rn] (?:und englische[rn] )?sprache)")
_GOOD = (r"\b(?:gute?[rns]?|sichere?[rns]?|fundierte?\w*|fliessend\w*|"
         r"verhandlungssicher\w*|ausgezeichnet\w*|exzellent\w*|"
         r"hervorragend\w*|einwandfrei\w*|muttersprach\w*|perfekt\w*|"
         r"fluent|native|proficien\w*|excellent|good|strong|solid|b2|c1|c2)\b")
# the gap stops at a sentence end and at a separate English requirement
_GAP = r"(?:(?!englischkenntniss|english skills)[^.;]){0,40}?"
GOOD_GERMAN = [re.compile(_GOOD + _GAP + _DE),
               re.compile(_DE + _GAP + _GOOD)]
OPTIONAL = re.compile(r"^[^.;,]{0,30}?(von vorteil|vorteilhaft|wuenschenswert|"
                      r"\bplus\b|advantage|nice to have|optional|beneficial)")


def wants_good_german(description):
    text = re.sub(r"\b(mind|min)\.", r"\1", fold(description))
    return any(not OPTIONAL.search(text[m.end():])
               for rx in GOOD_GERMAN for m in rx.finditer(text))


def is_agency(company):
    return bool(re.search(AGENCY, fold(company)))


def says_remote(title, description):
    return bool(REMOTE.search(fold(f"{title} . {description}")))


# "up to 50% remote" or "hybrid/remote" is not a remote job
PARTLY = re.compile(
    r"hybrid|teilweise|\b[1-9]\d?\s?%\s*([a-z]+\s){0,2}(remote|home)")


def partly_remote(title):
    return bool(PARTLY.search(fold(title)))


GERMAN_CITIES = {
    "berlin", "hamburg", "muenchen", "koeln", "frankfurt", "stuttgart",
    "duesseldorf", "leipzig", "dortmund", "essen", "bremen", "dresden",
    "hannover", "nuernberg", "duisburg", "bochum", "wuppertal",
    "bielefeld", "bonn", "muenster", "karlsruhe", "mannheim", "augsburg",
    "wiesbaden", "mainz", "braunschweig", "kiel", "aachen", "halle",
    "magdeburg", "freiburg", "krefeld", "luebeck", "erfurt", "rostock",
    "kassel", "potsdam", "saarbruecken", "heidelberg", "darmstadt",
    "regensburg", "ingolstadt", "ulm", "jena", "osnabrueck", "walldorf",
    "heilbronn", "wolfsburg", "paderborn", "koblenz", "wuerzburg",
    "erlangen", "ludwigsburg", "leverkusen", "neuss", "oldenburg",
}

ENGLISH_NAMES = {"munich": "muenchen", "cologne": "koeln",
                 "nuremberg": "nuernberg", "hanover": "hannover"}


def tidy_city(name):
    city = fold(name)
    city = re.sub(r"\s*\(.*?\)\s*$", "", city)
    city = re.sub(r",.*$", "", city)
    city = re.sub(r"(\s+im\s+breisgau|\s+am main|\s+an der .*)$", "", city)
    city = city.strip()
    return ENGLISH_NAMES.get(city, city) or "unknown"


def language(description):
    """German or English, by which common words appear more often."""
    text = (description or "").lower()
    german = len(re.findall(
        r"\b(und|der|die|das|mit|für|wir|du|sie|ist|bei|deine|ihre)\b", text))
    english = len(re.findall(
        r"\b(and|the|with|for|you|your|our|we|is|are|of)\b", text))
    return "de" if german > english else "en"
