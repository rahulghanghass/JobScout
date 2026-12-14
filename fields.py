"""Derived fields for later resume matching. Every value is a verbatim line or sentence of the stored
description, so an absent field means "not stated" and never "not required". The description itself is not changed."""
import json, re, sys
from pathlib import Path

# Raise this when a rule below changes, so that stored rows are derived again.
RULES = 'v5'
FIELDS = ('responsibilities', 'mandatory_qualifications', 'preferred_qualifications', 'education', 'experience',
    'technical_skills', 'industry_experience', 'citizenship', 'clearance', 'work_authorization', 'sponsorship')

# Headings are compared without punctuation. The first match wins, and '' ends a section.
HEADINGS = [(name, re.compile(rx, re.I)) for name, rx in [
    ('preferred_qualifications', r'(preferred|desired|nice to have|bonus|pluses)\b.*|what we would like you to have|(education|experience)[/ a-z]{0,20} preferred|.*\b(preferred|desired) (qualifications?|skills|experience|education).*'),
    ('mandatory_qualifications', r'((minimum|required|basic|mandatory|key|job|essential) )*(qualifications?|requirements|prerequisites|skills)( (and|&) (requirements|experience|skills|qualifications))?|'
        r'(minimum|required|basic|mandatory) .{0,50}\b(qualifications?|requirements?|skills|experience|education|abilities|criteria)( required)?|you (should|must) have|what (you will|you.ll|you) (need|bring)|what we.re looking for|who you are|your expertise|we are looking for( candidates with)?|'
        r'knowledge,? skills,?( and| &)? abilities.*|(skills|knowledge) (and|&) (abilities|competency)|(position|employment) qualifications|requirements/qualifications|'
        r'qualifications, experience,? and skills|skills/experience requirements|education,? (certification )?& (requirements|experience)|(experience|education)(/training)? required|work experience|'
        r'(the )?(qualifications|skills|experience|knowledge|requirements)\b.{0,30}\b(we.re|we are|you|needed)\b.{0,40}|your qualifications should include|what we require|'
        r'what (you.ll|you will|you) (bring|need)\b.*|what .{0,30}\byou (need|should have|should know)|to be considered for this role, you must have.*|(education|experience)( (and|&|or) (education|experience))?( requirements?)?'),
    ('responsibilities', r'((key|primary|essential|principal|main|core|major|job|position) )*(responsibilities|duties|functions)( (and|&) (responsibilities|duties))?( include)?|'
        r'job responsibility|(general|daily|what your) .{0,20}responsibilities( will be)?|(ada )?essential (job )?(functions|statements)|the work itself|what you drive at .*|what you.ll be doing|you are responsible for|'
        r'(you will|you.ll|what you will do|what you.ll do|scope of duties|position duties include|in this role.{0,20}|day to day)'),
    ('', r'what we (can|have to) offer|what we bring.*|how you.ll work|how we.ll have your back|this position offers|.{0,40}\bbenefits? (package|plans?|include|program)\b.*|(about|why|what we offer|what.s in it|what.s in there|you will get|benefits?|compensation|pay|salary|conditions of employment|physical|working conditions|work environment|how to apply|'
        r'equal|commitment to|additional|our |the opportunity|overview|location|schedule|perks|special instructions|background|privacy|position summary|job summary|job description|description|summary|'
        r'other details|how we work|education benefits|department|worker sub|job family|application)\b.*'),
]]
DEGREE = r"\b(high school diploma|GED|associate.?s? degree|bachelor.?s?|master.?s? degree|master.?s in|master of|MBA|Ph\.?D|doctora(te|l)|juris doctor|degree in|[BM]S in|[BM]A/[BM]S|college degree)\b"
PATTERNS = {name: re.compile(rx, re.I) for name, rx in {
    'education': DEGREE,
    'experience': r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\+?( ?(-|–|to) ?\d+)?\+? (or more )?(years?|yrs?)\b.{0,60}\b(experience|background|practice|work)|\bexperience\b.{0,40}\b\d+\+? (years?|yrs?)\b",
    'industry_experience': r'\bexperience (in|within|with|across|from)\b[^.]{0,60}\b(industry|industries|sector)\b|\b(industry|sector) experience\b',
    'citizenship': r'\bcitizens?\b(?!.{0,20}\bservice)|\bcitizenship (is|requirement|required|status is)|\bU\.?S\.? persons?\b',
    'clearance': r'\b(security|secret|government|public trust) clearance\b|\btop secret\b|\bTS/SCI\b',
    'work_authorization': r'\b(authori[sz]ed|authori[sz]ation|eligib\w+|legal right|legally (able|permitted)) to (lawfully |legally )?work (in|within|for|lawfully|legally)\b|\bwork authori[sz]ation\b|\bemployment eligibility\b|\bemployment authori[sz]ation\b',
    'sponsorship': r'\b(visa|immigration|work authori[sz]ation|employment)\b.{0,60}\bsponsor|\bsponsor\w*\b.{0,60}\b(visas?|immigration|H-?1B|work authori[sz]ation|employment authori[sz]ation)|\bH-?1B\b',
}.items()}
# Equal opportunity text lists citizenship and similar words as protected traits, not as requirements.
EQUAL = re.compile(r'\b(discriminat\w+|equal (employment )?opportunit\w+|protected (veteran|class|characteristic|status)|without regard|regardless of|sexual orientation|national origin)\b', re.I)
# "Minimum of 5 years of experience", "SQL is a plus" and "Preferred: SQL" are requirements and no headings.
STATEMENT = re.compile(r'\d ?\+|\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b.{0,12}\byears?\b|\b(is|are|would be|as) (an? )?(strong )?(plus|preferred|desired|bonus|nice to have|required)\b', re.I)
# The same word list that match.py scores with.
CONFIG = json.loads(Path('matching.json').read_text(encoding='utf-8'))
SKILLS = re.compile('|'.join(f'(?:{rx})' for rx in CONFIG['skills'].values()), re.I)


def extract(text):
    """{field: [verbatim lines]} for the fields that the description states."""
    found, section = {}, ''

    def add(field, value):
        values = found.setdefault(field, [])
        if value not in values:
            values.append(value)

    for line in (text or '').splitlines():
        line = line.strip()
        bare = line.strip(' :*•-–#\t').replace('’', "'")
        if not bare:
            continue
        head = next((name for name, rx in HEADINGS if len(bare) <= 70 and not bare.endswith('.') and not STATEMENT.search(bare) and not SKILLS.search(bare) and rx.fullmatch(bare)), None)
        if head is not None:
            section = head
            continue
        if section:
            add(section, line)
        for sentence in re.split(r'(?<=[.;!?])\s+(?=[A-Z])', line):
            if EQUAL.search(sentence):
                continue
            for field, rx in PATTERNS.items():
                if rx.search(sentence):
                    add(field, sentence)
            for m in SKILLS.finditer(sentence):
                add('technical_skills', m[0])
    return {k: found[k] for k in FIELDS if k in found}


def update(d):
    """Derive the fields of new and changed descriptions. Returns the number of rows written."""
    with d:
        d.execute('create table if not exists job_fields(i INTEGER,pid TEXT,version TEXT,fields TEXT,PRIMARY KEY(i,pid))')
        rows = d.execute("""select i,pid,digest,description from jobs j where description<>'' and status<>'detail only' and not exists
            (select 1 from job_fields f where f.i=j.i and f.pid=j.pid and f.version=?||j.digest)""", (RULES,)).fetchall()
        for i, pid, digest, text in rows:
            d.execute('insert or replace into job_fields values(?,?,?,?)', (i, pid, RULES + digest, json.dumps(extract(text), ensure_ascii=False)))
    return len(rows)


if __name__ == '__main__':
    from history import db
    if len(sys.argv) > 1:
        raise SystemExit('fields.py takes its database from SCOUT_DB')
    print('Derived fields for', update(db()), 'descriptions')
