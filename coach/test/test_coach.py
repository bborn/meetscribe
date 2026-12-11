import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coach as coach_module  # noqa: E402
from practice import Page, persona_from  # noqa: E402
from coach import (Coach, Screens, brief_questions, lookup_flags, parse_hint, plain, strip_echo,  # noqa: E402
                   transcript)

ROOT = Path(__file__).resolve().parent.parent


def args(**changed):
    return SimpleNamespace(**{"brief": None, "no_research": True, "model": "sonnet", "docs": None,
                              "notes": False, "dir": None, **changed})


def coach():
    c = Coach(args())
    c.status = "listening"
    return c


def said(who, text, start=0, final=True):
    return {"who": who, "text": text, "start": start, "end": start + 2, "final": final}


class TriggerTest(unittest.TestCase):
    def test_mic_alone_asks_for_hints(self):
        c = coach()
        c.heard(said("me", "Our reports take far too long"))
        self.assertTrue(c.pending)
        self.assertEqual(c.why, "mic")
        self.assertEqual(c.state()["lines"][0]["who"], "mic")
        self.assertIn("only your mic", c.state()["status"])

    def test_with_both_sides_my_words_do_not_ask(self):
        c = coach()
        c.heard(said("them", "We run forty campaigns a quarter"))
        c.pending = False
        c.heard(said("me", "That is quite a lot", start=10))
        self.assertFalse(c.pending)
        self.assertEqual(c.state()["lines"][-1]["who"], "me")

    def test_space_sends_my_unfinished_sentence(self):
        c, sent = coach(), []
        c.hints.proc = SimpleNamespace(poll=lambda: None)
        c.hints.send = sent.append
        c.heard(said("them", "Which place should we try"))
        c.heard(said("me", "I would pick the one downtown", start=10, final=False))
        c.force()
        self.assertTrue(c.send_new("listening", {}))
        self.assertIn("me: I would pick the one downtown", sent[0])
        self.assertEqual(c.inflight[0], "space")


class CallTest(unittest.TestCase):
    def session(self, c):
        sent = []
        c.hints.proc = SimpleNamespace(poll=lambda: None)
        c.hints.send = sent.append
        c.hints.start = lambda: setattr(c.hints, "turns", 0)
        return sent

    def test_a_new_session_gets_the_whole_call_and_every_hint(self):
        c = coach()
        sent = self.session(c)
        for i in range(60):
            c.heard(said("them", f"Point number {i} about reports", start=i * 5))
        c.shown = [{"say": f"hint {i}"} for i in range(12)]
        c.done = {2}
        c.force()
        c.send_new("listening", {})
        self.assertIn("Point number 0 about", sent[0])
        self.assertIn("hint 0; hint 1;", sent[0])
        self.assertIn("Already answered, by number: 2", sent[0])
        self.assertIn("reply NOOP", sent[0])

    def test_space_with_nothing_new_says_so(self):
        c = coach()
        self.session(c)
        c.heard(said("them", "That all makes sense to me"))
        c.force()
        c.send_new("listening", {})
        c.new_turn()
        c.turn_text = "NOOP"
        c.handle({"type": "result"}, {})
        self.assertEqual(c.state()["nothing"], 1)

    def test_a_long_stretch_of_me_talking_gets_checked(self):
        c = coach()
        c.heard(said("them", "Can you show us around"))
        c.pending = False
        for i in range(8):
            c.heard(said("me", "and this is where you will find the report for each creator", start=10 + i * 5))
        self.assertTrue(c.pending)
        self.assertEqual(c.why, "walkthrough")

    def test_wrapping_up_shows_what_is_still_unasked(self):
        c = coach()
        c.questions, c.done = ["Which account is it?", "When is the next batch?"], {2}
        c.heard(said("them", "Do you have anything else for us", start=30))
        self.assertIsNone(c.state()["wrap"])  # too early to be the end
        c.heard(said("me", "Okay, I want to be conscious of time", start=900))
        self.assertEqual(c.state()["wrap"], ["Which account is it?"])

    def test_foreign_noise_is_dropped(self):
        c = coach()
        c.heard(said("them", "Köpna."))
        c.heard(said("them", "Часть"))
        c.heard(said("them", "Okay."))
        self.assertEqual([l["text"] for l in c.lines], ["Okay."])


class SavedTest(unittest.TestCase):
    def test_files_are_written_as_the_call_goes(self):
        with tempfile.TemporaryDirectory() as folder:
            c = coach()
            c.audio = Path(folder) / "audio"
            c.audio.mkdir()
            c.heard(said("them", "Good afternoon to you", start=61))
            self.assertEqual((Path(folder) / "transcript.txt").read_text(), "[01:01] Them: Good afternoon to you\n")
            self.assertIn("**them**: Good afternoon", (Path(folder) / "coach.md").read_text())

    def test_notes_only_writes_no_coach_file(self):
        with tempfile.TemporaryDirectory() as folder:
            c = Coach(args(notes=True))
            c.audio = Path(folder) / "audio"
            c.audio.mkdir()
            c.heard(said("me", "Testing one two three"))
            self.assertEqual((Path(folder) / "transcript.txt").read_text(), "[00:00] Mic: Testing one two three\n")
            self.assertFalse((Path(folder) / "coach.md").exists())

    def test_transcript_joins_a_speaker_and_places_screens(self):
        text = transcript([(0, "Me", "Hi."), (3, "Me", "Can you see it?"), (9, "Them", "Yes.")],
                          [(5, "screens/000m05s.jpg")])
        self.assertEqual(text, "[00:00] Me: Hi. Can you see it?\n\n[00:05] (screen: screens/000m05s.jpg)\n\n"
                               "[00:09] Them: Yes.\n")


class ScreensTest(unittest.TestCase):
    report = ["Report totals for creators views impressions engagements likes comments shares saves"]
    billing = ["Billing subscription upgrade invoice payment method receipt history account plan"]

    def page(self, shade, rows=range(0, 72)):
        thumb = bytearray([240]) * (128 * 72)
        for row in rows:
            thumb[row * 128:row * 128 + 64] = bytes([shade]) * 64
        return bytes(thumb)

    def run_through(self, screens, samples):
        return [screens.offer(thumb, lambda: (lines, faces)) for thumb, lines, faces in samples]

    def test_a_new_screen_is_kept_once_it_settles(self):
        report, billing = (self.page(10), self.report, 0), (self.page(90), self.billing, 0)
        kept = self.run_through(Screens(), [report] * 3 + [billing] * 3 + [report] * 3)
        self.assertEqual(kept, [False, True, False, False, True, False, False, False, False])

    def test_flipping_through_windows_keeps_each_one(self):
        windows = [(self.page(shade), [f"window{shade} one two{shade} three{shade} four{shade} five{shade}"], 0)
                   for shade in (10, 60, 110, 160)]
        samples = [window for window in windows for _ in range(2)]  # two seconds on each
        self.assertEqual(sum(self.run_through(Screens(), samples)), 4)

    def test_scrolling_a_page_keeps_it_once(self):
        text = [f"paragraph{i} about{i} creators{i} reports{i} sponsors{i} deliverables{i}" for i in range(6)]
        top, scrolled = (self.page(10), text, 0), (self.page(10, range(30, 72)), text[2:] + ["footer links terms"], 0)
        self.assertEqual(self.run_through(Screens(), [top] * 2 + [scrolled] * 2), [False, True, False, False])

    def test_the_menu_bar_is_not_a_reason_to_keep_a_screen(self):
        chrome = "File Edit View History Bookmarks Profiles Window Help Calendar Mail Notes Drive Slack Terminal"
        pages = [([chrome, f"first{n} second{n} third{n} fourth{n} fifth{n} sixth{n} seventh{n} eighth{n} "
                           f"ninth{n} tenth{n} eleventh{n} twelfth{n} thirteenth{n} fourteenth{n}"], n)
                 for n in range(8)]
        samples = [(self.page(10 + n * 30), lines, 0) for lines, n in pages for _ in range(2)]
        self.assertEqual(sum(self.run_through(Screens(), samples)), 8)  # each is a different page
        again = [(self.page(10 + 7 * 30), [chrome, "first7 second7 third7 fourth7 fifth7 sixth7 seventh7 eighth7 "
                                        "ninth7 tenth7 eleventh7 twelfth7 thirteenth7 fourteenth7"], 0)] * 2
        screens = Screens()
        self.run_through(screens, samples)
        self.assertEqual(self.run_through(screens, again), [False, False])

    def test_an_unchanged_screen_is_read_once(self):
        screens, reads = Screens(), []
        for _ in range(6):
            screens.offer(self.page(10), lambda: reads.append(1) or (self.report, 0))
        self.assertEqual(len(reads), 1)

    def test_drawing_on_a_screen_counts(self):
        blank = (self.page(10, range(0)), self.report, 0)
        drawn = (self.page(10, range(20, 30)), self.report, 0)
        self.assertEqual(self.run_through(Screens(), [blank] * 2 + [drawn] * 2), [False, True, False, True])

    def test_moving_video_does_not_count(self):
        still = (self.page(10, range(0)), self.report, 0)
        video = [(self.page(shade, range(0, 40)), self.report, 0) for shade in (60, 130) * 6]
        self.assertEqual(self.run_through(Screens(), [still, still] + video)[2:], [False] * 12)

    def test_a_grid_of_faces_is_skipped(self):
        grid = (self.page(10), ["Ada Lovelace", "Alan Turing"], 0.05)
        self.assertEqual(self.run_through(Screens(), [grid] * 3), [False] * 3)


class EchoTest(unittest.TestCase):
    heard = "Does Acme pull real-time Instagram stats, or do creators send screenshots?"

    def test_pure_echo_is_dropped(self):
        self.assertEqual(strip_echo("does acme pull real time instagram stats", self.heard), "")

    def test_talking_over_them_keeps_my_words(self):
        mine = "Great question, they connect once. or do creators send screenshots"
        self.assertEqual(strip_echo(mine, self.heard), "Great question, they connect once.")

    def test_short_replies_survive(self):
        self.assertEqual(strip_echo("Instagram stats", self.heard), "Instagram stats")


class PracticeTest(unittest.TestCase):
    def page(self, lines, speaking=()):
        page = Page("http://unused")
        page.update({"status": "listening", "speaking": list(speaking), "lines": [], "mine": lines})
        page.changed -= 3  # quiet for three seconds
        return page

    def test_my_turn_ends_with_quiet_and_is_answered_once(self):
        page, used = self.page([{"start": 4, "text": "We can set that up for you"}]), set()
        self.assertEqual(page.my_turn(used, "Hi there", 2), "We can set that up for you")
        self.assertEqual(page.my_turn(used, "Hi there", 2), "")

    def test_waits_while_i_am_still_talking(self):
        page = self.page([{"start": 4, "text": "So the thing is"}], speaking=["me"])
        self.assertEqual(page.my_turn(set(), "Hi there", 2), "")

    def test_a_removed_echo_is_forgotten(self):
        page = self.page([{"start": 0, "text": "a badly heard echo of their words"}])
        page.update({"status": "listening", "speaking": [], "lines": [], "mine": []})
        page.changed -= 3
        self.assertEqual(page.my_turn(set(), "Hi there", 2), "")

    def test_the_prospect_does_not_answer_their_own_echo(self):
        said = "Honestly the last tool was far too expensive."
        page = self.page([{"start": 0, "text": "honestly the last tool was far too expensive"}])
        self.assertEqual(page.my_turn(set(), said, 2), "")


class BriefTest(unittest.TestCase):
    brief = "# Acme\n\n## Ask\n- A?\n\n## Prospect\nYou are Alex and you doubt it.\n\n## Facts\n- c\n"

    def test_the_prospect_section_is_for_the_prospect_only(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md") as file:
            file.write(self.brief)
            file.flush()
            c = Coach(args(brief=file.name))
        self.assertNotIn("Alex", c.brief)
        self.assertIn("## Facts", c.brief)
        self.assertEqual(c.questions, ["A?"])
        self.assertEqual(persona_from(self.brief), "You are Alex and you doubt it.")

    def test_without_one_the_whole_brief_describes_them(self):
        self.assertIn("# Acme", persona_from("# Acme\n\n## Facts\n- c\n"))


class HintTest(unittest.TestCase):
    def test_parse(self):
        hint = parse_hint("SAY: Ask **who signs off**\n- Budget owner\nGOT: 1, 3")
        self.assertEqual(hint, {"say": "Ask **who signs off**", "points": ["Budget owner"], "got": [1, 3]})

    def test_lookups_are_preapproved_and_limited(self):
        flags = lookup_flags("sonnet", "docs")
        self.assertEqual(flags[flags.index("--allowedTools") + 1], "Agent,WebSearch")
        self.assertNotIn("Bash", " ".join(flags[:2]))
        self.assertEqual(sorted(json.loads(flags[3])), ["docs", "web"])
        self.assertEqual(flags[1], "Agent,WebSearch,Read,Grep,Glob")

    def test_one_fact_per_hint(self):
        self.assertEqual(parse_hint("SAY: Ask why\n- one\n- two")["points"], ["one"])

    def test_new_brief_has_no_questions(self):
        self.assertEqual(brief_questions((ROOT / "brief-template.md").read_text()), [])

    def test_noop(self):
        self.assertEqual(parse_hint("NOOP")["say"], "")

    def test_brief_questions(self):
        self.assertEqual(brief_questions("## Ask\n- A?\n- B?\n\n## Facts\n- c\n"), ["A?", "B?"])

    def test_plain_drops_links(self):
        self.assertEqual(plain("- $49 a seat ([pricing](https://example.com/p))\n\nSources:\n- https://example.com"),
                         "- $49 a seat (pricing)")
        self.assertEqual(plain("- Yes, see https://example.com/help"), "- Yes, see")
        self.assertEqual(plain("- Yes (/home/me/help/reports.md), 24/7"), "- Yes (reports.md), 24/7")


class PauseTest(unittest.TestCase):
    def test_the_page_follows_the_recorders_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp, "paused")
            with mock.patch.object(coach_module, "PAUSED", marker):
                c = coach()
                self.assertFalse(c.state()["paused"])
                marker.touch()
                self.assertTrue(c.state()["paused"])
                self.assertIn("paused", c.state()["status"])

    def test_the_button_pauses_and_resumes_the_recorder(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp, "meetscribe")
            fake.write_text(f"#!/bin/sh\necho $1 >> {tmp}/calls\n")
            fake.chmod(0o755)
            with mock.patch.object(coach_module, "MEETSCRIBE", str(fake)):
                c = coach()
                c.set_paused(True)
                c.set_paused(False)
            self.assertEqual(Path(tmp, "calls").read_text().split(), ["pause", "resume"])


@unittest.skipUnless(Path("/bin/zsh").exists(), "menubar.sh needs zsh")
class MenuTest(unittest.TestCase):
    def menu(self, recording):
        with tempfile.TemporaryDirectory() as tmp:
            if recording:
                Path(tmp, "pid").write_text(str(os.getpid()))
            env = {"HOME": tmp, "PATH": "/usr/bin:/bin", "COACH_STATE": tmp,
                   "COACH_CONFIG": "/dev/null", "COACH_BRIEFS": tmp}
            return subprocess.run(["/bin/zsh", str(ROOT / "menubar.sh"), "menu"], env=env,
                                  capture_output=True, text=True, check=True).stdout.splitlines()

    def test_items_with_a_submenu_have_an_action(self):
        # SwiftBar disables an item it redraws unless the item has an action of its own.
        for recording in (False, True):
            lines = self.menu(recording)
            parents = [line for line, child in zip(lines, lines[1:])
                       if child.startswith("--") and not line.startswith("-")]
            self.assertTrue(parents)
            for line in parents:
                self.assertRegex(line, r"\| .*(bash=|href=|refresh=true)")


if __name__ == "__main__":
    unittest.main()
