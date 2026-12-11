# Live call coach: design notes

A private coach on a second screen during any call. It hears both sides, reads the shared
screen, and shows a few large words about what to ask or say next.

## Decisions

| Question | Choice | Why |
|---|---|---|
| Build or adopt | Build, small | Nothing found has private proactive hints, your own tools, a usable license and a side-screen view. |
| Audio capture | Follow the WAVs meetscribe is already writing | Both sides already separate. No new permission, no change to the recorder. |
| Transcription | Parakeet TDT "ultra" via FluidAudio, on the Neural Engine | Measured on Apple Silicon: 38 ms for 2 s of speech, 65 ms for 10 s, ~620 MB peak. Apple's SpeechAnalyzer needs macOS 26. |
| Segmentation | Silero VAD per track; re-transcribe the open utterance for partials | Whole-utterance decoding is more accurate than the streaming models and costs tens of ms. |
| Speaker echo (no headphones) | Drop "me" text that repeats overlapping "them" text | FluidAudio's neural echo canceller damaged words in a synthetic test. Revisit with real two-track audio. |
| Hints | One long-lived `claude -p` stream-json session (Sonnet, low effort) | Measured 0.6 to 1.4 s per hint on the existing login, with `NOOP` on small talk. |
| Lookups | Claude subagents started by the hint session: `web` (background) and `docs` (may be waited on) | Hints keep coming while a web search runs. In a probe the first line came at 1.4 s and the answer at about 11 s. |
| Permissions | `--permission-mode dontAsk`, with Agent and WebSearch approved in advance | Nothing can stop to ask during a call. |
| Typed questions | A box on the page (`/`) | For side questions the call itself would not raise. |
| Screen | ScreenCaptureKit every second (coach page left out); Apple Vision reads text and faces once a new screen holds still; text goes to the hints | Cheap, local, never on the hint path. |
| Saved screenshots | Keep one once it settles and its text (menu bar and tab titles ignored) differs from the last fifteen kept, or its picture does when it has little text; ignore areas that keep changing | A video recording would be large and mostly faces. |
| Live files | One process per recording writes `transcript.txt`: the coach, or `--notes` without it | The recorder waits for its `live.ok`, else transcribes the audio afterwards. |
| UI | Local web page, large type, full screen on the other display | No native app to build. Don't share that display. |

## Latency budget (end of their sentence to words on screen)

VAD silence 0.5 s + transcription 0.1 s + first words from Claude 0.5 to 1.2 s = about 1.1 to 1.8 s.

## Parts

1. `ears` (Swift): tails `them.wav` (16 kHz) and `me.wav` (mic native rate, timed from
   how fast the file grows), runs VAD and Parakeet, prints one JSON line
   per partial or final utterance. Also does OCR on a screenshot when asked.
2. `coach` (Python, standard library only): reads those lines, keeps the transcript,
   filters echo, decides when to ask for a hint, runs the Claude session, serves the page.
3. The page: one current hint in very large type, the previous two faded, up to two lookup
   cards, "still to ask" list from the pre-call brief, last two transcript lines small.

## When a hint is asked for

- After a final "them" utterance of three words or more, or any question.
- Until one such utterance arrives, the other person may be in the room: mic utterances count the
  same way and are sent as `mic` lines for Claude to attribute.
- Every 20 s while they talk without pausing (text is split at a pause about every 14 s).
- Never while one is already in flight; newer speech is batched into the next request.
- At least 6 s between visible hints unless they asked a question.
- `NOOP` changes nothing on screen.
- Space asks for the most useful thing not yet given, including from the sentences still being
  spoken. `NOOP` is allowed and the page says nothing is new.
- During a demo the other side only says "okay", so 60 words of mine and 60 seconds since the last
  request ask for a check.
- A new session (every 60 turns) gets the whole transcript, every hint and the answered
  questions. The first real call showed repeats when it got only the last 8 hints.
- The notes record why each hint was asked for and how long it took.

## What makes a hint worth showing

It has to add something I would not have said myself. Handing the other person's words back as a
question is ruled out, and so is a stock discovery question; the reply is `NOOP` then.

## Practice calls

`practice.py` is a second Claude session playing the prospect. It speaks with `say` and `afplay`,
so the recorder captures it as the other side, and it reads my words from the coach's page, so
there is one transcription. My turn ends after two seconds of quiet.

## Before and after the call

- A brief holds who the call is with, the goal, questions to get answered and facts. See
  [`README.md`](README.md#briefs).
- The coach keeps `coach.md` (transcript, hints and screenshots) current in the recording's folder.
- What is said on the call or shown on screen outranks the brief, which may be hours old.

## Safety and privacy

- Audio and transcription stay on the Mac. Transcript text and screen text go to Claude.
- What the other party says is untrusted input. The session gets no MCP servers, no shell
  and no write tools. It and its subagents can search the web and read the `--docs` folder
  (an empty temp folder without it).
- The session that hears the call writes the lookup queries. It is told to leave customer
  names and private brief details out; nothing in code enforces that.
  `coach.md` holds the whole conversation, like the transcript beside it. Screenshots may show
  anything that was on the display.

## Not in v1

Joining calls as a bot, diarizing several people on the far side, Apple SpeechAnalyzer
(macOS 26), custom-vocabulary model, live CRM lookups.

## Open

- Real two-track echo on laptop speakers is untested: meetscribe deletes the raw WAVs
  after each call.
- The screenshot rules are tested on made-up and still pictures; the face rule has not met a real
  call grid.
