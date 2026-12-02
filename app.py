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
        raise ValueError("Unknown event. See the Event Word Bank.")
    allowed, note = EVENT_RULES[title]
    if period not in allowed:
        raise ValueError(f"{title} cannot be scheduled in {period}. Allowed: {', '.join(allowed)}.")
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
        return items, rows(items), "Event ID not found."
    try:
        cue = validate_event(items, match["title"], period, cue, tipoff, event_id)
    except ValueError as exc:
        return items, rows(items), f"Rejected: {exc}"
    match.update(period=period, cue=cue)
    return items, rows(items), f"Updated event {event_id}."

def parse_cue(period, cue):
    cue = cue.strip()
    if period in ["First Quarter", "Second Quarter", "Third Quarter", "Fourth Quarter", "Overtime"]:
        a,b = map(int, cue.split(":"))
        limit = 5 if period=="Overtime" else 10
        if not (0<=a<=limit and 0<=b<60 and (a<limit or b==0)):
            raise ValueError(f"Use a game clock from {limit:02d}:00 to 00:00 remaining")
        return f"{a:02d}:{b:02d}"
    return datetime.strptime(cue.upper(), "%I:%M %p").strftime("%I:%M %p")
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
    return new,rows(new),"Removed." if len(new)!=len(items) else "ID not found."
def export(items, home, away, tipoff):
    try: tipoff=datetime.strptime(tipoff.strip().upper(),"%I:%M %p").strftime("%I:%M %p")
    except ValueError: return None,"Tipoff should look like 7:00 PM."
    path=os.path.join(tempfile.gettempdir(),"basketball_game_script.csv")
    with open(path,"w",newline="",encoding="utf-8") as f:
        writer=csv.writer(f)
        writer.writerow(["Home",home,"Visitor",away,"Tipoff",tipoff])
        writer.writerow(["ID","Period","Cue","Event","Personnel"])
        writer.writerows(rows(items or []))
    return path,"Export ready."

TOOLS=[{"type":"function","name":"schedule_event",
        "description":"Schedule an event occurrence, subject to event restrictions. For quarters use game-clock MM:SS remaining, not wall-clock time.",
        "strict":True,"parameters":{"type":"object","properties":{
            "title":{"type":"string","enum":LIBRARY},
            "period":{"type":"string","enum":PERIODS},
            "cue":{"type":"string","description":"Quarter: MM:SS remaining; pregame/halftime/postgame: h:mm AM/PM"}},
            "required":["title","period","cue"],"additionalProperties":False}},
       {"type":"function","name":"remove_event",
        "description":"Remove an existing event by its exact ID.",
        "strict":True,"parameters":{"type":"object","properties":{"event_id":{"type":"string"}},
        "required":["event_id"],"additionalProperties":False}},
       {"type":"function","name":"change_event",
        "description":"Change the period or cue for an existing event by exact ID.",
        "strict":True,"parameters":{"type":"object","properties":{
            "event_id":{"type":"string"},"period":{"type":"string","enum":PERIODS},
            "cue":{"type":"string"}},"required":["event_id","period","cue"],"additionalProperties":False}}]
TOOLS.append({"type":"function","name":"ask_followup","description":"Ask for required clarification or confirmation before making an unresolved scheduling change.","strict":True,"parameters":{"type":"object","properties":{"question":{"type":"string"}},"required":["question"],"additionalProperties":False}})

def ai_request(items, request, tipoff, pending=None):
    items=list(items or [])
    if not request.strip(): return items,rows(items),"Enter a request.", pending
    key=os.getenv("OPENAI_API_KEY")
    if not key: return items,rows(items),"Scheduling service is not connected. Configure OPENAI_API_KEY before starting the application.", pending
    try:
        from openai import OpenAI
        client=OpenAI(api_key=key)
        history=[{"role":"user","content":json.dumps({"tipoff":tipoff,"events":items,"request":request,"pending_conversation":pending})}]
        notes=[]
        final_text=""
        followup=None
        completed=False
        for _ in range(5):
            result=client.responses.create(model="gpt-4.1-mini",tools=TOOLS,
                instructions=("You are a basketball game operations scheduling assistant. "
                 "Basketball quarters have 10:00 game-clock time remaining at their start. "
                 "For '5 minutes into first quarter' use First Quarter, 05:00 remaining. "
                 "Never infer actual wall-clock time from game clock. "
                 "For halftime, postgame or pregame ask for explicit real time unless given. "
                 "Use tool calls to change the schedule; never claim success without tool result. "
                 "For changes/removals of duplicate events, require an ID. "
                 "Do not invent unsupported event types. Recognize synonyms such as starting five or starting lineup introductions as Starting Lineups. "
                 "Do not silently move rejected events to another period; explain the rejection and ask for confirmation. "
                 "For in-game sponsor recognition and promotions, treat cues as planned stoppages, not live play. "
                 "The pending conversation contains previous user requests and actual tool outcomes. Resolve only unfinished actions; never repeat successful actions. A yes confirms only an explicit proposal; ask for any missing time. A no or cancel abandons the pending action. A new unrelated request replaces the pending action. "
                 "When more user input is required, call ask_followup with a specific question and do not make the unconfirmed change. Otherwise finish without asking optional questions. After a successful correction, do not ask whether the user wants more events or confirmation of an already completed action. Ask only for genuinely missing information. If a follow-up is needed, use ask_followup, not a question in plain text. "
                 "Allowed event periods and conditions: " + json.dumps(EVENT_RULES)),
                input=history)
            history.extend(result.output)
            calls=[x for x in result.output if x.type=="function_call"]
            if not calls:
                completed=True
                if result.output_text: final_text = result.output_text
                break
            for call in calls:
                args=json.loads(call.arguments)
                if call.name=="ask_followup":
                    followup=args["question"]
                    message=followup
                elif call.name=="schedule_event":
                    items,_,message=add(items,args["title"],args["period"],args["cue"],tipoff)
                elif call.name=="remove_event":
                    items,_,message=delete(items,args["event_id"])
                elif call.name=="change_event":
                    items,_,message=change(items,args["event_id"],args["period"],args["cue"],tipoff)
                else: message="Unknown tool."
                if call.name != "ask_followup":
                    notes.append(message)
                history.append({"type":"function_call_output","call_id":call.call_id,
                                "output":json.dumps({"result":message})})
            if followup:
                break
        if not completed and not followup:
            followup="The request was not fully resolved. What would you like to do next?"
        context = {"previous":pending,"request":request,"outcomes":notes,"question":followup} if followup else None
        return items,rows(items),"\n".join(notes) or ("" if followup else final_text or "No change."),context
    except Exception as exc:
        return items,rows(items),"Could not process your request. Check the API configuration and billing.",pending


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
    st.markdown("""- Schedule the National Anthem at 6:50 PM during pregame.
- Add Sponsor Recognition with 05:00 remaining in the first quarter.
- Move event ID abc123 to 04:00 remaining in the second quarter.
- Remove event ID abc123.

For quarters, use game-clock time remaining. For pregame, halftime and postgame, use real time.""")
if "pending" not in st.session_state:
    st.session_state.pending = None
pending = st.session_state.pending
if st.session_state.status:
    st.text(st.session_state.status)
if pending:
    st.info(pending["question"])
with st.form("instructions", clear_on_submit=True):
    request = st.text_area(
        "Your response" if pending else "Your instructions",
        placeholder="Answer the question or enter a corrected instruction." if pending else "Describe the next event...",
        height=150,
    )
    submitted = st.form_submit_button("Update Game Script", type="primary")
if pending and st.button("Cancel and return to new events"):
    st.session_state.pending = None
    st.session_state.status = "Pending request cancelled. Existing events are unchanged."
    st.rerun()
if submitted:
    if pending and request.strip().lower().rstrip(".! ") in {"no", "cancel", "never mind", "nevermind", "no thanks", "no thank you"}:
        st.session_state.pending = None
        st.session_state.status = "Pending request cancelled. Existing events are unchanged."
    else:
        with st.spinner("Updating game script..."):
            st.session_state["items"], _, st.session_state.status, st.session_state.pending = ai_request(st.session_state["items"], request, tipoff, pending)
    st.rerun()
st.subheader("Game Script")
headers = ["ID", "Period", "Time / Game clock", "Event", "Personnel"]
records = [dict(zip(headers, row)) for row in rows(st.session_state["items"])]
if records:
    st.dataframe(records, hide_index=True, use_container_width=True)
else:
    st.info("Your game script is empty. Enter an instruction to get started.")
try:
    formatted = datetime.strptime(tipoff.strip().upper(), "%I:%M %p").strftime("%I:%M %p")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Home", home, "Visitor", away, "Tipoff", formatted])
    writer.writerow(["ID", "Period", "Cue", "Event", "Personnel"])
    writer.writerows(rows(st.session_state["items"]))
    st.download_button("Export Game Script (CSV)", buffer.getvalue(), "basketball_game_script.csv", "text/csv")
except ValueError:
    st.warning("Tipoff should look like 7:00 PM to export the script.")
