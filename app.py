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

# Planning bounds, not predictions of actual stoppages or final buzzer.
# Same-day games only; minimum elapsed regulation time includes 15-minute halftime.
def wall_minutes(value):
    t = datetime.strptime(value.strip().upper(), "%I:%M %p")
    return t.hour * 60 + t.minute

def validate_schedule(items, tipoff):
    wall_minutes(tipoff)
    for e in items:
        validate_event(items, e["title"], e["period"], e["cue"], tipoff, e["id"])

def validate_event(items, title, period, cue, tipoff=None, exclude_id=None):
    if title not in EVENT_RULES:
        raise ValueError("Unknown event.")
    allowed, note = EVENT_RULES[title]
    if period not in allowed:
        raise ValueError(f"{title} cannot be scheduled in {period}.")
    cue = parse_cue(period, cue)
    if tipoff and period not in GAME_PERIODS:
        offset = wall_minutes(cue) - wall_minutes(tipoff)
        if period == "Pregame" and offset >= 0:
            raise ValueError("Pregame events must occur before tipoff (same-day schedule).")
        if period == "Halftime" and offset < 20:
            raise ValueError("Halftime cannot begin before 20 minutes of regulation play.")
        if period == "Postgame" and offset < 55:
            raise ValueError("Postgame cannot begin before 40 minutes of play and 15 minutes of halftime.")
    if title in ("Media Timeout", "Timeout Promotion") and cue == "00:00":
        raise ValueError("00:00 is a period break, not a planned timeout.")
    if title == "Media Timeout" and cue > "05:00":
        raise ValueError("Planned media timeout cues must be at or below 05:00; actual earlier triggers depend on officials.")
    for e in items:
        if e["id"] == exclude_id:
            continue
        if title == "National Anthem" and e["title"] == title:
            raise ValueError("National Anthem can only be scheduled once per game.")
        if e["period"] == period and e["cue"] == cue:
            if e["title"] == title:
                raise ValueError("Identical event already scheduled.")
            if set(STAFF[title].split(", ")) & set(e["staff"].split(", ")):
                raise ValueError(f"Personnel conflict with {e['title']} at {cue}.")
        if period == "Halftime" and e["period"] == "Postgame" and wall_minutes(cue) >= wall_minutes(e["cue"]):
            raise ValueError("Halftime must precede postgame.")
        if period == "Postgame" and e["period"] == "Halftime" and wall_minutes(cue) <= wall_minutes(e["cue"]):
            raise ValueError("Postgame must follow halftime.")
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
    if not isinstance(cue, str):
        raise ValueError("Time must be text.")
    cue = cue.strip()
    if period in ["First Quarter", "Second Quarter", "Third Quarter", "Fourth Quarter", "Overtime"]:
        import re
        if not re.fullmatch(r"[0-9]{1,2}:[0-9]{2}", cue):
            raise ValueError("Game clock must use MM:SS.")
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
def excel_export(items, home, away, tipoff):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.worksheet.page import PageMargins
    validate_schedule(items, tipoff)
    wb = Workbook()
    ws = wb.active
    ws.title = "Game Script"
    ws.sheet_view.showGridLines = False
    def cell(r, c, value, fill=None, bold=False, color="172B3A", size=11):
        x = ws.cell(r, c, str(value))
        x.data_type = "s"  # Never interpret team names as formulas.
        x.font = Font(name="Calibri", size=size, bold=bold, color=color)
        x.alignment = Alignment(vertical="center", wrap_text=True)
        if fill: x.fill = PatternFill("solid", fgColor=fill)
        return x
    def band(r, value, fill, size):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        cell(r, 1, value, fill, True, "FFFFFF", size)
        ws.row_dimensions[r].height = 28
    band(1, "BASKETBALL GAME DAY SCRIPT", "173C35", 18)
    band(2, f"{home} vs. {away}  |  Tipoff: {datetime.strptime(tipoff.strip().upper(), '%I:%M %p').strftime('%I:%M %p')}", "315B51", 12)
    ws.merge_cells("A3:C3")
    cell(3, 1, "Quarter cues = time remaining. All in-game stoppages and halftime/postgame times are provisional.", "E8F0EC")
    ws.row_dimensions[3].height = 32
    ordered = rows(items)
    r = 5
    for period in PERIODS:
        section = [row[2:] for row in ordered if row[1] == period]
        if period == "Overtime" and not section: continue
        band(r, period.upper(), "173C35", 12)
        r += 1
        for c, label in enumerate(("Time", "Event", "Personnel Involved"), 1):
            cell(r, c, label, "DCE9E3", True)
        ws.row_dimensions[r].height = 24
        r += 1
        for i, values in enumerate(section or [["", "No events scheduled.", ""]]):
            for c, value in enumerate(values, 1):
                x = cell(r, c, value, "F1F5F3" if i % 2 == 0 else "FFFFFF")
                x.border = Border(bottom=Side(style="thin", color="D7E1DC"))
            ws.row_dimensions[r].height = 30
            r += 1
        r += 1
    for col, width in (("A", 19), ("B", 37), ("C", 48)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A5"
    ws.print_options.horizontalCentered = True
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "1:3"
    ws.print_area = f"A1:C{r-2}"
    ws.page_margins = PageMargins(left=.3, right=.3, top=.4, bottom=.4, header=.15, footer=.15)
    ws.oddFooter.center.text = "Page &P of &N"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()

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
        try:
            validate_schedule(working, tipoff)
        except ValueError as exc:
            return reject(str(exc))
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
def check_tipoff_change():
    proposed = st.session_state["tipoff_input"]
    try:
        validate_schedule(st.session_state["items"], proposed)
    except ValueError as exc:
        st.session_state["tipoff_input"] = st.session_state["accepted_tipoff"]
        st.session_state.status = f"{REJECTED} Reason: Tipoff change rejected: {exc}"
    else:
        st.session_state["accepted_tipoff"] = proposed
        st.session_state.status = "Tipoff updated."
if "accepted_tipoff" not in st.session_state:
    st.session_state["accepted_tipoff"] = "7:00 PM"
tipoff = c.text_input("Tipoff time", "7:00 PM", key="tipoff_input", on_change=check_tipoff_change)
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
try:
    validate_schedule(st.session_state["items"], tipoff)
    st.download_button("Export Game Script (Excel)", excel_export(st.session_state["items"], home, away, tipoff),
                       "basketball_game_script.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
except ValueError as exc:
    st.warning(f"Cannot export: {exc}")
