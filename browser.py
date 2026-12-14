"""Permitted detail probe of one known job page. No sign-ins. Whole boards are read by src/boards.rs."""
import hashlib, json, re, sys, time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from history import browser_job, cfg, compact, now

AGENT = "PilotJobScout/0.1"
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
    specific = [(r, d) for a, r, d in groups if ag in a]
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
            body = r.read(512000).decode("utf-8", "replace")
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
    # Check robots.txt before launching Chromium.
    policy = fetch_robots_policy(c["sample"])
    if not robots_allowed(policy, c["sample"]):
        raise ValueError(f"employer {c['i']}: sample URL disallowed by robots.txt")

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(chromium_sandbox=True)
        try:
            page = b.new_page()
            install_robots_guard(page, c["sample"], policy)
            return probe(page, c, policy)
        finally:
            b.close()


if __name__ == "__main__":
    print(json.dumps(run_browser(int(sys.argv[1]))))
