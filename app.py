"""Simple basketball game-day scheduling website.
Run: pip install -r requirements.txt && streamlit run app.py
Set OPENAI_API_KEY in environment to enable AI requests.
"""
import os, json, uuid, csv, tempfile
from datetime import datetime, timedelta
import streamlit as st
import io

LIBRARY = ["National Anthem", "Team Entrance", "Starting Lineups", "Sponsor Recognition",
           "Media Timeout", "Timeout Promotion", "Halftime Performance", "Postgame Recognition"]
PERIODS = ["Pregame", "First Quarter", "Second Quarter", "Halftime",
           "Third Quarter", "Fourth Quarter", "Overtime", "Postgame"]
STAFF = {"National Anthem":"PA Announcer, Audio Operator",
         "Team Entrance":"PA Announcer, DJ",
         "Starting Lineups":"PA Announcer, DJ",
         "Sponsor Recognition":"PA Announcer, Video Operator",
         "Media Timeout":"Game Operations Director",
         "Timeout Promotion":"PA Announcer, DJ",
         "Halftime Performance":"Game Operations Director, DJ",
         "Postgame Recognition":"PA Announcer"}
QUARTERS = ("First Quarter", "Second Quarter", "Third Quarter", "Fourth Quarter")
GAME_PERIODS = QUARTERS + ("Overtime",)
EVENT_RULES = {
    "National Anthem": (("Pregame",), "Once per game"),
    "Team Entrance": (("Pregame",), "Before tipoff"),
    "Starting Lineups": (("Pregame",), "Before tipoff"),
    "Sponsor Recognition": (tuple(PERIODS), "During stoppages if in-game"),
    "Media Timeout": (QUARTERS, "Designated media stoppages only"),
    "Timeout Promotion": (GAME_PERIODS, "During a timeout only"),
    "Halftime Performance": (("Halftime",), "Halftime only"),
    "Postgame Recognition": (("Postgame",), "After the final buzzer"),
}

def validate_event(items, title, period, cue, tipoff=None, exclude_id=None):
    if title not in EVENT_RULES:
        raise ValueError("Unknown event.")
    allowed, note = EVENT_RULES[title]
    if period not in allowed:
        raise ValueError(f"{title} cannot be scheduled in {period}.")
    cue = parse_cue(period, cue)
    if period == "Pregame" and tipoff:
        start = datetime.strptime(tipoff.strip().upper(), "%I:%M %p").time()
        if datetime.strptime(cue, "%I:%M %p").time() >= start:
            raise ValueError("Pregame events must occur before tipoff (same-day schedule).")
    if title == "National Anthem" and any(e["title"] == title and e["id"] != exclude_id for e in items):
        raise ValueError("National Anthem can only be scheduled once per game.")
    return cue

def change(items, event_id, period, cue, tipoff=None):
    items = [dict(e) for e in (items or [])]
    match = next((e for e in items if e["id"] == event_id), None)
    if not match:
        return items, rows(items), "Event not found."
    try:
        cue = validate_event(items, match["title"], period, cue, tipoff, event_id)
    except ValueError as exc:
        return items, rows(items), f"Rejected: {exc}"
    match.update(period=period, cue=cue)
    return items, rows(items), f"Updated event: {match['title']} ({period}, {cue})."

def parse_cue(period, cue):
    cue = cue.strip()
    if period in ["First Quarter", "Second Quarter", "Third Quarter", "Fourth Quarter", "Overtime"]:
        a,b = map(int, cue.split(":"))
        limit = 5 if period=="Overtime" else 10
        if not (0<=a<=limit and 0<=b<60 and (a<limit or b==0)):
            raise ValueError(f"Game clock is outside the permitted range of {limit:02d}:00 to 00:00 remaining")
        return f"{a:02d}:{b:02d}"
    try:
        return datetime.strptime(cue.upper(), "%I:%M %p").strftime("%I:%M %p")
    except ValueError:
        raise ValueError("Invalid wall-clock time or missing AM/PM.") from None
def rows(items):
    def key(e):
        period = PERIODS.index(e["period"])
        if e["period"] in PERIODS[1:3]+PERIODS[4:7]:
            a,b=map(int,e["cue"].split(":"))
            return (period,-(a*60+b))
        return (period,datetime.strptime(e["cue"], "%I:%M %p").time())
    return [[e["id"],e["period"],e["cue"],e["title"],e["staff"]] for e in sorted(items,key=key)]
def add(items, title, period, cue, tipoff=None):
    items=list(items or [])
    if title not in LIBRARY: return items,rows(items),"Unknown event."
    try: cue=validate_event(items,title,period,cue,tipoff)
    except ValueError as exc: return items,rows(items),f"Rejected: {exc}"
    item={"id":uuid.uuid4().hex[:6],"title":title,"period":period,"cue":cue,"staff":STAFF[title]}
    items.append(item)
    return items,rows(items),f"Added {title} ({period}, {cue})."
def delete(items, event_id):
    items=list(items or [])
    new=[e for e in items if e["id"]!=event_id.strip()]
    return new,rows(new),"Removed." if len(new)!=len(items) else "Event not found."
def export(items, home, away, tipoff):
    try: tipoff=datetime.strptime(tipoff.strip().upper(),"%I:%M %p").strftime("%I:%M %p")
    except ValueError: return None,"Tipoff should look like 7:00 PM."
    path=os.path.join(tempfile.gettempdir(),"basketball_game_script.csv")
    with open(path,"w",newline="",encoding="utf-8") as f:
        writer=csv.writer(f)
        writer.writerow(["Home",home,"Visitor",away,"Tipoff",tipoff])
        writer.writerow(["Period","Cue","Event","Personnel"])
        writer.writerows(row[1:] for row in rows(items or []))
    return path,"Export ready."

TOOLS=[{"type":"function","name":"schedule_event",
        "description":"Schedule an event occurrence, subject to event restrictions. For quarters use game-clock MM:SS remaining, not wall-clock time.",
        "strict":True,"parameters":{"type":"object","properties":{
            "title":{"type":"string","enum":LIBRARY},
            "period":{"type":"string","enum":PERIODS},
            "cue":{"type":"string","description":"Quarter: MM:SS remaining; pregame/halftime/postgame: h:mm AM/PM"}},
            "required":["title","period","cue"],"additionalProperties":False}},
       {"type":"function","name":"remove_event",
        "description":"Remove an existing event using its internal ID resolved from the user’s event name, period and time.",
        "strict":True,"parameters":{"type":"object","properties":{"event_id":{"type":"string"}},
        "required":["event_id"],"additionalProperties":False}},
       {"type":"function","name":"change_event",
        "description":"Change an existing event using its internal ID resolved from the user’s event name, period and time.",
        "strict":True,"parameters":{"type":"object","properties":{
            "event_id":{"type":"string"},"period":{"type":"string","enum":PERIODS},
            "cue":{"type":"string"}},"required":["event_id","period","cue"],"additionalProperties":False}}]
TOOLS.append({"type":"function","name":"reject_request","description":"Reject an invalid, incomplete, ambiguous or unsupported request without correcting it.","strict":True,"parameters":{"type":"object","properties":{"reason":{"type":"string","enum":["Invalid event period","Invalid time","Missing required information","Ambiguous instruction","Unsupported event or instruction","Event not found","Conflicting instructions"]}},"required":["reason"],"additionalProperties":False}})

REJECTED = "Invalid entry. Please try again."

def ai_request(items, request, tipoff):
    original = [dict(e) for e in (items or [])]
    def reject(reason="Invalid or incomplete instruction."):
        return original, rows(original), f"{REJECTED} Reason: {reason}"
    if not request.strip():
        return reject("No instruction entered.")
    try:
        datetime.strptime(tipoff.strip().upper(), "%I:%M %p")
    except ValueError:
        return reject("Invalid tipoff time.")
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return original, rows(original), "Scheduling service is not connected."
    try:
        from openai import OpenAI
        client = OpenAI(api_key=key)
        result = client.responses.create(model="gpt-4.1-mini", tools=TOOLS,
            tool_choice="required",
            instructions=("Translate the user's explicit scheduling instructions into tool calls. "
                "Reject the entire request if any part is invalid, incomplete, ambiguous or unsupported. "
                "Never ask questions, offer suggestions, infer missing details, repair invalid times, "
                "or substitute a different period or event. Use reject_request instead. "
                "Preserve the requested period and time exactly, except for formatting and explicit "
                "elapsed-to-remaining game clock conversion. Quarters are 10 minutes; overtime is 5. "
                "Pregame, halftime and postgame require explicit wall-clock time with AM/PM. "
                "Pregame must be before tipoff on the same day. For changes and removals, resolve the user’s event name and any supplied original period and cue against the existing events. A unique event name is sufficient. If multiple events match or supplied details do not match, reject. Never require the user to supply an internal ID. Never guess which event to change. "
                "Recognize starting five and starting lineup introductions as Starting Lineups. "
                "All requested operations must be included in this single response. "
                "Allowed rules: " + json.dumps(EVENT_RULES)),
            input=[{"role":"user","content":json.dumps({"tipoff":tipoff,"events":original,"request":request})}])
        calls = [x for x in result.output if x.type == "function_call"]
        if not calls:
            return reject()
        for call in calls:
            if call.name == "reject_request":
                reason = json.loads(call.arguments).get("reason")
                allowed_reasons = TOOLS[-1]["parameters"]["properties"]["reason"]["enum"]
                return reject(reason if reason in allowed_reasons else "Invalid instruction.")
        working = [dict(e) for e in original]
        notes = []
        for call in calls:
            args = json.loads(call.arguments)
            if call.name == "schedule_event":
                working, _, message = add(working, args["title"], args["period"], args["cue"], tipoff)
                valid = message.startswith("Added ")
            elif call.name == "change_event":
                working, _, message = change(working, args["event_id"], args["period"], args["cue"], tipoff)
                valid = message.startswith("Updated event:")
            elif call.name == "remove_event":
                working, _, message = delete(working, args["event_id"])
                valid = message == "Removed."
            else:
                return reject()
            if not valid:
                return reject(message.removeprefix("Rejected: "))
            notes.append(message)
        return working, rows(working), "\n".join(notes)
    except Exception:
        return original, rows(original), "Could not process your request. Please try again."


st.set_page_config(page_title="Basketball Game Day Scheduler", page_icon="🏀", layout="wide")
st.title("🏀 Basketball Game Day Scheduler")
with st.sidebar:
    st.header("Event Word Bank")
    st.caption("Recognized events and scheduling restrictions")
    for title, (allowed, note) in EVENT_RULES.items():
        st.markdown(f"**{title}**")
        label = "All game periods" if allowed == tuple(PERIODS) else ", ".join(allowed)
        st.caption(f"Allowed: {label}. {note}.")
    st.divider()
    st.caption("In-game cues are planned stoppages; confirm actual stoppages with game officials.")
st.write("Set your tipoff time, then describe the changes you want to make.")
if "items" not in st.session_state:
    st.session_state["items"] = []
if "status" not in st.session_state:
    st.session_state.status = ""
a,b,c = st.columns(3)
home = a.text_input("Home team", "Home")
away = b.text_input("Visiting team", "Visitors")
tipoff = c.text_input("Tipoff time", "7:00 PM")
with st.expander("Available events, game periods and example instructions", expanded=True):
    st.write("See the Event Word Bank in the sidebar for permitted events and periods.")
    st.write("**Game periods:** " + " · ".join(PERIODS))
    st.markdown("""### Examples
- Schedule the National Anthem at 6:50 PM during pregame.
- Schedule Starting Lineups during pregame at 6:55 PM.
- Add Sponsor Recognition with 05:00 remaining in the first quarter.
- Move the National Anthem from 6:50 PM to 6:45 PM.
- Remove the Halftime Performance scheduled at 7:45 PM.

For quarters, use game-clock time remaining. For pregame, halftime and postgame, use real time.""")
st.session_state.pop("pending", None)
if st.session_state.status:
    if st.session_state.status.startswith((REJECTED, "Could not", "Scheduling service")):
        st.error(st.session_state.status)
    else:
        st.success(st.session_state.status)
with st.form("instructions", clear_on_submit=True):
    request = st.text_area("Your instructions", placeholder="Describe the next event...", height=150)
    submitted = st.form_submit_button("Update Game Script", type="primary")
if submitted:
    with st.spinner("Updating game script..."):
        st.session_state["items"], _, st.session_state.status = ai_request(st.session_state["items"], request, tipoff)
    st.rerun()
st.subheader("Game Script")
headers = ["Period", "Time / Game clock", "Event", "Personnel"]
records = [dict(zip(headers, row[1:])) for row in rows(st.session_state["items"])]
if records:
    st.dataframe(records, hide_index=True, use_container_width=True)
else:
    st.info("Your game script is empty. Enter an instruction to get started.")
ordered = rows(st.session_state["items"])
headers = ["Time", "Event", "Personnel Involved"]
try:
    formatted = datetime.strptime(tipoff.strip().upper(), "%I:%M %p").strftime("%I:%M %p")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([f"{home} vs. {away}", "Tipoff", formatted])
    for period in PERIODS:
        section = [row[2:] for row in ordered if row[1] == period]
        if period == "Overtime" and not section:
            continue
        writer.writerow([])
        writer.writerow([period.upper()])
        writer.writerow(headers)
        writer.writerows(section)
        if not section:
            writer.writerow(["", "No events scheduled.", ""])
    st.download_button("Export Game Script (CSV)", buffer.getvalue(), "basketball_game_script.csv", "text/csv")
except ValueError:
    st.warning("Tipoff should look like 7:00 PM to export the script.")
