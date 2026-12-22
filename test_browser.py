"""Live tests against a throwaway browser (own profile and port, it never touches the connector one).

Run: python test_browser.py
Local pages reproduce the form patterns that job boards use and that used to fail.
"""

import asyncio
import contextlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="bc_browser_"))
(TMP / "cvs").mkdir()
CV = TMP / "cvs" / "Sample_CV.pdf"
CV.write_bytes(b"%PDF-1.4 sample")
(TMP / "config.yaml").write_text(
    "cdp_url: 'http://127.0.0.1:9343'\nallowed_domains: [localhost]\ndelay_min: 0\ndelay_max: 0.1\n"
    f"profile_dir: '{(TMP / 'profile').as_posix()}'\ndb_path: '{(TMP / 'data' / 'jobs.db').as_posix()}'\n"
    f"attach_dirs: ['{(TMP / 'cvs').as_posix()}']\nmax_tabs_per_chat: 3\nmax_tabs_total: 8\n"
    "pace:\n  localhost: {gap_s: 0, loads_per_day: 1000}\n", encoding="utf-8")
os.environ["BRAVE_CONNECTOR_CONFIG"] = str(TMP / "config.yaml")

import server as S  # noqa: E402

# radios of 0x0 pixels, with the question in aria-label and the option text in a sibling
EASY_APPLY = """<title>Easy Apply</title><button>Behind</button>
<style>.r input{width:0;height:0;opacity:0;margin:0;position:absolute}.r label{display:inline-block;width:24px;height:20px}</style>
<dialog id=d aria-labelledby=t><h2 id=t>Apply to Acme</h2><div id=body></div>
<button type=button onclick="step2()">Next</button>
<button type=button onclick="document.title='SENT'">Submit application</button></dialog>
<script>
const ask=(q,n)=>`<fieldset role=radiogroup class=r>${['Yes','No'].map((o,i)=>`<div><div><input id=${n}${i} aria-label="${q}" type=radio name=${n}><label for=${n}${i}></label></div><p>${o}</p></div>`).join('')}</fieldset>`;
body.innerHTML=ask('Can you work hybrid?','a')+ask('Do you know AWS?','b');d.showModal();
function step2(){body.innerHTML='<label for=x>Years of Python</label><input id=x required>'}
</script>"""

FILES = """<title>Files</title><input type=file id=other style="display:none">
<div role=dialog><div><button type=button>Upload resume</button><input type=file id=f1 accept=".pdf,.docx" style="display:none"></div><p id=n1></p></div>
<button type=button id=b2>Add letter</button><p id=n2></p>
<script>f1.onchange=()=>n1.textContent=f1.files[0].name;
b2.onclick=()=>{const i=document.createElement('input');i.type='file';i.onchange=()=>n2.textContent='letter '+i.files[0].name;i.click()}</script>"""

REJECTED = """<title>Files</title><button type=button>Upload resume</button><input type=file id=f style="display:none"><p id=m></p>
<script>f.onchange=()=>m.textContent='Failed to get upload URL. Please try again.'</script>"""

WIDGETS = """<title>Widgets</title><div style="cursor:pointer" id=card>Complete your profile</div><div id=host></div>
<iframe src="/frame" width=300 height=80></iframe><iframe src="http://127.0.0.1:%PORT%/frame" width=300 height=80></iframe>
<label>Skills<input id=h autocomplete=off></label><ul id=l class="dropdown-list"></ul>
<label>Date<input readonly></label><label>Password<input type=password value=hidden-secret></label>
<label>State<select id=st><option>Choose</option><option>New York</option></select></label><label>City<input id=ci value="Boston"></label>
<button id=redraw>Redraw</button><div id=zone><button>Save draft</button></div>
<a href="/letter" target=_blank>Open posting</a><button id=pop>Continue elsewhere</button>
<script>
card.addEventListener('click',()=>document.title='CARD');
host.attachShadow({mode:'open'}).innerHTML='<button>Shadow button</button><p>shadow text</p>';
h.addEventListener('keydown',()=>setTimeout(()=>{l.innerHTML=['Python','Data Analyst (Python)'].map(x=>'<li>'+x+'</li>').join('');for(const x of l.children)x.addEventListener('click',()=>{h.value=x.textContent;l.innerHTML='';document.title='PICKED '+h.value})},200));
st.onchange=()=>ci.value='';
redraw.onclick=()=>zone.innerHTML='<button onclick="document.title=\\'SAVED\\'">Save draft</button>';
pop.onclick=()=>window.open('http://127.0.0.1:%PORT%/frame','g','width=300,height=300');
</script>"""

LETTER = """<title>Letter</title><form onsubmit="document.title='SENT';return false"><label>Name<input></label>
<label>Cover letter<textarea>Dear Other Company, I am very interested in your open position.</textarea></label>
<button type=submit>Send application</button></form>"""

PAGES = {"/easy": EASY_APPLY, "/files": FILES, "/rejected": REJECTED, "/widgets": WIDGETS, "/letter": LETTER,
         "/frame": "<button onclick=\"this.textContent='touched'\">Frame button</button>",
         "/long": "<title>Long</title>" + "".join(f"<label>Field {i}<input name=k{i}></label><br>" for i in range(150))}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("?")[0], "").replace("%PORT%", str(self.server.server_port))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(("<!doctype html><body>" + body).encode())

    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=web.serve_forever, daemon=True).start()
URL = f"http://localhost:{web.server_port}"


def ref(text: str, **want) -> str:
    """First ref in the output of browser_fields that contains every wanted value."""
    for line in text.splitlines():
        if line.startswith("{"):
            f = json.loads(line)
            if all(v.lower() in str(f.get(k, "")).lower() for k, v in want.items()):
                return f["ref"]
    raise AssertionError(f"{want} not found in:\n{text}")


class Live(unittest.IsolatedAsyncioTestCase):
    async def open(self, path, chat="t"):
        return (await S.browser_open(URL + path, chat=chat))["id"]

    async def page(self, tab):
        return await S._find(await S._context(), tab)

    async def title(self, tab):
        return await (await self.page(tab)).title()

    async def asyncSetUp(self):
        S._connecting = asyncio.Lock()
        S._forget_browser()
        S._state["pw"] = None

    async def asyncTearDown(self):
        for p in (await S._context()).pages[1:]:
            with contextlib.suppress(Exception):
                await p.close()
        with S._registry() as r:
            r["tabs"] = {}
        await S._state["pw"].stop()

    async def test_yes_no_questions(self):
        t = await self.open("/easy")
        c = await S.browser_fields(t, chat="t")
        self.assertNotIn("Behind", c.split("\n", 1)[1])
        self.assertIn("Apply to Acme", c)
        self.assertIn("Now checked", await S.browser_click(t, ref(c, question="hybrid", label="Yes"), chat="t"))
        self.assertIn("Now checked", await S.browser_fill(t, ref(c, question="AWS"), "no", chat="t"))
        state = await (await self.page(t)).evaluate("[a0.checked,a1.checked,b0.checked,b1.checked]")
        self.assertEqual(state, [True, False, False, True])
        self.assertIn("Years of Python", await S.browser_click(t, ref(c, label="Next"), chat="t", with_fields=True))
        with self.assertRaisesRegex(S.Refusal, "approval"):
            await S.browser_click_text(t, "Submit application", chat="t")
        self.assertNotEqual(await self.title(t), "SENT")

    async def test_attach(self):
        t = await self.open("/files")
        c = await S.browser_fields(t, chat="t")
        self.assertIn("already shows its name", await S.browser_attach(t, ref(c, label="Upload resume"), str(CV), chat="t"))
        page = await self.page(t)
        self.assertEqual(await page.evaluate("[n1.textContent, other.files.length]"), [CV.name, 0])
        self.assertIn("chooser", await S.browser_attach(t, ref(c, label="Add letter"), str(CV), chat="t"))
        self.assertEqual(await page.evaluate("n2.textContent"), "letter " + CV.name)
        with self.assertRaisesRegex(S.Refusal, "only be attached from"):
            await S.browser_attach(t, ref(c, label="Upload"), str(TMP / "config.yaml"), chat="t")

    async def test_rejected_upload_is_reported(self):
        t = await self.open("/rejected")
        r = ref(await S.browser_fields(t, chat="t"), label="Upload resume")
        with self.assertRaisesRegex(S.Refusal, "did not take it.*Failed to get upload URL"):
            await S.browser_attach(t, r, str(CV), chat="t")
        S.SESSION_COOKIES["localhost"] = "session"   # that cookie is missing, so the site is logged out
        try:
            with self.assertRaisesRegex(S.Refusal, "logged out"):
                await S.browser_attach(t, r, str(CV), chat="t")
        finally:
            del S.SESSION_COOKIES["localhost"]

    async def test_hard_to_see_elements(self):
        t = await self.open("/widgets")
        c = await S.browser_fields(t, chat="t")
        self.assertNotIn("hidden-secret", c)
        self.assertIn("Shadow button", c)
        self.assertEqual(c.count("Frame button"), 1)   # the frame of another site is not read
        await S.browser_click(t, ref(c, label="Complete your profile"), chat="t")
        self.assertEqual(await self.title(t), "CARD")
        await S.browser_click(t, ref(c, label="Frame button"), chat="t")
        text = await S.browser_read(t, chat="t", with_values=True)
        self.assertIn("touched", text)
        self.assertIn("shadow text", text)
        self.assertNotIn("hidden-secret", text)
        self.assertIn('Picked "Python"', await S.browser_pick(t, ref(c, label="Skills"), "Python", chat="t"))
        self.assertEqual(await self.title(t), "PICKED Python")
        self.assertIn('"Boston" to ""', await S.browser_fill(t, ref(c, type="select"), "new york", chat="t"))
        with self.assertRaisesRegex(S.Refusal, "read only"):
            await S.browser_fill(t, ref(c, label="Date"), "02-2026", chat="t")
        with self.assertRaisesRegex(S.Refusal, "Passwords"):
            await S.browser_fill(t, ref(c, label="Password"), "x", chat="t")

    async def test_ref_survives_a_redraw(self):
        t = await self.open("/widgets")
        c = await S.browser_fields(t, chat="t")
        await S.browser_click(t, ref(c, label="Redraw"), chat="t")
        await S.browser_click(t, ref(c, label="Save draft"), chat="t")
        self.assertEqual(await self.title(t), "SAVED")

    async def test_new_windows_belong_to_the_chat(self):
        t = await self.open("/widgets")
        c = await S.browser_fields(t, chat="t")
        self.assertIn("it is yours", await S.browser_click(t, ref(c, label="Open posting"), chat="t"))
        self.assertIn("not in the allowed list", await S.browser_click(t, ref(c, label="elsewhere"), chat="t"))
        self.assertIn("Closed 3", await S.browser_quit(chat="t"))

    async def test_long_list(self):
        t = await self.open("/long")
        self.assertIn("150 elements, showing 1 to 80", await S.browser_fields(t, chat="t"))
        self.assertIn("Field 149", await S.browser_fields(t, chat="t", start=80))
        self.assertIn("Field 140", await S.browser_fields(t, chat="t", query="field 140"))
        self.assertIn("Now showing", await S.browser_scroll(t, "Field 140", chat="t"))
        self.assertIn("Moved", await S.browser_scroll(t, direction="up", chat="t"))
        self.assertIn("on the page", await S.browser_wait(t, "field 3", chat="t"))

    async def test_submit_locks(self):
        t = await self.open("/letter")
        c = await S.browser_fields(t, chat="t")
        send = ref(c, label="Send application")
        with self.assertRaisesRegex(S.Refusal, "approval"):
            await S.browser_click(t, send, chat="t")
        with self.assertRaisesRegex(S.Refusal, "pre-filled"):
            await S.browser_click(t, send, True, chat="t")
        with self.assertRaisesRegex(S.Refusal, "approval"):
            await S.browser_key(t, "Enter", ref(c, label="Name"), chat="t")
        self.assertEqual(await self.title(t), "Letter")
        await S.browser_click(t, send, True, True, chat="t")
        self.assertEqual(await self.title(t), "SENT")

    async def test_six_chats_at_once(self):
        async def chat(n):
            name = f"chat{n}"
            t = await self.open("/easy", name)
            c = await S.browser_fields(t, chat=name)
            await S.browser_fill(t, ref(c, question="AWS"), "yes" if n % 2 else "no", chat=name)
            self.assertGreater(len((await S.browser_screenshot(t, chat=name)).data), 1000)
            self.assertEqual(await (await self.page(t)).evaluate("b0.checked"), bool(n % 2))
            return t
        tabs = await asyncio.gather(*[chat(n) for n in range(6)])
        self.assertEqual(len(set(tabs)), 6)
        for other in ("chat1", ""):
            with self.assertRaisesRegex(S.Refusal, "another chat"):
                await S.browser_read(tabs[0], chat=other)
        self.assertIn("Closed 0", await S.browser_quit())   # an unnamed call closes nobody's tabs
        self.assertIn("Closed 1", await S.browser_quit(chat="chat0"))
        await S.browser_read(tabs[1], chat="chat1")

    async def test_cap_keeps_half_filled_forms(self):
        tabs = [await self.open("/easy", "cap") for _ in range(3)]
        c = await S.browser_fields(tabs[0], chat="cap")
        await S.browser_fill(tabs[0], ref(c, question="AWS"), "No", chat="cap")
        self.assertIn(tabs[1], (await S.browser_open(URL + "/long", chat="cap"))["closed_by_cap"][0])
        await S.browser_read(tabs[0], chat="cap")


if __name__ == "__main__":
    ok = False
    try:
        S._launch_once()
        ok = unittest.main(exit=False).result.wasSuccessful()
    finally:
        S._forget_browser()
        S._state["pw"] = None
        S._connecting = asyncio.Lock()
        asyncio.run(S._close_browser())
        time.sleep(2)
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(0 if ok else 1)
