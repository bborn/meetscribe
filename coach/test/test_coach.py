import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from coach import brief_questions, lookup_flags, parse_hint, plain, strip_echo  # noqa: E402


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
