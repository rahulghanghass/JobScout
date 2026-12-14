"""Screens and scores stored jobs against one resume, and writes the personal shortlist.
Rules and word lists only, no AI service. The resume is read at run time and nothing of it leaves this computer.
Usage: match.py RESUME.md FOLDER [ISO end]. Every result quotes the posting and the resume line it rests on."""
import hashlib, json, math, os, re, sys
from datetime import date
from pathlib import Path
from fields import CONFIG, DEGREE, extract

SPONSORS = {x['i']: x for x in json.loads(Path('sponsors.json').read_text(encoding='utf-8'))}
WEIGHTS, LEVELS = CONFIG['weights'], CONFIG['levels']
SKILLS, DUTIES = ({k: re.compile(rx, re.I) for k, rx in CONFIG[part].items()} for part in ('skills', 'duties'))
INDUSTRIES = {k: (v['naics'], re.compile(rf"\b({v['text']})\b", re.I)) for k, v in CONFIG['industries'].items()}
MONTHS = {m: n for n, m in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split(), 1)}

# ---------------------------------------------------------------- resume


class Resume:
    """Evidence lines with their level. Work experience, projects and coursework stay apart."""

    def __init__(self, text, today):
        self.lines, self.jobs, self.degrees, self.certificates = [], [], [], []
        section = head = level = ''
        for line in filter(None, map(str.strip, text.splitlines())):
            if line.startswith('## '):
                section, head = line[3:].lower(), ''
            elif line.startswith('### '):
                head = line[4:]
                if 'experience' in section:
                    level, self.jobs = 'professional', self.jobs + [dict(head=head, span=self.span(head, today))]
                    self.lines.append((level, head.split('|')[0].strip(), len(self.jobs) - 1))
                elif 'project' in section:
                    level = 'coursework' if 'coursework' in head.lower() else 'personal project'
                    self.lines.append((level, head, None))
                elif 'education' in section:
                    level = 'coursework'
                    self.degrees.append(head)
            elif 'skill' in section:
                for item in re.split(r',\s*(?![^()]*\))', re.sub(r'\*\*.*?\*\*', '', line)):
                    self.lines.append(('coursework' if 'coursework' in item.lower() else 'listed', item.strip(), None))
            elif 'certif' in section:
                self.certificates.append(line)
                self.lines.append(('certificate', line, None))
            elif head:
                self.lines.append((level, line.lstrip('- '), len(self.jobs) - 1 if level == 'professional' else None))
        self.months = len(set().union(*(j['span'] for j in self.jobs)))
        if not self.jobs or not self.degrees:
            raise ValueError('the resume needs "## ...EXPERIENCE" and "## EDUCATION" with "### Title | Employer | Mon YYYY – Mon YYYY" entries')
        self.skills, self.duties = ({k: self.find(rx) for k, rx in table.items()} for table in (SKILLS, DUTIES))
        for k, others in CONFIG['implies'].items():
            self.skills[k] = self.find(re.compile('|'.join(SKILLS[o].pattern for o in (k, *others)), re.I))
        # The heading of a job names its industry. A word in the skills list shows none.
        self.lines, every = [x for x in self.lines if x[0] != 'listed'] + [('professional', j['head'], n) for n, j in enumerate(self.jobs)], self.lines
        self.industries = {k: self.find(rx) for k, (_, rx) in INDUSTRIES.items()}
        self.lines = every

    @staticmethod
    def span(head, today):
        found = re.search(r'([A-Z][a-z]{2})\w* (\d{4})\s*[–-]\s*(?:([A-Z][a-z]{2})\w* (\d{4})|Present)', head)
        if not found:
            raise ValueError(f'no dates in "{head}"')
        first = int(found[2]) * 12 + MONTHS[found[1].lower()]
        last = int(found[4]) * 12 + MONTHS[found[3].lower()] if found[3] else today.year * 12 + today.month
        return set(range(first, last))

    def find(self, rx):
        """(credit, level, quote, months of work that show it). A skill that only a course or a
        private project shows never counts as work experience, even when the skills list names it."""
        hits = [(LEVELS[level], level, line) for level, line, _ in self.lines if rx.search(line)]
        shown = [h for h in hits if h[1] != 'listed'] or hits
        if not shown:
            return 0.0, '', '', 0
        months = set().union(*(self.jobs[n]['span'] for _, line, n in self.lines if n is not None and rx.search(line)), set())
        return (*max(shown, key=lambda h: h[0]), len(months))


# ---------------------------------------------------------------- posting

NUMBER = {w: n for n, w in enumerate('one two three four five six seven eight nine ten'.split(), 1)}
YEARS = re.compile(r'\b(\d{1,2}|' + '|'.join(NUMBER) + r')\s*(?:\(\d+\)\s*)?\+?\s*(?:(?:-|–|to)\s*\d+\s*)?\+?\s*(?:or more |plus )?(?:years?|yrs?)\b', re.I)
HEDGED = re.compile(r'\b(preferred|preferably|desired|desirable|a plus|nice to have|bonus|ideally|an asset|helpful|advantageous|(is|are) valued|no (prior|previous)\b.*\brequired)\b', re.I)
EITHER = re.compile(r'\bor\b|/|such as|e\.g\.|similar|equivalent|at least one|one of', re.I)
GENERIC = re.compile(r'\b(relevant|related|similar|professional|progressive\w*|work(ing)?|business|analy\w+|data|report\w*|equivalent|project|technical|experience required)\b', re.I)
# Examples and "familiarity with" leave room for an equivalent, so a missing one is a question and no refusal.
LOOSE = re.compile(r'such as|e\.g\.|similar|equivalent|\betc\b|familiar|exposure|understanding of|\bknowledge\b', re.I)
NOISE = re.compile(r'\bbenefits?\b|insurance (plan|coverage)|paid (time|holidays)|401|equal opportunity|qualified applicants|sponsorship|encouraged to apply|background check|salary|per hour|pay (range|rate)|competitive', re.I)
SOFT = re.compile(r'communicat|interpersonal|detail|team|organi[sz]|self[- ]|motivat|multi-?task|priorit|deadline|independent|problem[- ]solv|critical think|curio|adapt|flexib|'
    r'integrity|attitude|collaborat|judg|initiative|leadership|fast[- ]paced|relationship|accura|time management|ambigu|eligib|authori|physical|lift|travel|background check|drug', re.I)
# Conditions of the job that only the person can confirm. Personal traits such as teamwork are not listed.
CONDITION = re.compile(r'physical|\blift|travel|background check|drug|weekend|evening|overtime', re.I)
REFUSED = [re.compile(rx, re.I) for rx in (
    r'\b(no|not|unable|cannot|can.t|won.t|without|nor)\b[^.;]{0,80}\b(sponsor(ship|ed|ing)?|immigration support)\b(?! (project|program|research|event))',
    r'\b(sponsorship|visa sponsor\w*)\b[^.;]{0,60}\b(not|unavailable|no longer|only be open to current)\b',
    r'\bsponsorship (offered|available|eligible)\s*[:?]+\s*no\b',
    r'\bdo not apply if\b[^.;]{0,80}\bsponsor',
    r'\b(H-?1B|OPT|CPT|F-?1|visa holders?)\b[^.;]{0,120}\b(not (be )?(accepted|considered|eligible)|ineligible)\b',
)]
OFFERED = re.compile(r'\b(will|may|can|able to|eligible for|offers?|available|open to|provides?)\b[^.;]{0,50}\b(sponsor(ship|ing)?\b|H-?1B)(?! (project|program|research))|H-?1B\w* (visas? )?(are )?(available|welcome)', re.I)
CITIZEN = re.compile(r'\b(must|required?|requires|only|need to)\b[^.;]{0,50}\b(citizens?(hip)?\b(?! service)|U\W?S\W? persons?|permanent residents?|green card)|\b(citizens?(hip)?|U\W?S\W? persons?|permanent residents?|green card)\b[^.;]{0,50}\b(required|only|is a must|mandatory)|ineligible for hire', re.I)
CLEARANCE = re.compile(r'\b(security|secret|government|federal|public trust) clearance( process)?\b|\btop secret\b|\bTS/SCI\b', re.I)
LICENCE = re.compile(r"\b(CPA|certified public accountant|CFA|PMP|CISSP|CISA|RHIA|RHIT|CPC|CCS|RN|registered nurse|bar admission|series \d+|Epic certif\w+|certif\w+ in Epic|professional engineer|six sigma (green|black) belt|licensed)\b(?! (or|/|and) (equivalent|similar))", re.I)
ADVANCED = re.compile(r"\b(Ph\.?\s?D|doctorate|doctoral degree|juris doctor|\bJ\.?D\.? (degree|required)|\bM\.?D\.? degree|Pharm\.?D)\b", re.I)
# Fields that a degree in business analytics is. A posting that asks for another field alone does not match.
OWN_FIELD = re.compile(r'\b(business|analytics?|data|statistic\w*|quantitative|STEM|management information|information (systems|management)|related|relevant|similar|any (field|discipline)|equivalent|applicable|comparable)\b', re.I)
NAMED_FIELD = re.compile(r"\b(degree|bachelor\S*|master\S*|B[AS]|M[AS])\b[^.;]{0,25}\b(in|of)\b(?! (experience|one|any|progress|the following|obtaining)\b)\s+\w+", re.I)
HEADING = r'(?:(?:Key|Primary|Essential|Job|Position|Required|Minimum|Basic|Preferred|Desired|Additional)\s+)*(?:Responsibilities|Duties|Qualifications|Requirements|Skills|Education|Experience|Benefits|Overview)\b:?'
INLINE = re.compile(rf'(?:^|(?<=[a-z.!?:)])\s+)({HEADING})\s+(?=[A-Z•\d])', re.M)


def readable(text):
    """Some portals drop all line breaks. Put one around headings and after sentences, change no word."""
    text = text or ''
    if len(text) > 600 and text.count('\n') * 400 < len(text):
        text = INLINE.sub(r'\n\1\n', text)
        text = re.sub(r'(?<=[a-z)])([.;])\s+(?=[A-Z])|\s+(?=[•·])', lambda m: (m[1] or '') + '\n', text)
    return text


def sentences(lines):
    return [s.strip(' •·*-–\t') for line in lines for s in re.split(r'(?<=[.;!?*])\s+(?=[A-Z*])', line) if s.strip(' •·*-–\t')]


# A field of work that "relevant experience in ..." asks for by name.
FIELD = re.compile(r'\b(accounting|financ(?:e|ial)|audit|tax|marketing|sales|human resources|engineering|nursing|clinical|legal|insurance|teaching|underwriting|construction|supply chain|procurement|cyber)', re.I)

# Wording that accepts any professional experience for the years.
OPEN = re.compile(r'\bor (a )?(closely )?related\b|\brelated field|\bor similar|\bcomparable|\bclosely related|\bequivalent|\banalytical role', re.I)
# Years in a profession that needs a licence: "as a Registered Nurse", "nursing experience".
PROFESSION = r'(?:registered nurse|rn|lpn|nurse practitioner|nurse|physician|pharmacist|dentist|attorney|lawyer|therapist|social worker|electrician|plumber|certified public accountant|cpa)'
LICENSED = re.compile(rf'\bas an? (?:[\w-]+ ){{0,3}}{PROFESSION}\b|\b{PROFESSION} experience\b|\b(?<!skilled )nursing\b(?! (?:home|facilit|informatics|attendant))', re.I)


def firm(s):
    """The part of a line that is no mere preference: "7 years in finance, preferably FP&A" asks for 7 years."""
    parts = re.split(r';\s+|,?\s+\(?(?=(?:preferably|ideally)\b)|(?<=required),?\s+', s)
    return '; '.join(p for p in parts if p and not HEDGED.search(p))


def short(s, n=160):
    s = ' '.join(s.split())
    return s if len(s) <= n else s[:n - 1].rsplit(' ', 1)[0] + '…'


def authorization(text):
    """(reason to reject, the sentence) or ('offered' or '', sentence) for a person who needs an H-1B later."""
    offered = ''
    # The dots of "U.S." are no end of a sentence.
    for s in sentences(re.sub(r'\bU\.\s?S\.', 'U\u2024S\u2024', text or '').splitlines()):
        if any(rx.search(s) for rx in REFUSED) and not re.search(r'sponsored (by a separate|project|research)|sponsor.s', s, re.I):
            return 'the posting rules out sponsorship', s.replace('\u2024', '.')
        if CITIZEN.search(s) and not re.search(r'regardless|without regard|discriminat', s, re.I):
            return 'only citizens or permanent residents', s.replace('\u2024', '.')
        if CLEARANCE.search(s) and not HEDGED.search(s) and not re.search(r'\bno (security )?clearance|customs', s, re.I):
            return 'a security clearance is required', s.replace('\u2024', '.')
        if not offered and OFFERED.search(s) and re.search(r'visa|H-?1B|applicant|employment|position|immigration', s, re.I):
            offered = s.replace('\u2024', '.')
    return '', offered


# Years for people without the degree: "High school diploma and 7 years", "5 years in lieu of a degree".
WITHOUT_DEGREE = re.compile(r"\bin lieu\b|substitut|requirements? (is|are) not met|high school|\bGED\b|\bassociate.?s?\b", re.I)


def screen(resume, f, text):
    """(failed, unproven, notes): mandatory lines that the resume contradicts or does not show."""
    failed, unproven, notes = [], [], []
    stated = [p for s in sentences(f.get('mandatory_qualifications', [])) if not NOISE.search(s) and (p := firm(s))]
    # Years and degrees count wherever they stand, unless the sentence or its section makes them a preference.
    preferred = set(sentences(f.get('preferred_qualifications', [])))
    extra = [p for s in sentences(f.get('experience', []) + f.get('education', [])) if s not in preferred and (p := firm(s)) and p not in stated]
    have = resume.months / 12
    years = lambda s: [n for m in YEARS.finditer(s) if not re.match(r'[^.;]{0,20}\b(of age|old)\b', s[m.end():])
                       # "With 90 years of experience, we ..." is about the company.
                       for n in [int(m[1]) if m[1].isdigit() else NUMBER[m[1].lower()]] if n <= 20]
    degree = [s for s in stated + extra if re.search(r"bachelor|master|\b[BM][AS]\b", s, re.I)]
    # "Master's and 2 years" on one line is enough when the next one says "Bachelor's and 4 years".
    reached = any(years(s) and min(years(s)) <= have for s in degree)
    for s in stated + [s for s in extra if re.search(r'requir|must|minimum|at least|qualif|\d\+? (years|yrs)', s, re.I)]:
        named = {k: resume.skills[k] for k, rx in SKILLS.items() if rx.search(s)}
        kinds = {k: resume.duties[k] for k, rx in DUTIES.items() if k not in CONFIG['general'] and rx.search(s)}
        wanted = years(s)
        if WITHOUT_DEGREE.search(s) and (degree or s not in stated) or s in degree and reached and wanted and min(wanted) > have:
            wanted = []
        if wanted and re.search(r'experience|background|work|practice|years in\b|in a\b|as a', s, re.I):
            # "5 years in security, including 3 years in a hospital" asks for 5 years.
            part = re.search(r'\b(includ\w+|of which|with (at least|a minimum))\b', s, re.I) and not re.search(DEGREE, s, re.I)
            need = max(wanted) if part else min(wanted)
            if need > have:
                failed.append(f'needs {need} years, the resume shows {have:.1f}: "{short(s)}"')
                continue
            rest = s
            if re.search(DEGREE, s, re.I):
                # "Degree in marketing or accounting and 2 years in reporting" asks for years in reporting.
                rest = re.split(DEGREE, s[YEARS.search(s).end():], flags=re.I)[0]
                named, kinds = ({k: x for k, x in part.items() if {**SKILLS, **DUTIES}[k].search(rest)} for part in (named, kinds))
            pick = max if EITHER.search(s) or not named else min
            systems = [x[0] for k, x in named.items() if k not in CONFIG['fields']]
            if LICENSED.search(rest) and not resume.find(LICENSED)[0]:
                # "As a nurse or in a related field" may be open to others. Only a person can tell.
                (unproven if OPEN.search(rest) or 'and/or' in rest else failed).append(f'needs {need} years in a licensed profession: "{short(s)}"')
            elif OPEN.search(rest):
                if missing := [k for k, x in named.items() if not x[0]]:
                    notes.append(f'{", ".join(missing)} not shown in the resume: "{short(s)}"')
            elif systems and not pick(systems) and not LOOSE.search(s):
                failed.append(f'needs {need} years with a system that the resume does not show: "{short(s)}"')
            elif named or kinds:
                best = pick(x[3] for x in (named or kinds).values()) / 12
                if best < need:
                    unproven.append(f'needs {need} years of it, the resume shows {best:.1f}: "{short(s)}"')
            elif asked := FIELD.findall(rest[YEARS.search(rest).end():] if rest is s else rest):
                best = max(resume.find(re.compile(rf'\b{x}', re.I))[3] for x in asked) / 12
                if best < need:
                    unproven.append(f'needs {need} years of {" or ".join(dict.fromkeys(x.lower() for x in asked))}, the resume shows {best:.1f}: "{short(s)}"')
            elif not GENERIC.search(s) and len(s.split()) > 6:
                unproven.append(f'kind of experience not shown: "{short(s)}"')
        elif named and s in stated:
            got = [x[0] for x in named.values()]
            if not (max(got) if EITHER.search(s) else min(got)):
                missing = ', '.join(k for k, x in named.items() if not x[0])
                (unproven if LOOSE.search(s) else failed).append(f'{missing} not in the resume: "{short(s)}"')
        if ADVANCED.search(s) and not re.search(r"\bor\b|/|bachelor|master", s, re.I):
            failed.append(f'doctoral degree: "{short(s)}"')
        elif re.search(DEGREE, s, re.I) and NAMED_FIELD.search(s) and not OWN_FIELD.search(s):
            failed.append(f'degree in another field: "{short(s)}"')
        if LICENCE.search(s) and not any(re.search(re.escape(LICENCE.search(s)[0]), c, re.I) for c in resume.certificates):
            (unproven if EITHER.search(s) or re.search(r'knowledge of[^,;]*$', s[:LICENCE.search(s).start()], re.I) else failed).append(f'{LICENCE.search(s)[0]} not in the resume: "{short(s)}"')
        if re.search(r"driver.?s licen[sc]e", s, re.I):
            notes.append('a driver license is required')
        if s not in stated:
            continue
        # The fields named beside a degree are fields of study.
        if (missing := [k for k, x in kinds.items() if not x[0]]) and (wanted or not re.search(DEGREE, s, re.I)):
            notes.append(f'{", ".join(missing)} not shown in the resume: "{short(s)}"')
        elif not (named or kinds or wanted or re.search(DEGREE, s, re.I) or SOFT.search(s) and not CONDITION.search(s)) and len(s.split()) > 2:
            notes.append(f'not confirmed: "{short(s)}"')
    return list(dict.fromkeys(failed)), list(dict.fromkeys(unproven)), list(dict.fromkeys(notes))


# ---------------------------------------------------------------- score


# A line that starts with one of these describes a duty, for postings without a heading above their duties.
ACTION = re.compile(r"(you will |you.ll |will |responsible for |responsibilities include )?(\w+ly )?(administer|analy[sz]|assess|assign|assist|audit|automat|build|calculat|clean|coach|collaborat|collect|communicat|compil|complet|conduct|configur|consult|coordinat|"
    r"creat|defin|deliver|design|determin|develop|direct|document|driv|enhanc|ensur|establish|evaluat|execut|facilitat|gather|generat|guid|handl|help|identif|implement|improv|install|integrat|interpret|investigat|lead|liais|maintain|manag|monitor|"
    r"negotiat|operat|optimi|organi[sz]|oversee|own|participat|partner|perform|plan|prepar|present|process|produc|provid|recommend|reconcil|repair|report|research|resolv|respond|review|run|serv|set|support|teach|test|track|train|translat|troubleshoot|updat|us|validat|work|writ)(e|es|s|ing|ies|y|t)?\b", re.I)
FILLER = re.compile(r'other (related )?(duties|responsibilities|tasks|projects|assignments)|duties as (assigned|required)|as assigned|attend\w* meetings|safety (rules|policies|standards)|policies and procedures', re.I)


def concepts(line, *tables):
    return [(k, found[k]) for rx, found in tables for k in rx if rx[k].search(line)]


def covered(resume, lines):
    """Credit of each line, and what was and was not found. A line that names no known duty or skill gets
    nothing: the resume does not show it. Filler and soft skills are left out."""
    credits, hits, gaps, unknown = [], {}, {}, []
    for line in lines:
        found = concepts(line, (DUTIES, resume.duties), (SKILLS, resume.skills))
        if NOISE.search(line) or not found and (len(line.split()) < 4 or FILLER.search(line) or SOFT.search(line)):
            continue
        if not found:
            unknown.append(line)
        # "Power BI, Tableau or similar" asks for one of them.
        tools = [x[0] for k, x in found if k in SKILLS]
        rest = [x[0] for k, x in found if k not in SKILLS]
        if rest and not tools and all(k in CONFIG['general'] for k, _ in found):
            # Every office job documents, coordinates and improves. That alone is half a match.
            rest = [x / 2 for x in rest]
        marks = rest + ([max(tools)] if tools and EITHER.search(line) else tools)
        credits.append(sum(marks) / len(marks) if marks else 0.0)
        for k, x in found:
            (hits if x[0] else gaps)[k] = x
    return credits, hits, gaps, unknown


def seniority(title, resume):
    t = title.lower()
    if re.search(r'\b(director|vp|vice president|head of|chief|principal|manager)\b', t):
        return 0.0
    if re.search(r'\b(lead|staff|iv|iii|5|4)\b', t):
        return 0.5
    if re.search(r'\b(senior|sr)\b', t):
        return 1.0 if resume.months >= 36 else 0.5
    return 1.0


def score(resume, title, f, employer, text):
    """{part: (fraction or None when the posting does not state it, explanation)}."""
    parts = {}
    mean = lambda credits, least=1: sum(credits) / len(credits) if len(credits) >= least else None
    # Some portals file the duties under another heading, so action lines outside the qualifications count as well.
    other = {x for k in ('mandatory_qualifications', 'preferred_qualifications') for x in f.get(k, [])}
    duties = f.get('responsibilities') or [s for s in sentences((text or '').splitlines()) if s not in other and ACTION.match(s)]
    credits, hits, gaps, _ = covered(resume, sentences(duties))
    parts['responsibilities'] = (mean(credits, 3), hits, gaps)
    must = [p for s in sentences(f.get('mandatory_qualifications', [])) if (p := firm(s))]
    # A line that only asks for years or a degree was settled by the screening.
    credits, hits, gaps, _ = covered(resume, [s for s in must if concepts(s, (SKILLS, resume.skills)) or not (YEARS.search(s) or re.search(DEGREE, s, re.I))])
    parts['skills'] = (mean(credits), hits, gaps)
    wanted = [int(m[1]) if m[1].isdigit() else NUMBER[m[1].lower()] for s in must for m in YEARS.finditer(s)]
    wanted = [n for n in wanted if n <= 20]
    years = min(1.0, resume.months / 12 / max(wanted)) if wanted and max(wanted) else 1.0
    parts['experience'] = ((2 * years + seniority(title, resume)) / 3, {}, {})
    asked = [k for k, (_, rx) in INDUSTRIES.items() for s in f.get('industry_experience', []) if rx.search(s)]
    naics = SPONSORS.get(employer, {}).get('naics', '')
    own = [k for k, (codes, _) in INDUSTRIES.items() if naics.startswith(tuple(codes))]
    pool = {k: resume.industries[k] for k in asked or own}
    best = max((x[0] for x in pool.values()), default=0.0)
    # An employer's own industry counts only as a plus. A requirement in the posting always counts.
    parts['industry'] = (best if asked or best == 1.0 else None, {k: x for k, x in pool.items() if x[0]}, {k: x for k, x in pool.items() if not x[0]})
    credits, hits, gaps, _ = covered(resume, sentences(f.get('preferred_qualifications', [])))
    parts['preferred'] = (mean(credits), hits, gaps)
    # The weight of a part that the posting does not state is shared among the stated parts.
    stated = {k: v[0] for k, v in parts.items() if v[0] is not None}
    total = 100 * sum(WEIGHTS[k] * x for k, x in stated.items()) / sum(WEIGHTS[k] for k in stated)
    return math.floor(total + 1e-9), parts


def core(hits):
    """Specific duties and tools that paid work shows."""
    return [k for k, x in hits.items() if x[1] == 'professional' and k not in CONFIG['general']]


def evaluate(resume, job):
    """dict(outcome, score, reasons, gaps, sponsorship) for one stored job with a description."""
    text = readable(job['description'])
    f = extract(text)
    refusal, quote = authorization(text)
    failed, unproven, notes = screen(resume, f, text)
    if refusal:
        failed.insert(0, f'{refusal}: "{short(quote)}"')
    total, parts = score(resume, job['title'], f, job['i'], text)
    if parts['responsibilities'][0] is None:
        total = None
        unproven.append('the posting states too few duties to compare')
    elif len(core({**parts['responsibilities'][1], **parts['skills'][1]})) < 3:
        unproven.append('fewer than three specific duties or tools of the posting appear in the resume')
    if not f.get('mandatory_qualifications'):
        unproven.append('no section with requirements was found in the posting, so nothing mandatory could be checked')
    reasons = []
    for name, (x, hits, gaps) in parts.items():
        line = f'{name.capitalize()}: ' + ('not stated, weight shared' if x is None else f'{WEIGHTS[name] * x:.0f} of {WEIGHTS[name]}')
        strong = [k for k, h in hits.items() if h[1] == 'professional']
        other = [f'{k} ({h[1]})' for k, h in hits.items() if h[1] != 'professional']
        if strong:
            line += '. Work experience: ' + ', '.join(strong[:9])
        if other:
            line += '. Weaker evidence: ' + ', '.join(other[:5])
        if gaps:
            line += '. Not shown: ' + ', '.join(list(gaps)[:6])
        reasons.append(line)
    # The line of paid work that shows most of what this posting asks for.
    asked = [{**SKILLS, **DUTIES}[k] for k in core({**parts['responsibilities'][1], **parts['skills'][1]})]
    if asked:
        proof = max((line for level, line, _ in resume.lines if level == 'professional'), key=lambda line: sum(rx.search(line) is not None for rx in asked))
        reasons.append(f'Resume: "{short(proof, 220)}"')
    # An open question matters only where the score is high enough or unknown.
    low = total is not None and total < CONFIG['minimum']
    outcome = 'rejected' if failed else 'below minimum' if low else 'review' if unproven else 'qualified'
    return dict(outcome=outcome, score=total, reasons=reasons, problems=failed + unproven, notes=notes, stated=quote if not refusal else '')


def same_company(a, b):
    """The posting names the company of the H-1B record. Legal suffixes and Siemens company codes do not matter."""
    bare = lambda s: re.sub(r'^\d{3,5}[a-z]?\s+|\b(inc|llc|ltd|corp(oration)?|co(mpany)?|lp|na|the)\b|[^a-z0-9]', '', (s or '').lower())
    return bool(a) and bare(a) == bare(b)


def sponsorship(job, stated=''):
    """Filing history of the original employer. It shows what was done, never what a posting offers."""
    x = SPONSORS[job['i']]
    relation = job['relation'] or ''
    own = relation.startswith('Original') or not relation and (not job['entity'] or same_company(job['entity'], x['legal']))
    history = f"{x['legal']}: {x['certified']} certified H-1B labor applications on record, last filed {x['last']}. Main occupations: {'; '.join(x['occupations'].split('; ')[:3])}."
    who = '' if own else relation.rstrip('.') + '. Ask who the legal employer is. The record belongs to ' if not job['entity'] else f"This posting names {job['entity']}" + (f' ({relation.rstrip(".")})' if relation else ', which was not matched to that record') + '. Ask who the legal employer is. The record belongs to '
    said = f'Posting: "{short(stated)}" ' if stated else 'The posting says nothing about sponsorship. '
    return said + who + history + ' Past filings do not promise sponsorship.'


# ---------------------------------------------------------------- run


words = lambda s: ' ' + ' '.join(re.findall(r'[^\W_]+', s.lower())) + ' '
LISTS = {k: [words(x) for x in CONFIG[k]] for k in ('titles', 'not_titles', 'unrelated', 'licensed')}
# Names of one or two letters, such as R or C++, say nothing in a title.
LISTS['related'] = [w for x in (*CONFIG['related'], *CONFIG['skills'], *CONFIG['duties']) if len(w := words(x)) > 4]


def listed(title, name):
    t = words(title)
    return any(x in t for x in LISTS[name])


def wanted(title):
    """Title on the list in matching.json. The same rule decides in boards.rs what is read first."""
    return listed(title, 'titles') and not listed(title, 'not_titles')


def relevant(title):
    """False only for a clearly unrelated occupation. An unknown title stays, and so does one that names a listed
    title, skill, duty or kind of office work. A licensed profession is always out, because the licence is mandatory.
    boards.rs applies the same rule before it reads a description."""
    return not listed(title, 'licensed') and (wanted(title) or listed(title, 'related') or not listed(title, 'unrelated'))


def run(d, resume):
    """Evaluate every listed US job with a description and a relevant title once per text, resume and rule set."""
    rules = hashlib.sha256(repr(resume.lines).encode() + b''.join(Path(p).read_bytes() for p in ('match.py', 'fields.py', 'matching.json', 'sponsors.json'))).hexdigest()[:16]
    with d:
        d.execute('create table if not exists matches(i INTEGER,pid TEXT,version TEXT,outcome TEXT,score INTEGER,result TEXT,PRIMARY KEY(i,pid))')
        for table in DELIVERED.values():
            d.execute(f'create table if not exists {table}(i INTEGER,pid TEXT,group_id TEXT,title TEXT,score INTEGER,at TEXT,PRIMARY KEY(i,pid))')
        d.create_function('relevant', 1, relevant)
        # A delivered job keeps its result, because its file may be written again on the same day.
        d.execute('''delete from matches where exists (select 1 from jobs j where j.i=matches.i and j.pid=matches.pid and not relevant(j.title))
            and not exists (select 1 from recommended t where t.i=matches.i and t.pid=matches.pid)
            and not exists (select 1 from recommended_undated t where t.i=matches.i and t.pid=matches.pid)''')
        rows = d.execute("""select * from active_us j where description<>'' and relevant(title) and not exists
            (select 1 from matches m where m.i=j.i and m.pid=j.pid and m.version=?||j.digest)""", (rules,)).fetchall()
        for r in rows:
            x = evaluate(resume, r)
            d.execute('insert or replace into matches values(?,?,?,?,?,?)', (r['i'], r['pid'], rules + r['digest'], x['outcome'], x['score'], json.dumps(x, ensure_ascii=False)))
    return len(rows)


# One list for the calendar window and one for everything else that qualifies, each with its own delivery record.
DELIVERED = {True: 'recommended', False: 'recommended_undated'}


def stamp(end):
    """The New York day of the scan. Each list has one file per day."""
    from rules import eastern
    return f'{eastern(end):%Y-%m-%d}'


def shortlist(d, end, inside=True):
    """Everything that the day's file holds already, and qualified jobs that no file delivered yet, best first.
    Inside: published in the calendar window."""
    from history import recent_rows
    window = {(r['i'], r['group_id'], r['title']): r for r in recent_rows(d, end)}
    out, seen = [], set()
    # A delivered job stays in its file even if it closed, moved or failed a check since. A failed check shows in the last column.
    for r in d.execute(f"select j.*,iif(m.outcome='qualified',m.score,t.score) points,m.result from {DELIVERED[inside]} t join jobs j using(i,pid) join matches m using(i,pid) where t.at=?", (stamp(end),)):
        out.append((r['points'], r, json.loads(r['result'])))
    for r in d.execute("select j.*,m.score points,m.result from active_us j join matches m using(i,pid) where m.outcome='qualified' order by m.score desc,j.i,j.pid"):
        key = (r['i'], r['group_id'], r['title'])
        if (key in window) is not inside or key in seen:
            continue
        # A repost of the same requisition and title was delivered too, in whichever of the two files.
        if not any(d.execute(f'select 1 from {table} where i=? and (pid=? or group_id=? and title=?)', (r['i'], r['pid'], r['group_id'], r['title'])).fetchone()
                   for table in DELIVERED.values()):
            seen.add(key)
            out.append((r['points'], r, json.loads(r['result'])))
    return sorted(out, key=lambda x: (-x[0], x[1]['company'], x[1]['title']))


COLUMNS = ['Company or Organization', 'Job Title', 'Job Link', 'Matching Level', 'Sponsorship', 'Location', 'Minimum Qualifications Match']


def level(points):
    return next(name for least, name in ((95, 'Exceptional'), (90, 'Very strong'), (85, 'Strong'), (80, 'Suitable')) if points >= least) + f' ({points})'


def dated(r, end, inside):
    """The note on the job title. The seven columns have no date, and an old posting must not look like a new one."""
    from rules import eastern, window
    day = r['posted_day'] if r['date_class'] in (1, 2, 3) else None
    if day and day < f'{eastern(window(end)[0]):%Y-%m-%d}':
        return f'Posted {day}, before the window'
    return f'Posted {day}' if day and inside else 'No reliable posting date'


def write(path, rows, end, inside=True):
    """One sheet, seven columns. Written beside the target first, so that a failure leaves no half file."""
    import xlsxwriter
    from rules import eastern
    part = str(path) + '.part'
    w = xlsxwriter.Workbook(part, dict(strings_to_urls=False, strings_to_formulas=False))
    t = w.add_worksheet('Shortlist')
    head, body, link = (w.add_format(dict(valign='top', text_wrap=True, font_name='Calibri', font_size=11, **kw)) for kw in
        (dict(bold=True, bg_color='#143049', font_color='white'), {}, dict(font_color='#0060A5', underline=True)))
    t.write_row(0, 0, COLUMNS, head)
    for col, width in enumerate((28, 36, 44, 18, 60, 26, 70)):
        t.set_column(col, col, width)
    for n, (points, r, x) in enumerate(rows, 1):
        minimum = '\n'.join(x['problems'] + x['notes']) or 'All stated minimums met'
        t.write_row(n, 0, [r['entity'] or r['company'], r['title'], '', level(points), sponsorship(r, x['stated']), r['location'] or 'Not stated', minimum], body)
        if url := r['detail'] or r['apply']:
            t.write_url(n, 2, url, link)
        t.write_comment(n, 1, dated(r, end, inside))
        t.set_row(n, min(400, 16 * max(6, 1 + sum(1 + len(s) // 70 for s in minimum.split('\n')))))
    if not rows:
        t.merge_range(1, 0, 1, 6, f"No new job reached {CONFIG['minimum']} points and passed every mandatory check up to {eastern(end):%Y-%m-%d %H:%M} New York time.", body)
    t.freeze_panes(1, 2)
    t.autofilter(0, 0, max(len(rows), 1), 6)
    t.set_landscape()
    t.fit_to_pages(1, 0)
    w.close()
    os.replace(part, path)


def deliver(d, path, end, inside=True):
    """A job counts as delivered only once it stands in a finished file."""
    rows, table, at = shortlist(d, end, inside), DELIVERED[inside], stamp(end)
    write(path, rows, end, inside)
    with d:
        # The day's file was replaced, and so are its entries.
        d.execute(f'delete from {table} where at=?', (at,))
        for points, r, _ in rows:
            d.execute(f'insert or ignore into {table} values(?,?,?,?,?,?)', (r['i'], r['pid'], r['group_id'], r['title'], points, at))
    return rows


if __name__ == '__main__':
    from history import db, latest
    from legacy import clock
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    d = db()
    end = clock(sys.argv[3]) if len(sys.argv) > 3 else latest(d)
    if not end:
        raise SystemExit('no board scan yet')
    resume = Resume(Path(sys.argv[1]).read_text(encoding='utf-8-sig'), date.today())
    print('Evaluated', run(d, resume), 'new or changed jobs')
    every, aside = d.execute('select count(*),sum(not relevant(title)) from active_us').fetchone()
    print('Set aside', aside or 0, 'of', every, 'US jobs with a clearly unrelated title')
    for inside, name in ((True, 'Shortlist'), (False, 'Qualified_outside_window')):
        path = Path(sys.argv[2]) / f'{name}_{stamp(end)}.xlsx'
        try:
            print(len(deliver(d, path, end, inside)), 'jobs in', path)
        except PermissionError:
            raise SystemExit(f'Cannot write {path}. Close it in Excel and run match again. None of its new jobs counts as delivered.')
