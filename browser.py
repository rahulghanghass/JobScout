"""Permitted detail probe plus bounded board discovery (Workday, Oracle, iCIMS). No sign-ins."""
import hashlib, json, re, sys, time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from history import browser_job, cfg, compact, now, valid_candidate_url

AGENT = "PilotJobScout/0.1"
DISCOVERY_PLATFORMS = {"Workday", "Oracle Recruiting Cloud", "iCIMS"}
_ROBOTS_CACHE = {}


class _SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname != urlsplit(req.full_url).hostname:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def parse_robots_txt(text, agent="pilotjobscout"):
    groups = []
    cur_agents = []
    cur_rules = []
    cur_delay = 0.0
    in_rules = False
    for raw in (text or "").lstrip("\ufeff").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        k, v = [x.strip() for x in line.split(":", 1)]
        kl = k.lower()
        if kl == "user-agent":
            if in_rules:
                groups.append((cur_agents, cur_rules, cur_delay))
                cur_agents, cur_rules, cur_delay, in_rules = [], [], 0.0, False
            cur_agents.append(v.lower())
        elif kl in ("allow", "disallow") and cur_agents:
            in_rules = True
            if v:
                cur_rules.append((kl == "allow", v))
        elif kl == "crawl-delay" and cur_agents:
            in_rules = True
            try:
                cur_delay = max(cur_delay, float(v))
            except ValueError:
                pass
    if cur_agents:
        groups.append((cur_agents, cur_rules, cur_delay))

    ag = agent.lower()
    specific = [(r, d) for a, r, d in groups if any(x != "*" and x in ag for x in a)]
    chosen = specific if specific else [(r, d) for a, r, d in groups if "*" in a]
    rules = [rule for r, _ in chosen for rule in r]
    delay = max((d for _, d in chosen), default=0.0)
    return {"rules": rules, "crawl_delay": delay}


def _rule_matches(pattern, path_q):
    anchored = pattern.endswith("$")
    core = pattern[:-1] if anchored else pattern
    expr = ".*".join(re.escape(part) for part in core.split("*"))
    if anchored:
        expr += "$"
    return re.match(expr, path_q) is not None


def robots_allowed(policy, url):
    sp = urlsplit(url)
    path_q = (sp.path or "/") + (f"?{sp.query}" if sp.query else "")
    best = None
    for allow, pat in policy.get("rules", []):
        if _rule_matches(pat, path_q):
            rank = (len(pat), 1 if allow else 0)
            if best is None or rank > best[0]:
                best = (rank, allow)
    return True if best is None else best[1]


def fetch_robots_policy(url):
    sp = urlsplit(url)
    origin = f"{sp.scheme}://{sp.netloc}"
    if origin in _ROBOTS_CACHE:
        return _ROBOTS_CACHE[origin]
    req = Request(f"{origin}/robots.txt", headers={"User-Agent": AGENT})
    try:
        with build_opener(_SameOriginRedirect).open(req, timeout=15) as r:
            status = r.status
            body = r.read(65536).decode("utf-8", "replace")
    except HTTPError as ex:
        if ex.code in (404, 410):
            pol = {"rules": [], "crawl_delay": 0.0}
            _ROBOTS_CACHE[origin] = pol
            return pol
        raise ValueError(f"robots.txt HTTP {ex.code} refusal on {origin}") from ex
    except (URLError, TimeoutError, OSError) as ex:
        raise ValueError(f"robots.txt unreachable on {origin}: {ex}") from ex
    if status == 202 or status != 200:
        raise ValueError(f"robots.txt status {status} challenge/refusal on {origin}")
    pol = parse_robots_txt(body)
    _ROBOTS_CACHE[origin] = pol
    return pol


def canonicalize_job_url(platform, url):
    sp = urlsplit(url.strip())
    query = sp.query
    if platform == "iCIMS" and sp.hostname and sp.hostname.endswith(".icims.com"):
        kept = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k != "in_iframe"]
        query = urlencode(kept)
    return urlunsplit((sp.scheme, sp.netloc, sp.path, query, ""))


def extract_posting_key(platform, url):
    path = urlsplit(url).path.rstrip("/")
    if platform == "Workday":
        m = re.search(r"_([A-Za-z0-9-]+)$", path)
        return m.group(1) if m else path.rsplit("/", 1)[-1]
    if platform == "Oracle Recruiting Cloud":
        m = re.search(r"/(?:job|jobs/preview)/([A-Za-z0-9_-]+)", path)
        return m.group(1) if m else path.rsplit("/", 1)[-1]
    if platform == "iCIMS":
        m = re.search(r"/jobs/(\d+)(?:/|$)", path)
        return m.group(1) if m else path.rsplit("/", 1)[-1]
    return path.rsplit("/", 1)[-1]


def filter_board_links(c, raw_urls):
    out = []
    seen = set()
    for raw in raw_urls:
        if not raw or not isinstance(raw, str):
            continue
        u = canonicalize_job_url(c["platform"], raw)
        if not valid_candidate_url(c, u):
            continue
        key = extract_posting_key(c["platform"], u)
        if not key or key in seen or u in seen:
            continue
        seen.add(key)
        seen.add(u)
        out.append(u)
    return out


def parse_declared_total(platform, text):
    clean = " ".join((text or "").split())
    if platform == "iCIMS":
        # iCIMS tables print numeric job IDs next to column labels; require an explicit range/found banner.
        patterns = [
            r"(?:showing|results?|displaying)\s+\d[\d,]*\s*(?:[-–]|to)\s*\d[\d,]*\s+of\s+(\d[\d,]*)\b",
            r"\b(\d[\d,]*)\s+(?:open\s+)?jobs?\s+found\b",
        ]
    elif platform == "Workday":
        patterns = [
            r"\b(\d[\d,]*)\s+jobs?(?:\s+found)?\b",
            r"(?:showing|results?|displaying)\s+\d[\d,]*\s*(?:[-–]|to)\s*\d[\d,]*\s+of\s+(\d[\d,]*)\b",
        ]
    else:
        patterns = [
            r"(?:showing|results?|displaying)\s+\d[\d,]*\s*(?:[-–]|to)\s*\d[\d,]*\s+of\s+(\d[\d,]*)\b",
            r"\b(\d[\d,]*)\s+jobs?\s+found\b",
            r"\b(\d[\d,]*)\s+open\s+jobs?\b",
            r"\b(\d[\d,]*)\s+jobs?\b",
        ]
    for pat in patterns:
        m = re.search(pat, clean, re.I)
        if m:
            val = int(m.group(1).replace(",", ""))
            if val > 0:
                return val
    return None


def page_signature(platform, urls):
    pairs = sorted((extract_posting_key(platform, u), u) for u in urls)
    return hashlib.sha256(json.dumps(pairs).encode("utf-8")).hexdigest()


def classify_discovery_status(declared_total, key_count):
    if key_count <= 0:
        return "empty_board_rejected"
    if declared_total is not None and key_count == declared_total:
        return "complete_board_count_matched"
    return "partial_board_sample"


def affiliation_check(c, text):
    comp_text = compact(text or "")
    return {
        "pilot_employer": c["name"],
        "configured_company": c["company"],
        "pilot_name_in_text": bool(compact(c["name"]) and compact(c["name"]) in comp_text),
        "configured_company_in_text": bool(compact(c["company"]) and compact(c["company"]) in comp_text),
        "group_review_locked": bool(c["review"]),
    }


def install_robots_guard(page, origin, policy):
    host = urlsplit(origin).hostname

    def _guard(route):
        u = route.request.url
        if urlsplit(u).hostname == host and not robots_allowed(policy, u):
            route.abort("blockedbyclient")
        else:
            route.continue_()

    page.route("**/*", _guard)


def permitted(page, url, policy):
    if not robots_allowed(policy, url):
        raise ValueError(f"disallowed by robots.txt: {url}")
    response = page.goto(url, wait_until="domcontentloaded", timeout=40000)
    if (
        not response
        or response.status != 200
        or urlsplit(page.url).hostname != urlsplit(url).hostname
        or not robots_allowed(policy, page.url)
    ):
        raise ValueError("navigation refused, redirected or unavailable")
    body_text = page.locator("body").inner_text()
    if re.search(
        r"captcha|verify you are human|access denied|attention required! \| cloudflare|enable javascript and cookies to continue",
        body_text,
        re.I,
    ):
        raise ValueError("access check")


def _wait_body_text(page, frame, min_len=80, timeout_s=12.0):
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            txt = frame.locator("body").inner_text(timeout=2000)
            if len(" ".join(txt.split())) >= min_len:
                return txt
        except Exception:
            pass
        page.wait_for_timeout(300)
    return ""


def resolve_ready_frame(page, c):
    host = urlsplit(page.url).hostname or ""
    if c["platform"] == "iCIMS" and host.endswith(".icims.com"):
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            try:
                target = next(
                    (
                        f
                        for f in page.frames
                        if f != page.main_frame
                        and ("in_iframe=1" in (f.url or "") or "icims.com/jobs" in (f.url or ""))
                    ),
                    None,
                )
                if target:
                    target.wait_for_load_state("domcontentloaded", timeout=8000)
                    if _wait_body_text(page, target, min_len=80, timeout_s=6.0):
                        return target
            except Exception:
                # Frame may detach and re-attach across iCIMS's initial JS redirect.
                pass
            page.wait_for_timeout(300)
    _wait_body_text(page, page.main_frame, min_len=1, timeout_s=15.0)
    return page.main_frame


def _collect_frame_links(frame, selector):
    return frame.locator(selector).evaluate_all("els => els.map(e => e.href)")


def discover_board(page, c, policy, delay):
    plat = c["platform"]
    permitted(page, c["board"], policy)
    frame = resolve_ready_frame(page, c)
    if plat == "Workday":
        sel = 'a[href*="/job/"]'
    elif plat == "Oracle Recruiting Cloud":
        sel = 'a[href*="/job/"], a[href*="/jobs/preview/"]'
    else:
        sel = 'a[href*="/jobs/"]'
    frame.locator(sel).first.wait_for(state="attached", timeout=25000)
    # Allow client-rendered cards on the first page to settle cleanly.
    page.wait_for_timeout(1000)
    board_text = frame.locator("body").inner_text()
    declared_total = parse_declared_total(plat, board_text)
    urls1 = filter_board_links(c, _collect_frame_links(frame, sel))
    if not urls1:
        raise ValueError("no valid job links discovered on board page 1")
    pages = [urls1]
    signatures = [page_signature(plat, urls1)]
    seen_keys = {extract_posting_key(plat, u) for u in urls1}
    seen_urls = set(urls1)

    need_more = declared_total is None or len(seen_keys) < declared_total
    if need_more:
        urls2 = []
        if plat == "Workday":
            b = page.get_by_role("button", name="page 2", exact=True)
            if b.count():
                page.wait_for_timeout(int(delay * 1000))
                raw_first = page.locator(sel).first.evaluate("a => a.href")
                try:
                    b.first.scroll_into_view_if_needed(timeout=3000)
                    b.first.click(timeout=5000)
                    end_p2 = time.monotonic() + 15.0
                    while time.monotonic() < end_p2:
                        cur_first = page.locator(sel).first.evaluate("a => a.href")
                        if cur_first and cur_first != raw_first:
                            page.wait_for_timeout(800)
                            urls2 = filter_board_links(c, _collect_frame_links(page.main_frame, sel))
                            break
                        page.wait_for_timeout(400)
                except Exception:
                    urls2 = []
        elif plat == "Oracle Recruiting Cloud":
            more = page.locator(
                'button:has-text("Show More"), button[aria-label*="Show More"], button:has-text("Load More")'
            )
            page.wait_for_timeout(int(delay * 1000))
            prev_n = len(urls1)
            if more.count() and more.first.is_visible():
                more.first.click()
            else:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            try:
                end_p2 = time.monotonic() + 8.0
                while time.monotonic() < end_p2:
                    if page.locator(sel).count() > prev_n:
                        page.wait_for_timeout(600)
                        all_now = filter_board_links(c, _collect_frame_links(page.main_frame, sel))
                        urls2 = [u for u in all_now if u not in seen_urls and extract_posting_key(plat, u) not in seen_keys]
                        break
                    page.wait_for_timeout(400)
            except Exception:
                urls2 = []
        elif plat == "iCIMS":
            host = urlsplit(c["board"]).hostname or ""
            if host.endswith(".icims.com"):
                p2_hrefs = frame.locator('a[href*="pr=1"]').evaluate_all("els => els.map(e => e.href)")
                p2_url = next((u for u in p2_hrefs if u and robots_allowed(policy, u)), None)
                if p2_url:
                    page.wait_for_timeout(int(delay * 1000))
                    permitted(page, p2_url, policy)
                    frame2 = resolve_ready_frame(page, c)
                    frame2.locator(sel).first.wait_for(state="attached", timeout=20000)
                    urls2 = filter_board_links(c, _collect_frame_links(frame2, sel))
            else:
                nxt = page.locator(
                    'a[aria-label*="Page 2"], button[aria-label*="Page 2"], a[aria-label*="Next" i], button[aria-label*="Next" i]'
                )
                if nxt.count() and nxt.first.is_visible():
                    href = nxt.first.get_attribute("href")
                    target_ok = True
                    if href:
                        full_next = urljoin(page.url, href)
                        target_ok = (
                            urlsplit(full_next).hostname == host and robots_allowed(policy, full_next)
                        )
                    if target_ok:
                        page.wait_for_timeout(int(delay * 1000))
                        raw_first = page.locator(sel).first.evaluate("a => a.href")
                        nxt.first.click()
                        try:
                            end_p2 = time.monotonic() + 12.0
                            while time.monotonic() < end_p2:
                                cur_first = page.locator(sel).first.evaluate("a => a.href")
                                if cur_first and cur_first != raw_first:
                                    page.wait_for_timeout(800)
                                    urls2 = filter_board_links(c, _collect_frame_links(page.main_frame, sel))
                                    break
                                page.wait_for_timeout(400)
                        except Exception:
                            urls2 = []

        if urls2:
            sig2 = page_signature(plat, urls2)
            keys2 = {extract_posting_key(plat, u) for u in urls2}
            if sig2 in signatures:
                raise ValueError("repeated page signature")
            if (seen_keys & keys2) or (seen_urls & set(urls2)):
                raise ValueError("pagination overlap")
            pages.append(urls2)
            signatures.append(sig2)
            seen_keys |= keys2
            seen_urls |= set(urls2)

    all_keys = [extract_posting_key(plat, u) for pg in pages for u in pg]
    discovery = {
        "platform": plat,
        "board_url": c["board"],
        "declared_total": declared_total,
        "pages_visited": len(pages),
        "posting_keys": all_keys,
        "page_signatures": signatures,
        "source_status": classify_discovery_status(declared_total, len(all_keys)),
    }
    return pages, discovery


def probe(page, c, policy):
    permitted(page, c["sample"], policy)
    frame = resolve_ready_frame(page, c)
    # Poll visible body text in Playwright's isolated world (avoids CSP unsafe-eval and hidden nav matches).
    kw = re.compile(
        r"responsibilities|qualifications|description|experience|requirements|summary|duties|overview",
        re.I,
    )
    title_comp = compact(c["title"])
    end = time.monotonic() + 18.0
    raw_text = ""
    while time.monotonic() < end:
        try:
            raw_text = frame.locator("body").inner_text(timeout=3000)
            norm = " ".join(raw_text.split())
            if len(norm) >= 850 and title_comp in compact(norm) and kw.search(norm):
                break
        except Exception:
            pass
        page.wait_for_timeout(400)
    headings = frame.locator("h1, h2").evaluate_all(
        "els => els.map(e => (e.innerText || '').trim()).filter(Boolean).slice(0, 3)"
    )
    links = frame.locator("a[href]").evaluate_all(
        """a => a.filter(x => /apply/i.test((x.innerText || '').trim())).map(x => [x.innerText.trim(), x.href])"""
    )
    s = dict(
        i=c["i"],
        url=page.url,
        time=now(),
        text=raw_text,
        links=links,
        extracted={
            "headings": headings,
            "frame_url": frame.url,
            "text_sha256": hashlib.sha256(raw_text.encode("utf-8")).hexdigest(),
            "apply_link_count": len(links),
            "affiliation": affiliation_check(c, raw_text),
        },
    )
    browser_job(s)
    return s


def run_browser(employer_id):
    c = cfg[int(employer_id)]
    if c["feed"]:
        raise ValueError("use public feed")
    # Check robots.txt permission on all routes BEFORE launching Chromium.
    sample_pol = fetch_robots_policy(c["sample"])
    if not robots_allowed(sample_pol, c["sample"]):
        raise ValueError(f"employer {c['i']}: sample URL disallowed by robots.txt")
    board_pol = sample_pol
    if c["platform"] in DISCOVERY_PLATFORMS and c.get("board"):
        board_pol = fetch_robots_policy(c["board"])
        if not robots_allowed(board_pol, c["board"]):
            raise ValueError(f"employer {c['i']}: board URL disallowed by robots.txt")
    delay = max(3.0, float(c["seconds"]), sample_pol["crawl_delay"], board_pol["crawl_delay"])

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            page = b.new_page()
            sp = urlsplit(c["sample"])
            install_robots_guard(page, f"{sp.scheme}://{sp.netloc}", sample_pol)
            if c.get("board"):
                bp = urlsplit(c["board"])
                if bp.netloc != sp.netloc:
                    install_robots_guard(page, f"{bp.scheme}://{bp.netloc}", board_pol)
            pages = []
            discovery = {
                "platform": c["platform"],
                "board_url": c.get("board"),
                "declared_total": None,
                "pages_visited": 0,
                "posting_keys": [],
                "page_signatures": [],
                "source_status": "detail_only",
            }
            if c["platform"] in DISCOVERY_PLATFORMS and c.get("board"):
                pages, discovery = discover_board(page, c, board_pol, delay)
                page.wait_for_timeout(int(delay * 1000))
            s = probe(page, c, sample_pol)
            s["pages"] = pages
            s["discovery"] = discovery
            return s
        finally:
            b.close()


if __name__ == "__main__":
    print(json.dumps(run_browser(int(sys.argv[1]))))
