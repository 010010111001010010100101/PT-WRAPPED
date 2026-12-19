"""Phantube — every YouTube video shared on PT, browsable like a feed.

Reads data/tube.db (built by pt_webapp/build_tube.py): video IDs plus who shared
them, when, and in which thread. No post text. Thumbnails and the player load
straight from YouTube in the visitor's browser.
"""
import streamlit as st
import datetime, html, os, random, sqlite3

DB = os.path.join(os.path.dirname(__file__), "..", "data", "tube.db")
PT = "https://www.phantasytour.com/bands/1/threads"
PER_PAGE = 12

st.set_page_config(page_title="Phantube", page_icon="📺", layout="centered")

st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&display=swap');
h1 {
    font-family: 'Space Grotesk', 'Segoe UI', sans-serif !important;
    background: linear-gradient(90deg, #ffd166, #ff8a3d, #ff5c8a, #9b8cff, #5ce0c0);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    letter-spacing: -0.5px;
}
.block-container { padding-top: 2.2rem; max-width: 820px; }
[data-testid="stAppViewContainer"] {
    background:
        radial-gradient(620px at 12% 8%,  rgba(255,138,61,0.14), transparent 65%),
        radial-gradient(540px at 88% 14%, rgba(124,92,255,0.18), transparent 65%),
        radial-gradient(700px at 75% 75%, rgba(217,43,75,0.12), transparent 65%),
        #0f0f14;
    background-attachment: fixed;
}
.vcard { background:#14141c; border:1px solid #26262f; border-radius:12px;
         overflow:hidden; margin:6px 0 2px; }
.vcard img { width:100%; display:block; aspect-ratio:16/9; object-fit:cover; }
.vcard .body { padding:10px 14px; }
.vcard .ctx { color:#e8e6e3; font-size:14px; line-height:1.35; }
.vcard .ctx a { color:#e8e6e3; text-decoration:none; }
.vcard .ctx a:hover { color:#9b8cff; }
.vcard .meta { color:#8a8a96; font-size:12px; margin-top:4px; }
.vcard .cnt { color:#ff8a3d; font-weight:700; }
</style>""", unsafe_allow_html=True)


@st.cache_resource
def _tdb():
    return sqlite3.connect(DB, check_same_thread=False)


@st.cache_data
def _tmeta():
    try:
        return dict(_tdb().execute("SELECT key, value FROM meta"))
    except sqlite3.OperationalError:
        return {}


@st.cache_data
def _years():
    return [r[0] for r in _tdb().execute(
        "SELECT DISTINCT substr(date, 1, 4) FROM shares ORDER BY 1 DESC")]


def _where(year, poster, thread):
    clauses, args = [], []
    if year != "All years":
        clauses.append("s.date BETWEEN ? AND ?")
        args += [f"{year}-01-01", f"{year}-12-31"]
    if poster:
        clauses.append("s.username = ? COLLATE NOCASE")
        args.append(poster)
    if thread:
        clauses.append("instr(lower(t.subject), lower(?)) > 0")
        args.append(thread)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", args


@st.cache_data(ttl=600)
def _videos(year, poster, thread, order):
    """All matching videos as (id, shares, sharers, first, last), in display order."""
    where, args = _where(year, poster, thread)
    sort = {"Most shared": "sharers DESC, shares DESC, last DESC",
            "Newest": "last DESC"}.get(order, "last DESC")
    return _tdb().execute(
        "SELECT s.video_id, COUNT(*) shares, COUNT(DISTINCT s.username) sharers, "
        "MIN(s.shared_at) first, MAX(s.shared_at) last "
        "FROM shares s JOIN threads t ON t.topic_id = s.topic_id"
        f"{where} GROUP BY s.video_id ORDER BY {sort}", args).fetchall()


@st.cache_data(ttl=600)
def _context(video_id, year, poster, thread):
    """The first matching share of a video: who posted it, when, in which thread."""
    where, args = _where(year, poster, thread)
    where = (where + " AND" if where else " WHERE") + " s.video_id = ?"
    return _tdb().execute(
        "SELECT s.username, s.shared_at, t.subject, t.slug, s.topic_id "
        "FROM shares s JOIN threads t ON t.topic_id = s.topic_id"
        f"{where} ORDER BY s.shared_at LIMIT 1", args + [video_id]).fetchone()


def _fmt(ts):
    try:
        d = datetime.date.fromisoformat(ts[:10])
        return f"{d.strftime('%b')} {d.day}, {d.year}"
    except (TypeError, ValueError):
        return ""


if not os.path.exists(DB):
    st.error("Phantube data missing — run build_tube.py first.")
    st.stop()
if not _tdb().execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='videos'").fetchone():
    # transient empty read (boot race / mid-sync): don't freeze it in cache
    _tmeta.clear()
    _tdb.clear()
    st.error("Phantube data is present but empty on this host — the deployed copy "
             "is stale. Reboot the app, or just refresh in a few seconds.")
    st.stop()

meta = _tmeta()
try:
    st.page_link("app.py", label="← Back to PT Wrapped")
except Exception:
    st.markdown("[← Back to PT Wrapped](/)")
st.title("Phantube")
st.caption(f"Every YouTube video posted on PT — {int(meta.get('videos', 0)):,} videos from "
           f"{int(meta.get('shares', 0)):,} shares since {_fmt(meta.get('from', ''))}. "
           "Older years are on the way.")

c1, c2 = st.columns(2)
with c1:
    order = st.radio("Sort", ["Most shared", "Newest", "Shuffle"], horizontal=True,
                     label_visibility="collapsed")
with c2:
    year = st.selectbox("Year", ["All years"] + _years(), label_visibility="collapsed")
c1, c2 = st.columns(2)
with c1:
    poster = st.text_input("Posted by", placeholder="Posted by (username)").strip()[:40]
with c2:
    thread = st.text_input("Thread", placeholder="Thread title contains…").strip()[:80]

vids = list(_videos(year, poster, thread, order))
if order == "Shuffle":
    if st.button("🔀 Shuffle again"):
        st.session_state["tube_seed"] = random.random()
    random.Random(st.session_state.setdefault("tube_seed", random.random())).shuffle(vids)

if not vids:
    st.info("No videos match. Try another poster, thread or year.")
    st.stop()

filters = (year, poster, thread, order)
if st.session_state.get("tube_filters") != filters:
    st.session_state["tube_filters"] = filters
    st.session_state["tube_page"] = 0
pages = (len(vids) - 1) // PER_PAGE + 1
page = min(st.session_state.get("tube_page", 0), pages - 1)

playing = st.session_state.get("tube_playing")
if playing:
    st.video(f"https://www.youtube.com/watch?v={playing}")
    if st.button("✕ Close player"):
        st.session_state["tube_playing"] = None
        st.rerun()

st.caption(f"{len(vids):,} videos · page {page + 1} of {pages:,}")
chunk = vids[page * PER_PAGE:(page + 1) * PER_PAGE]
cols = st.columns(2)
for i, (vid, shares, sharers, first, last) in enumerate(chunk):
    ctx = _context(vid, year, poster, thread)
    who, when, subject, slug, tid = ctx if ctx else ("?", "", "", "", None)
    url = f"{PT}/{tid}/{slug}" if tid else "#"
    count = (f'<span class="cnt">{sharers:,} people</span> shared this'
             if sharers > 1 else f"posted by <b>{html.escape(who)}</b>")
    extra = f" · first by <b>{html.escape(who)}</b>" if sharers > 1 else ""
    with cols[i % 2]:
        st.markdown(
            f"""<div class="vcard">
              <a href="https://www.youtube.com/watch?v={vid}" target="_blank" rel="noopener">
                <img src="https://i.ytimg.com/vi/{vid}/mqdefault.jpg" alt="" loading="lazy"></a>
              <div class="body">
                <div class="ctx"><a href="{html.escape(url)}" target="_blank" rel="noopener">
                  {html.escape(subject or "(unknown thread)")}</a></div>
                <div class="meta">{count}{extra} · {_fmt(when)}</div>
              </div></div>""",
            unsafe_allow_html=True)
        if st.button("▶ Play here", key=f"play_{vid}"):
            st.session_state["tube_playing"] = vid
            st.rerun()

c1, c2, c3 = st.columns([1, 2, 1])
with c1:
    if page > 0 and st.button("← Prev"):
        st.session_state["tube_page"] = page - 1
        st.rerun()
with c3:
    if page < pages - 1 and st.button("Next →"):
        st.session_state["tube_page"] = page + 1
        st.rerun()
st.caption("Thumbnails and videos load from YouTube. Counts only include links people "
           "posted themselves, not ones inside a quote.")
