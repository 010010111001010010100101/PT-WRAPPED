"""Phan Radio — every Spotify / SoundCloud / Bandcamp / archive.org / phish.in / Relisten
link shared on PT, browsable like Phantube.

Reads data/audio.db (built by pt_webapp/build_audio.py): item ids, titles, and who shared
them, when, and in which thread. No post text. Artwork and players load straight from
each service in the visitor's browser.
"""
import streamlit as st
import streamlit.components.v1 as components
import datetime, html, os, random, sqlite3
from urllib.parse import quote

DB = os.path.join(os.path.dirname(__file__), "..", "data", "audio.db")
PT = "https://www.phantasytour.com/bands/1/threads"
PER_PAGE = 20
COLS = 5
TRENDING_DAYS = 30
SOURCES = {  # key: (label, colour)
    "phishin": ("phish.in", "#ff8a3d"),
    "relisten": ("Relisten", "#7c5cff"),
    "archive": ("Archive.org", "#9aa0a6"),
    "bandcamp": ("Bandcamp", "#1da0c3"),
    "spotify": ("Spotify", "#1db954"),
    "soundcloud": ("SoundCloud", "#ff5500"),
}

st.set_page_config(page_title="Phan Radio", page_icon="📻", layout="wide")

st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&display=swap');
h1 {
    font-family: 'Space Grotesk', 'Segoe UI', sans-serif !important;
    background: linear-gradient(90deg, #ffd166, #ff8a3d, #ff5c8a, #9b8cff, #5ce0c0);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    letter-spacing: -0.5px;
}
.block-container { padding-top: 2.2rem; max-width: 1400px; }
[data-testid="stAppViewContainer"] {
    background:
        radial-gradient(620px at 12% 8%,  rgba(92,224,192,0.12), transparent 65%),
        radial-gradient(540px at 88% 14%, rgba(124,92,255,0.18), transparent 65%),
        radial-gradient(700px at 75% 75%, rgba(255,138,61,0.10), transparent 65%),
        #0f0f14;
    background-attachment: fixed;
}
.acard { background:#14141c; border:1px solid #26262f; border-radius:12px;
         overflow:hidden; margin:6px 0 2px; }
.acard .art { width:100%; aspect-ratio:1/1; display:block; object-fit:cover; }
.acard .tile { width:100%; aspect-ratio:1/1; display:flex; align-items:center;
               justify-content:center; font:700 22px 'Space Grotesk', sans-serif;
               color:#0f0f14; text-align:center; padding:12px; box-sizing:border-box; }
.acard .body { padding:10px 12px; }
.acard .src { font-size:11px; font-weight:700; letter-spacing:.6px; text-transform:uppercase; }
.acard .ctx { color:#e8e6e3; font-size:14px; line-height:1.35; margin-top:2px;
              display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.acard .ctx a { color:#e8e6e3; text-decoration:none; }
.acard .ctx a:hover { color:#9b8cff; }
.acard .art-by { color:#b9b7c4; font-size:12px; white-space:nowrap; overflow:hidden;
                 text-overflow:ellipsis; }
.acard .meta { color:#8a8a96; font-size:12px; margin-top:4px; }
.acard .meta a { color:#b9b7c4; text-decoration:none; }
.acard .meta a:hover { color:#9b8cff; }
.acard .thr { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.acard .cnt { color:#ff8a3d; font-weight:700; }
a.usr { color:#e8e6e3 !important; font-weight:700; text-decoration:none; }
a.usr:hover { color:#9b8cff !important; }
</style>""", unsafe_allow_html=True)


@st.cache_resource
def _rdb():
    return sqlite3.connect(DB, check_same_thread=False)


@st.cache_data
def _rmeta():
    try:
        return dict(_rdb().execute("SELECT key, value FROM meta"))
    except sqlite3.OperationalError:
        return {}


@st.cache_data
def _ryears():
    return [r[0] for r in _rdb().execute(
        "SELECT DISTINCT substr(date, 1, 4) FROM shares ORDER BY 1 DESC")]


@st.cache_data
def _rlatest():
    return _rdb().execute("SELECT MAX(date) FROM shares").fetchone()[0]


def _since(order):
    """Trending looks at the last TRENDING_DAYS of data, whatever the year filter says."""
    if order != "Trending":
        return None
    d = datetime.date.fromisoformat(_rlatest()) - datetime.timedelta(days=TRENDING_DAYS)
    return d.isoformat()


def _where(year, poster, thread, sources, q, since=None):
    clauses, args = [], []
    words = q.split()[:6]
    if words:
        # every word must appear in the title or artist, any order
        clauses.append(" AND ".join(
            ["instr(lower(coalesce(i.title,'') || ' ' || coalesce(i.artist,'')), lower(?)) > 0"]
            * len(words)))
        args += words
    if sources:
        clauses.append(f"i.source IN ({','.join('?' * len(sources))})")
        args += list(sources)
    if since:
        clauses.append("s.date >= ?")
        args.append(since)
    elif year != "All years":
        clauses.append("s.date BETWEEN ? AND ?")
        args += [f"{year}-01-01", f"{year}-12-31"]
    if poster:
        clauses.append("s.username = ? COLLATE NOCASE")
        args.append(poster)
    if thread:
        clauses.append("instr(lower(t.subject), lower(?)) > 0")
        args.append(thread)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", args


FROM = ("FROM shares s JOIN threads t ON t.topic_id = s.topic_id "
        "JOIN items i ON i.item_id = s.item_id")


@st.cache_data(ttl=600)
def _ritems(year, poster, thread, sources, q, order):
    """Matching items as (id, source, url, title, artist, thumb, shares, sharers, first, last)."""
    where, args = _where(year, poster, thread, sources, q, _since(order))
    sort = {"Most shared": "sharers DESC, shares DESC, last DESC",
            "Trending": "sharers DESC, shares DESC, last DESC",
            "Oldest": "first ASC",
            "Newest": "last DESC"}.get(order, "last DESC")
    return _rdb().execute(
        "SELECT s.item_id, i.source, i.url, i.title, i.artist, i.thumb, COUNT(*) shares, "
        "COUNT(DISTINCT s.username) sharers, MIN(s.shared_at) first, MAX(s.shared_at) last "
        f"{FROM}{where} GROUP BY s.item_id ORDER BY {sort}", args).fetchall()


@st.cache_data(ttl=600)
def _rcontext(item_id, year, poster, thread, sources, q, order):
    """The first matching share of an item: who, when, which thread."""
    where, args = _where(year, poster, thread, sources, q, _since(order))
    where = (where + " AND" if where else " WHERE") + " s.item_id = ?"
    return _rdb().execute(
        f"SELECT s.username, s.shared_at, t.subject, t.slug, s.topic_id {FROM}{where} "
        "ORDER BY s.shared_at LIMIT 1", args + [item_id]).fetchone()


@st.cache_data(ttl=600)
def _rsharers(item_id):
    """Every share of one item, all years and filters."""
    return _rdb().execute(
        "SELECT s.username, s.shared_at, t.subject, t.slug, s.topic_id "
        "FROM shares s JOIN threads t ON t.topic_id = s.topic_id "
        "WHERE s.item_id = ? ORDER BY s.shared_at", (item_id,)).fetchall()


def _embed(item_id, url):
    """(iframe src, height) for services with an embeddable player, else None."""
    src, rest = item_id.split(":", 1)
    if src == "spotify":
        kind, sid = rest.split(":")
        return f"https://open.spotify.com/embed/{kind}/{sid}", 152 if kind == "track" else 352
    if src == "soundcloud":
        return f"https://w.soundcloud.com/player/?url={quote(url, safe='')}&visual=false", 166
    if src == "archive":
        return f"https://archive.org/embed/{quote(rest)}?playlist=1", 300
    return None


def _ulink(name):
    """Username that filters the page to that poster's shares."""
    return (f'<a class="usr" href="?poster={quote(name)}" target="_self">'
            f'{html.escape(name)}</a>')


def _fmt(ts):
    try:
        d = datetime.date.fromisoformat(ts[:10])
        return f"{d.strftime('%b')} {d.day}, {d.year}"
    except (TypeError, ValueError):
        return ""


if not os.path.exists(DB):
    st.error("Phan Radio data missing — run build_audio.py first.")
    st.stop()


@st.cache_resource
def _rstamp():
    return {"mtime": None}


# A redeploy swaps audio.db under the running process; drop every cache when it changes.
_stamp, _mtime = _rstamp(), os.path.getmtime(DB)
if _stamp["mtime"] != _mtime:
    for f in (_rdb, _rmeta, _ryears, _rlatest, _ritems, _rcontext, _rsharers):
        f.clear()
    _stamp["mtime"] = _mtime

if not _rdb().execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone():
    _rmeta.clear()
    _rdb.clear()
    st.error("Phan Radio data is present but empty on this host — the deployed copy "
             "is stale. Reboot the app, or just refresh in a few seconds.")
    st.stop()

meta = _rmeta()
try:
    st.page_link("app.py", label="← Back to PT Wrapped")
except Exception:
    st.markdown("[← Back to PT Wrapped](/)")
st.title("Phan Radio")
st.caption(f"Every show, album and track link posted on PT — {int(meta.get('items', 0)):,} "
           f"from {int(meta.get('shares', 0)):,} shares since {_fmt(meta.get('from', ''))}: "
           "phish.in, Relisten, archive.org, Bandcamp, Spotify and SoundCloud. "
           "Older years are on the way.")

c1, c2 = st.columns(2)
with c1:
    order = st.radio("Sort", ["Most shared", "Trending", "Newest", "Oldest", "Shuffle"],
                     index=2, horizontal=True, label_visibility="collapsed")
with c2:
    year = st.selectbox("Year", ["All years"] + _ryears(), label_visibility="collapsed",
                        disabled=order == "Trending")
sources = tuple(st.pills("Source", list(SOURCES), format_func=lambda k: SOURCES[k][0],
                         selection_mode="multi", label_visibility="collapsed") or ())
q = st.text_input("Search", placeholder="🔎 Search titles and artists (e.g. 1997, ghost, dead 77)…",
                  label_visibility="collapsed").strip()[:80]
c1, c2 = st.columns(2)
with c1:
    if st.query_params.get("poster"):
        st.session_state["radio_poster"] = st.query_params["poster"].strip()[:40]
        del st.query_params["poster"]
    poster = st.text_input("Posted by", placeholder="Posted by (username)",
                           key="radio_poster").strip()[:40]
with c2:
    thread = st.text_input("Thread", placeholder="Thread title contains…").strip()[:80]
if order == "Trending":
    st.caption(f"Most shared in the last {TRENDING_DAYS} days of data "
               f"(through {_fmt(_rlatest())}).")

items = list(_ritems(year, poster, thread, sources, q, order))
if order == "Shuffle":
    if st.button("🔀 Shuffle again"):
        st.session_state["radio_seed"] = random.random()
    random.Random(st.session_state.setdefault("radio_seed", random.random())).shuffle(items)

if not items:
    st.info("Nothing matches. Try other words, sources, poster, thread or year.")
    st.stop()

filters = (year, poster, thread, sources, q, order)
if st.session_state.get("radio_filters") != filters:
    st.session_state["radio_filters"] = filters
    st.session_state["radio_page"] = 0
pages = (len(items) - 1) // PER_PAGE + 1
page = min(st.session_state.get("radio_page", 0), pages - 1)

playing = st.session_state.get("radio_playing")
if playing:
    (getattr(st, "iframe", None) or components.iframe)(playing[0], height=playing[1])
    if st.button("✕ Close player"):
        st.session_state["radio_playing"] = None
        st.rerun()

st.caption(f"{len(items):,} items · page {page + 1} of {pages:,}")
chunk = items[page * PER_PAGE:(page + 1) * PER_PAGE]
cols = st.columns(COLS)
for i, (iid, source, url, title, artist, thumb, shares, sharers, first, last) in enumerate(chunk):
    ctx = _rcontext(iid, year, poster, thread, sources, q, order)
    who, when, subject, slug, tid = ctx if ctx else ("?", "", "", "", None)
    turl = f"{PT}/{tid}/{slug}" if tid else "#"
    label, colour = SOURCES.get(source, (source, "#888"))
    name = title or url.split("://", 1)[-1]
    art = (f'<img class="art" src="{html.escape(thumb)}" alt="" loading="lazy">' if thumb else
           f'<div class="tile" style="background:{colour}">{html.escape(label)}</div>')
    count = (f'<span class="cnt">{sharers:,} people</span> shared this'
             if sharers > 1 else f"posted by {_ulink(who)}")
    extra = f" · first by {_ulink(who)}" if sharers > 1 and who != "?" else ""
    by = f'<div class="art-by">{html.escape(artist)}</div>' if artist and artist not in name else ""
    with cols[i % COLS]:
        # one line: a blank/indented line would make markdown render the rest as code
        st.markdown(
            f'<div class="acard"><a href="{html.escape(url)}" target="_blank" rel="noopener">'
            f'{art}</a><div class="body">'
            f'<div class="src" style="color:{colour}">{html.escape(label)}</div>'
            f'<div class="ctx"><a href="{html.escape(url)}" target="_blank" rel="noopener">'
            f'{html.escape(name)}</a></div>{by}'
            f'<div class="meta">{count}{extra} · {_fmt(when)}</div>'
            f'<div class="meta thr">in <a href="{html.escape(turl)}" target="_blank" '
            f'rel="noopener">{html.escape(subject or "(unknown thread)")}</a></div>'
            f'</div></div>', unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        emb = _embed(iid, url)
        with b1:
            if emb and st.button("▶ Play", key=f"rplay_{iid}"):
                st.session_state["radio_playing"] = emb
                st.rerun()
        if sharers > 1:
            with b2, st.popover(f"👥 {sharers}", help="Everyone who shared this"):
                st.markdown("<br>".join(
                    f"{_ulink(u)} · {_fmt(ts)} · "
                    f'<a href="{html.escape(f"{PT}/{t}/{sl}")}" target="_blank" rel="noopener">'
                    f"{html.escape(subj or '(thread)')}</a>"
                    for u, ts, subj, sl, t in _rsharers(iid)), unsafe_allow_html=True)

c1, c2, c3 = st.columns([1, 4, 1])
with c1:
    if page > 0 and st.button("← Prev"):
        st.session_state["radio_page"] = page - 1
        st.rerun()
with c3:
    if page < pages - 1 and st.button("Next →"):
        st.session_state["radio_page"] = page + 1
        st.rerun()
st.caption("Artwork and players load from each service. phish.in, Relisten and Bandcamp open "
           "on their own sites. Counts only include links people posted themselves, not ones "
           "inside a quote.")
