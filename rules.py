"""Evidence rules for publication dates, US locations and hiring entities. No database, no network."""
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from legacy import clock

NY = ZoneInfo('America/New_York')

# ---------------------------------------------------------------- publication dates

CLASSES = {
    1: 'Verified original publication timestamp',
    2: 'Verified publication date',
    3: 'Employer-reported relative publication date',
    4: 'Verified repost or republication',
    5: 'Newly observed vacancy without publication-date evidence',
    6: 'Updated existing vacancy',
    7: 'Unknown publication date',
}
ORIGINAL, START, REFRESHED = 'original publication', 'current posting start', 'portal refresh date'
# What each source field was found to mean. audit/PLATFORM_COVERAGE.md holds the observations.
FIELDS = {
    'greenhouse.first_published': ORIGINAL,
    'oracle.ExternalPostedStartDate': START, 'oracle.PostedDate': START,
    'workday.startDate': START, 'workday.postedOn': START,
    'icims.datePosted': START, 'jibe.posted_date': START, 'taleo.PostingDate': START,
    'bamboohr.datePosted': START, 'phenom.postedDate': START,
    'pageup.datePosted': START, 'avature.DatePosted': START, 'trakstar.datePosted': START,
    'cityofhope.datePosted': START,
    # Every job on these boards carries a date from the last month, however old the job is.
    'successfactors.datePosted': REFRESHED,
}


def eastern(t):
    return t.astimezone(NY)


def window(end):
    """Midnight New York time at the start of the previous calendar day, to the search time."""
    first = datetime.combine(eastern(end).date() - timedelta(days=1), time(), NY)
    # UTC, because Python compares two times in one zone by wall clock and ignores daylight saving.
    return first.astimezone(timezone.utc), end.astimezone(timezone.utc)


def read_date(raw, seen):
    """(precision, New York day, exact time or None). Precision 0 is a clock, 1 a day,
    2 a relative label, 3 a label such as "30+ days ago" that only gives the latest possible day."""
    raw = (raw or '').strip()
    label = re.fullmatch(r'(?:posted\s+)?(?:(today|just posted)|(yesterday)|(\d+)(\+?) days? ago)', raw, re.I)
    if label:
        days = 0 if label[1] else 1 if label[2] else int(label[3])
        return 3 if label[4] else 2, eastern(seen).date() - timedelta(days=days), None
    t = clock(raw)
    if t:
        # Midnight, in UTC or New York, is how portals write a plain date.
        if re.search(r'T00:00(:00(\.0+)?)?(Z|[+-]00:?00)$', raw):
            return 1, date.fromisoformat(raw[:10]), None
        if eastern(t).time() == time():
            return 1, eastern(t).date(), None
        return 0, eastern(t).date(), t
    for form in ('%Y-%m-%d', '%b %d, %Y', '%B %d, %Y', '%d-%b-%Y'):
        try:
            return 1, datetime.strptime(raw, form).date(), None
        except ValueError:
            pass
    return None


def publication(dates, seen, first_seen=None, event='', prior_class=None):
    """Classify the raw [field, value] pairs of one posting as observed at `seen`."""
    fallback = 5 if event == 'new' or prior_class == 5 else 6 if event == 'modified' else 7
    out = dict(date_class=fallback, posted_day=None, posted_clock=None, basis='', confidence='none', date_note='')
    found, notes = [], []
    for field, raw in dates or []:
        basis, got = FIELDS.get(field), read_date(raw, seen)
        if basis == REFRESHED:
            notes.append(f'{field} is a {REFRESHED}')
        elif basis and got:
            found.append((*got, basis, field))
        elif raw:
            notes.append(f'{field} not understood')
    if found:
        # An explicit time beats a date, and a date beats a relative label.
        rank, day, at, basis, field = min(found, key=lambda x: x[0])
        # One day of slack covers portals that count days in another time zone.
        if any((day - other[1]).days > 1 or other[0] < 3 and (other[1] - day).days > 1 for other in found):
            notes.append('contradictory dates: ' + ', '.join(f'{x[4]}={x[1]}' for x in found))
            out.update(date_class=7)
        elif (at > seen) if at else (day > eastern(seen).date()):
            notes.append(f'{field} is in the future')
            out.update(date_class=7)
        else:
            out.update(date_class=1 if basis == ORIGINAL and at else 3 if rank > 1 else 2,
                posted_day=day.isoformat() if rank < 3 else None, posted_clock=at.isoformat() if at else None, basis=basis,
                confidence='high' if at or len(found) > 1 else 'medium')
            # Seen on the board before the date it now claims: it was published again.
            if rank < 3 and first_seen and ((at > first_seen) if at else (day - eastern(first_seen).date()).days > 1):
                notes.append(f'already on the board on {eastern(first_seen).date()}')
                out.update(date_class=4)
    if event == 'returned':
        notes.append('returned after removal')
        out.update(date_class=4)
    out['date_note'] = '; '.join(notes)
    return out


def recent(row, end):
    """Published inside the calendar window, on evidence that nothing contradicts."""
    if row['date_class'] not in (1, 2, 3) or not row['posted_day']:
        return False
    first, last = window(end)
    if row['posted_clock']:
        return first <= clock(row['posted_clock']) <= last
    return eastern(first).date() <= date.fromisoformat(row['posted_day']) <= eastern(last).date()


# ---------------------------------------------------------------- locations

# Bare state codes are no evidence: IN, DE, CA and PR are also country or province codes.
US = re.compile(r'\b(?:[Uu]nited [Ss]tates|U\.S\.(?:A\.)?|USA)(?!\w)|(?:^|[,(/–-]\s*)US(?=\s*(?:[,)/–-]|$))')
# Georgia is left out because it is also a country.
STATE = re.compile(r',\s*(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Hawaii|Idaho|'
    r'Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|'
    r'Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|'
    r'Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|'
    r'Wisconsin|Wyoming)\s*(?:,|$)')
ABROAD = re.compile(r'\b(?:Argentina|Australia|Austria|Belgium|Brazil|Bulgaria|Cambodia|Canada|Chile|China|Colombia|Costa Rica|'
    r'Czech Republic|Czechia|Denmark|Egypt|England|Finland|France|Germany|Greece|Hong Kong|Hungary|India|Indonesia|Ireland|Israel|'
    r'Italy|Japan|Malaysia|(?<!New )Mexico|Morocco|Netherlands|New Zealand|Norway|Pakistan|Peru|Philippines|Poland|Portugal|Romania|'
    r'Saudi Arabia|Scotland|Singapore|Slovakia|South Africa|South Korea|Spain|Sweden|Switzerland|Taiwan|Thailand|Turkey|Ukraine|'
    r'United Arab Emirates|United Kingdom|Vietnam|Wales)\b')


def geography(location, stated, places=()):
    """('US' | 'US + international' | 'International' | 'Unknown', evidence).
    `stated` is the portal's own country field: True, False or None when it has none.
    `places` are this employer's verified rows from locations.json."""
    us, abroad = [], []
    for part in filter(None, (p.strip() for p in (location or '').split(';'))):
        known = next((p for p in places if (part.startswith(p['name'][:-1]) if p['name'].endswith('*') else part == p['name'])), None)
        if known:
            (us if known['country'] == 'US' else abroad).append(f"{known['name']} = {known['place']}, {known['evidence']}")
        elif US.search(part) or STATE.search(part) and not ABROAD.search(part):
            us.append('location text')
        elif ABROAD.search(part):
            abroad.append('location text')
    if stated:
        us.insert(0, 'portal country field')
    elif stated is False and not us:
        abroad.insert(0, 'portal country field')
    kind = 'US + international' if us and abroad else 'US' if us else 'International' if abroad else 'Unknown'
    return kind, '; '.join(dict.fromkeys(us or abroad))


# ---------------------------------------------------------------- hiring entity

def hiring(c, entity):
    """(relation to the original H-1B employer, reason to hold the posting)."""
    # Siemens puts its company code first: "469g Siemens Healthcare Diagnostics Inc."
    bare = lambda s: re.sub(r'^\d{3}[a-z]\s+|[^a-z0-9]', '', s.lower())
    known = {bare(k): v for k, v in c.get('entities', {}).items()}
    relation = known.get(bare(entity or ''))
    if relation:
        return relation, ''
    if not c['review']:
        return '', ''
    return '', c['review'] if not known else f"{c['review']}. Hiring entity: {entity or 'not read yet'}"
