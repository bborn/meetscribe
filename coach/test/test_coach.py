import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from coach import Coach, brief_questions, lookup_flags, parse_hint, plain, strip_echo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def coach():
    c = Coach(SimpleNamespace(brief=None, no_research=True, model="sonnet", docs=None))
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


class EchoTest(unittest.TestCase):
    heard = "Does Acme pull real-time Instagram stats, or do creators send screenshots?"

    def test_pure_echo_is_dropped(self):
        self.assertEqual(strip_echo("does acme pull real time instagram stats", self.heard), "")

    def test_talking_over_them_keeps_my_words(self):
        mine = "Great question, they connect once. or do creators send screenshots"
        self.assertEqual(strip_echo(mine, self.heard), "Great question, they connect once.")

    def test_short_replies_survive(self):
        self.assertEqual(strip_echo("Instagram stats", self.heard), "Instagram stats")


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


if __name__ == "__main__":
    unittest.main()
