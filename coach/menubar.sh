#!/bin/zsh
# The coach's menu bar items and the commands behind them.
#   menubar.sh menu            print the SwiftBar lines
#   menubar.sh start [brief]   start recording (if needed) and the coach
#   menubar.sh notes           live transcript and screenshots of the current recording, no hints
#   menubar.sh new [name]      create a brief and open it
#   menubar.sh practice [brief] rehearse against a pretend prospect who talks back
#   menubar.sh quit            quit the coach; the recording carries on
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH:/usr/bin:/bin:/usr/sbin"
ROOT="${0:A:h}"
SELF="${0:A}"
config="${COACH_CONFIG:-$HOME/.config/meetscribe/config}"
[[ -f "$config" ]] && { set -a; source "$config"; set +a }
STATE="${COACH_STATE:-$HOME/.local/state/meetscribe}"
PREFIX="${COACH_STATE_PREFIX:-}"
MS="${COACH_MEETSCRIBE:-$(command -v meetscribe || echo "$HOME/.local/bin/meetscribe")}"
BRIEFS="${COACH_BRIEFS:-${MEETSCRIBE_OUTDIR:-$HOME/Desktop/meet-recordings}/briefs}"
DOCS="${COACH_DOCS:-}"
URL="http://127.0.0.1:8765"

recording() { [[ -f "$STATE/${PREFIX}pid" ]] && kill -0 "$(<"$STATE/${PREFIX}pid")" 2>/dev/null }
# The pid check also reads the command line, so a reused pid is never mistaken for the coach.
ours() { [[ -f "$1" ]] && ps -p "$(<"$1")" -o command= 2>/dev/null | grep -q coach.py }
coaching() { ours "$STATE/coach_pid" }
# Ends a process of ours and waits for it, so two never write the same files.
stop_ours() {
  ours "$1" && kill "$(<"$1")" && for i in {1..50}; do ours "$1" || break; sleep 0.1; done
  rm -f "$1"
}

setopt extendedglob
case "$1" in
  menu)
    echo "---"
    if coaching; then
      echo "🎧  Open coach | bash=open param1=$URL terminal=false"
      echo "Quit coach | bash='$SELF' param1=quit terminal=false refresh=true"
      exit
    fi
    # A parent item needs an action of its own (refresh=true does nothing else),
    # or SwiftBar disables it when it redraws the line in an existing menu.
    label="Start recording with coach"
    recording && label="Turn on coach"
    echo "🎧  $label | refresh=true"
    echo "--No brief | bash='$SELF' param1=start terminal=false refresh=true"
    briefs=("$BRIEFS"/*.md(N.om))  # newest first
    for brief in ${briefs[1,8]}; do
      echo "--${brief:t:r} | bash='$SELF' param1=start param2=\"$brief\" terminal=false refresh=true"
    done
    echo "-----"
    echo "--New brief… | bash='$SELF' param1=new terminal=false refresh=true"
    (( $#briefs )) && echo "--Open briefs folder | bash=open param1=\"$BRIEFS\" terminal=false"
    if ! recording; then
      echo "🎭  Practice call | refresh=true"
      echo "--No brief | bash='$SELF' param1=practice terminal=false refresh=true"
      for brief in ${briefs[1,8]}; do
        echo "--${brief:t:r} | bash='$SELF' param1=practice param2=\"$brief\" terminal=false refresh=true"
      done
    fi
    ;;
  start)
    mkdir -p "$STATE"
    coaching && { open "$URL"; exit; }
    recording || MEETSCRIBE_NO_NOTES=1 "$MS" start || exit 1
    stop_ours "$STATE/notes_pid"  # the coach writes the transcript itself, from the beginning
    args=(--once)
    [[ -n "$2" ]] && args+=(--brief "$2")
    [[ -n "$DOCS" && -d "$DOCS" ]] && args+=(--docs "$DOCS")
    [[ -n "$COACH_ARGS" ]] && args+=(${=COACH_ARGS})
    nohup "$ROOT/coach" $args >> "$STATE/coach.log" 2>&1 &
    echo $! > "$STATE/coach_pid"
    ;;
  practice)
    # Never over a live recording: the pretend prospect would talk into a real call.
    recording && { echo "already recording; stop that first"; exit 1; }
    "$SELF" start "$2" || exit 1
    # Marks the recording, so nobody later takes it for a real call.
    print -r -- "Practice call with a pretend prospect. No real person was on the other end." \
      > "$(<"$STATE/${PREFIX}dir")/PRACTICE.txt"
    args=()
    [[ -n "$2" ]] && args=(--brief "$2")
    nohup python3 "$ROOT/practice.py" $args >> "$STATE/practice.log" 2>&1 &
    ;;
  notes)
    mkdir -p "$STATE"
    coaching && exit
    stop_ours "$STATE/notes_pid"
    args=(--notes)
    [[ -n "$COACH_ARGS" ]] && args+=(${=COACH_ARGS})
    nohup "$ROOT/coach" $args >> "$STATE/coach.log" 2>&1 &
    echo $! > "$STATE/notes_pid"
    ;;
  new)
    name="$2"
    [[ -n "$name" ]] || name="$(osascript -e 'text returned of (display dialog "Who is the call with?" default answer "" with title "New brief")' 2>/dev/null)"
    name="${name//[\/\|\"]/-}"      # these would break the file name or the menu line
    name="${name##[.[:space:]]#}"
    [[ -n "${name//[[:space:]]/}" ]] || exit 0  # cancelled
    mkdir -p "$BRIEFS"
    brief="$BRIEFS/$name.md"
    [[ -e "$brief" ]] || { print -r -- "# $name"; tail -n +2 "$ROOT/brief-template.md" } > "$brief"
    ${=COACH_EDITOR:-open -t} "$brief"
    ;;
  quit)
    stop_ours "$STATE/coach_pid"
    recording && "$SELF" notes  # the transcript carries on
    ;;
  *) echo "usage: menubar.sh {menu|start [brief]|notes|practice [brief]|new [name]|quit}"; exit 1 ;;
esac
