"""Title classification, city normalisation and remote detection.

The role patterns are ported unchanged from the original Databricks
notebook 03 (chrisinho8/dach-data-job-market).
"""

import re

AGENCY = (r"(consulting|personal|recruit|staffing|hays|"
          r"randstad|michael page|robert half|experis|"
          r"gulp|solcom|amoria|darwin|huzzle|talent)")

INVALID = (r"^initiativbewerbung|initiativbewerbung|talentpool|"
           r"^deine aufgaben|^\"+title|^zum \d|^wachstum durch")

ENTRY = (r"\bausbildung\b|duales? studium|dualer bachelor|"
         r"\bwerkstudent|werkstudierend|\bpraktikum\b|\bpraktikant|"
         r"\btrainee\b|traineeprogramm|bachelor thesis|"
         r"master student|studienkolleg|bachelor of science|"
         r"\bdhbw\b|\bhwr\b|b\.\s?a\.\s+in\b|"
         r"^b\.\s?a\.|abschlussarbeit")

DATACENTRE = r"data\s*cent(er|re)|rechenzentrum|\bdceo\b"

FINANCE = (r"controlling|\bcontroller\b|finanzen|buchhalt|"
           r"\bfp&a\b|financial planning|finance transformation|"
           r"finance\s*&\s*accounting|finance business partner|"
           r"kaufmaennisch|vertriebscontrolling|"
           r"finance-consulting|finance solutions|"
           r"transaction advisory")

R_ARCHITECT = r"data\s+[\w\s\-&/]*architect|datenarchitekt"
R_ANALYTICS_ENG = r"analytics engineer"
R_ENGINEER = (r"data engineer|dateningenieur|\bbig data\b|"
              r"data platform|data scraping|data processing|"
              r"data\s*&\s*ai[\s\-]*engineer|"
              r"data\s+(migration|integration|pipeline)|"
              r"datenbankadministrator|database administrator|"
              r"\bdba\b")
R_DWH = (r"data warehouse|\bdwh\b|\betl\b|\bdbt\b|sap bw|"
         r"datasphere|data.?lake|data vault|data modeler|"
         r"data mesh|business data cloud")
R_GOVERNANCE = (r"data governance|data quality|data privacy|"
                r"master data|data steward|data management|"
                r"data strategy|data protection")
R_SCIENTIST = r"data scientist|data science"
R_ANALYST = r"data analyst|datenanalyst|\bbi analyst"
R_CONSULTANT = (r"data\s*&\s*ai|data and ai|data\s*&\s*analytics|"
                r"data analytics|data consultant|daten- und "
                r"prozessanalyse|\bdata expert\b|data insights|"
                r"\bit\s*&\s*data\b|business data")
R_BI = (r"\bbi\b|business intelligence|power ?bi|\btableau\b|"
        r"\bqlik\b|\bcelonis\b|sap analytics|process mining|"
        r"process intelligence|\bsac\b|reporting analyst|"
        r"\bjedox\b")

R_GENAI = (r"\bgenai\b|\bgen[\s\-]?ai\b|generative ai|generative ki|"
           r"\bllms?\b|\bllmops\b|large language model|"
           r"sprachmodell|foundation model|grundlagenmodell|"
           r"\brag\b|retrieval[\s\-]augmented|"
           r"prompt[\s\-]?engineer|agentic|\bai agent|\bki[\s\-]agent|"
           r"conversational ai|chatbot engineer|"
           r"\bai[\s\-]native|copilot engineer")
R_MLOPS = (r"\bmlops\b|\bml[\s\-]?ops\b|\bmodel ops\b|"
           r"ml[\s\-](platform|infrastructure|infra|engineer[\s\-]platform)|"
           r"machine learning (platform|infrastructure|infra|operations)|"
           r"model (serving|deployment|monitoring)|"
           r"\bai (platform|infrastructure|infra)\b|"
           r"\bki[\s\-]plattform\b|feature store")
R_ML = (r"mas?chine\s*learning|\bml[\s\-]?engineer|\bml[\s\-]?ingenieur|"
        r"maschinelles lernen|deep learning|\bdl engineer\b|"
        r"reinforcement learning|bestaerkendes lernen|"
        r"computer vision|bildverarbeitung|bilderkennung|"
        r"\bnlp\b|natural language processing|"
        r"sprachverarbeitung|speech recognition|spracherkennung|"
        r"\bai/ml\b|\bai\s*&\s*ml\b|recommender|"
        r"predictive model|forecasting engineer")
R_AI_RESEARCH = (r"applied scientist|research scientist|"
                 r"research engineer|forschungsingenieur|"
                 r"\bai research|\bki[\s\-]forsch|"
                 r"machine learning (researcher|scientist)|"
                 r"\bphd\b.*\b(ai|ml)\b")
R_AI_CONSULT = (r"\bai\s+(consultant|consulting|architect|advisor|"
                r"strategy|strateg|transformation|solution|"
                r"presales|sales engineer|product manager|"
                r"product owner|governance|ethics|compliance)|"
                r"\bki[\s\-]?(berater|architekt|strategie|"
                r"transformation)|"
                r"artificial intelligence (consultant|architect|"
                r"strategy|advisor)|"
                r"(consultant|architect|berater)\s+(fuer\s+)?"
                r"(ai|ki|artificial intelligence)\b")
R_AI_ENGINEER = (r"\bai\s*[\-/]?\s*(engineer|developer|entwickler|"
                 r"specialist|spezialist|expert)|"
                 r"\bki\s*[\-/]?\s*(engineer|developer|entwickler|"
                 r"spezialist|experte)|"
                 r"artificial intelligence engineer|"
                 r"\bai software engineer\b")
R_AI_OTHER = (r"\bai\b|\bki\b|artificial intelligence|"
              r"kuenstliche intelligenz")

# The order is the classifier: excludes, data families, AI families.
ORDER = [
    ("invalid", INVALID), ("entry programme", ENTRY),
    ("data centre", DATACENTRE), ("finance", FINANCE),
    ("data architect", R_ARCHITECT),
    ("analytics engineer", R_ANALYTICS_ENG),
    ("data engineer", R_ENGINEER), ("dwh / etl", R_DWH),
    ("data governance", R_GOVERNANCE),
    ("data scientist", R_SCIENTIST), ("data analyst", R_ANALYST),
    ("data consultant", R_CONSULTANT), ("bi developer", R_BI),
    ("ai research", R_AI_RESEARCH), ("genai / llm", R_GENAI),
    ("mlops", R_MLOPS), ("ml engineer", R_ML),
    ("ai consultant", R_AI_CONSULT), ("ai engineer", R_AI_ENGINEER),
    ("ai (other)", R_AI_OTHER),
]

DATA_FAMILIES = ["data engineer", "data analyst", "data scientist",
                 "data architect", "analytics engineer", "dwh / etl",
                 "data governance", "data consultant", "bi developer"]
AI_FAMILIES = ["ai engineer", "genai / llm", "ml engineer", "mlops",
               "ai consultant", "ai research"]
KEEP = DATA_FAMILIES + AI_FAMILIES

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
    for family, rx in ORDER:
        if re.search(rx, n):
            return family
    return "other"


def role_group(family):
    if family in AI_FAMILIES:
        return "ai"
    return "data" if family in DATA_FAMILIES else "excluded"


def seniority(title):
    n = fold(title)
    if re.search(r"\b(senior|sr\.?|lead|principal|head|director|"
                 r"staff|chief|vp)\b", n):
        return "senior"
    if re.search(r"\b(junior|jr\.?|entry|graduate|absolvent|"
                 r"einsteiger|associate)\b", n):
        return "junior"
    return "mid"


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
