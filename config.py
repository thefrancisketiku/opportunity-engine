"""What the engine looks for, and how it ranks it. Edit freely: the finder reads this on every run."""
import datetime as dt

Y = dt.date.today().year + 1          # the intake/cycle year we're hunting for (2027 in Nov 2026)

# Country tiers (Francis, 17 Nov 2026). Lower tier = higher priority. Points added to the score.
TIERS = {
    1: (["canada"], 3.0),
    2: (["germany"], 2.6),
    3: (["netherlands", "holland"], 2.3),
    4: (["sweden", "finland", "denmark", "norway", "iceland", "nordic"], 2.0),
    5: (["ireland", "estonia", "hungary", "poland", "portugal", "lithuania", "latvia", "czech", "austria", "belgium",
         "switzerland", "france", "italy", "spain", "korea", "japan", "singapore", "taiwan", "uae", "emirates",
         "new zealand", "australia", "europe", "eu", "erasmus", "global", "online", "worldwide", "international"], 1.6),
    6: (["uk", "united kingdom", "england", "scotland", "wales", "britain", "commonwealth"], 1.0),
    7: (["usa", "united states", "us"], 0.6),
}

CATEGORIES = ["scholarship", "fellowship", "speaking", "travel", "membership", "award", "route"]
# One sheet tab per category (Francis, 17 Nov 2026)
TABS = {"scholarship": "Scholarships", "fellowship": "Fellowships", "speaking": "Speaking", "travel": "Funded travel",
        "membership": "Memberships", "award": "Awards", "route": "Routes"}
OPP_TABS = [t for c, t in TABS.items() if c != "route"]

# Search pool. {Y} = next cycle year. Each run takes a rotating slice so every query comes round every few days.
# (query, category, freshness) freshness: "" = any time, "qdr:m" = past month, "qdr:w" = past week
QUERIES = [
    # --- scholarships: official sources first
    (f"site:eacea.ec.europa.eu OR site:erasmus-plus.ec.europa.eu Erasmus Mundus joint master {Y} scholarship robotics OR mechatronics OR AI", "scholarship", ""),
    (f"Erasmus Mundus joint master {Y} scholarship application deadline robotics", "scholarship", "qdr:m"),
    (f"Erasmus Mundus master {Y} scholarship artificial intelligence data science deadline", "scholarship", "qdr:m"),
    (f"Erasmus Mundus master {Y} scholarship innovation entrepreneurship OR digital media OR public policy", "scholarship", "qdr:m"),
    (f"site:daad.de scholarship master's international students {Y} engineering", "scholarship", ""),
    ("site:daad.de scholarship database development-related postgraduate courses", "scholarship", ""),
    (f"fully funded master's scholarship Germany {Y} African students engineering", "scholarship", "qdr:m"),
    (f"Heinrich Böll OR Konrad Adenauer OR Friedrich Ebert scholarship international master's {Y}", "scholarship", ""),
    (f"Mastercard Foundation Scholars Program master's {Y} application University of Toronto OR UBC OR McGill", "scholarship", ""),
    (f"fully funded master's scholarship Canada {Y} international students engineering deadline", "scholarship", "qdr:m"),
    (f"site:educanada.ca scholarships international students {Y}", "scholarship", ""),
    (f"entrance scholarship master's Canada international {Y} graduate funding guaranteed", "scholarship", "qdr:m"),
    (f"Netherlands master's scholarship {Y} non-EU excellence scholarship engineering deadline", "scholarship", "qdr:m"),
    (f"site:studyinnl.org OR site:studyinholland.nl scholarship {Y}", "scholarship", ""),
    (f"Justus Louise van Effen OR Amsterdam Excellence OR Twente Scholarship OR Eindhoven Talent {Y}", "scholarship", ""),
    (f"Swedish Institute OR KTH OR Chalmers OR Lund scholarship master's {Y} non-EU", "scholarship", ""),
    (f"Finland university master's scholarship {Y} non-EU tuition waiver Aalto OR Tampere OR Helsinki", "scholarship", ""),
    (f"Denmark OR Norway master's scholarship {Y} non-EU DTU OR Aarhus", "scholarship", ""),
    (f"Stipendium Hungaricum {Y} application deadline", "scholarship", ""),
    (f"Global Korea Scholarship GKS graduate {Y}", "scholarship", ""),
    (f"MEXT scholarship {Y} research student Nigeria embassy", "scholarship", ""),
    (f"Ireland Government of Ireland international education scholarship {Y} OR university scholarship non-EU master's", "scholarship", ""),
    (f"Estonia OR Poland OR Lithuania master's scholarship {Y} international students IT", "scholarship", ""),
    (f"Singapore OR Taiwan scholarship master's {Y} international engineering fully funded", "scholarship", ""),
    (f"fully funded master's scholarships {Y} for Nigerians", "scholarship", "qdr:m"),
    (f"fully funded scholarships for African students {Y} master's deadline", "scholarship", "qdr:w"),
    (f"Commonwealth master's scholarship {Y} OR Chevening {Y} OR GREAT scholarship Nigeria", "scholarship", ""),
    (f"UK university scholarship Nigeria {Y} master's engineering Leeds OR Manchester OR Bradford OR Huddersfield", "scholarship", ""),
    (f"Fulbright foreign student program Nigeria {Y}", "scholarship", ""),
    # --- fellowships / leadership programmes
    (f"fellowship young African leaders {Y} fully funded application", "fellowship", "qdr:m"),
    (f"global leadership fellowship {Y} young professionals fully funded apply", "fellowship", "qdr:m"),
    (f"tech OR AI fellowship {Y} Africa fully funded early career", "fellowship", "qdr:m"),
    (f"media OR journalism fellowship {Y} young Africans fully funded", "fellowship", "qdr:m"),
    (f"YALI OR Atlas Corps OR Obama Foundation Leaders Africa {Y}", "fellowship", ""),
    # --- speaking
    (f"call for speakers {Y} Africa tech conference", "speaking", "qdr:m"),
    (f"call for speakers {Y} youth conference OR summit international", "speaking", "qdr:m"),
    (f"call for proposals {Y} conference AI OR creator economy OR marketing speakers", "speaking", "qdr:m"),
    (f"TEDx speaker application {Y} Lagos OR Abuja OR Ibadan", "speaking", "qdr:m"),
    (f"site:sessionize.com call for speakers {Y} Africa OR AI", "speaking", "qdr:m"),
    # --- funded travel
    (f"fully funded conference {Y} young leaders travel grant", "travel", "qdr:m"),
    (f"fully funded youth forum {Y} application UN OR Commonwealth OR AU", "travel", "qdr:m"),
    (f"One Young World {Y} scholarship OR ECOSOC Youth Forum {Y} OR YouthConnekt {Y}", "travel", ""),
    (f"fully funded exchange programme {Y} young professionals Germany OR Canada OR Netherlands", "travel", "qdr:m"),
    (f"travel grant {Y} conference AI researchers Africa", "travel", "qdr:m"),
    # --- memberships (status + access)
    ("Fellowship of the Royal Society of Arts FRSA how to apply young", "membership", ""),
    ("Chartered Institute of Marketing membership Nigeria OR international affiliate", "membership", ""),
    ("Nigerian Institute of Public Relations OR CIPR international membership graduate", "membership", ""),
    ("Royal Commonwealth Society youth membership OR Commonwealth youth network join", "membership", ""),
    ("IEEE Young Professionals OR IET membership Africa graduate engineer", "membership", ""),
    ("Global Shapers Community apply hub Nigeria", "membership", ""),
    ("prestigious young leaders network apply membership Africa invitation", "membership", "qdr:m"),
    ("Royal Television Society OR broadcasting association international membership young", "membership", ""),
    ("Institute of Directors Nigeria young directors OR JCI Nigeria membership", "membership", ""),
    ("Rotary OR Rotaract OR Toastmasters club Lagos OR Abuja professional members", "membership", ""),
    # --- awards
    (f"young achievers award {Y} nominations open Africa", "award", "qdr:m"),
    (f"Commonwealth Youth Awards {Y} OR Diana Award {Y} OR Future Awards Africa {Y} nominations", "award", ""),
    (f"under 30 award {Y} nominations Africa tech OR media", "award", "qdr:m"),
    (f"global student OR young innovator prize {Y} engineering AI application", "award", "qdr:m"),
    # --- residency / citizenship routes (watch for changes)
    ("Express Entry draw latest CRS", "route", "qdr:w"),
    ("Germany Chancenkarte OR Blue Card OR citizenship rules change", "route", "qdr:m"),
    ("Netherlands orientation year OR highly skilled migrant change", "route", "qdr:m"),
    ("Canada study permit cap OR PGWP change international students", "route", "qdr:m"),
    ("Global Talent visa OR High Potential Individual visa change UK", "route", "qdr:m"),
    ("Estonia OR Portugal OR Ireland digital nomad OR startup visa OR critical skills change", "route", "qdr:m"),
]

# Francis's "30 websites for PhD and Master scholarships" list (added 21 Dec 2026, every site checked that day).
# Searched through Google (several block bots), SITES_PER_RUN a day in rotation on top of QUERIES.
# Left out: bandi.miur.it and scholarship-positions.com (do not load), phdinfrance.com, phdposition.com and
# postgraduatescholarships.co.uk (parked or empty), the Facebook group (login only), mercor.com (jobs, no scholarships).
_FUNDED = f"fully funded scholarship master's OR PhD {Y} engineering OR AI OR robotics"
SITES = {   # domain: (search words, freshness)
    "findaphd.com": (_FUNDED, "qdr:m"), "academicpositions.com": (_FUNDED, "qdr:m"),
    "scholars4dev.com": (f"fully funded master's scholarship {Y}", "qdr:m"),
    "jobs.sciencecareers.org": ("fully funded PhD engineering OR AI OR robotics", "qdr:m"),
    "studyinternational.com": (f"scholarships master's {Y}", ""), "scholarshipdb.net": (_FUNDED, "qdr:m"),
    "sciencejobs.org": ("PhD position engineering OR AI OR robotics", "qdr:m"),
    "jobs.ac.uk": ("funded PhD studentship international engineering OR AI OR robotics", "qdr:m"),
    "euraxess.ec.europa.eu": ("fully funded PhD OR scholarship engineering OR AI OR robotics", "qdr:m"),
    "all-acad.com": ("PhD scholarship engineering", ""), "grants.at": ("scholarship master OR PhD international students", ""),
    "opportunitiescorners.com": (f"fully funded {Y}", "qdr:m"), "jobs.csiro.au": ("PhD scholarship OR studentship", ""),
    "chinesescholarshipcouncil.com": (f"master's scholarship {Y}", ""), "cuas.cn": ("scholarship international students", ""),
    "securemyscholarship.com": ("fully funded master's scholarship", ""),
    "universitypositions.eu": ("PhD position engineering OR AI OR robotics", "qdr:m"),
    "phdportal.com": ("scholarship engineering fully funded", ""),
    "scholarshiproar.com": (f"fully funded master's scholarship {Y}", "qdr:m"),
    "postdocjobs.com": ("PhD OR fellowship engineering", "qdr:m"), "vacancyedu.com": ("PhD fully funded engineering OR AI OR robotics", "qdr:m"),
    "scholarships.com": ("international graduate engineering scholarship", ""),
}
SITES_PER_RUN = 5                       # the whole list comes round about once a week
SITE_QUERIES = [(f"site:{d} {w}", "scholarship", f) for d, (w, f) in SITES.items()]

# Never worth reading
SKIP_DOMAINS = ["facebook.com", "instagram.com", "tiktok.com", "youtube.com", "pinterest.", "quora.com", "x.com",
                "twitter.com", "scribd.com", "slideshare.", "amazon.", "reddit.com/r/", "nairaland.com"]
