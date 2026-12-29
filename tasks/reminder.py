from datetime import date, datetime, time, timedelta

from memory.history import add_reminder

REMIND_AT = time(9, 0)

def _clock(when: datetime) -> str:
    return f"{when:%I:%M %p}".lstrip("0").lower()

def friendly_time(when: datetime, now: datetime = None) -> str:
    clock = f"at {_clock(when)}"
    days = (when.date() - (now or datetime.now()).date()).days
    if days == 0:
        return clock
    if days == 1:
        return f"tomorrow {clock}"
    return f"on {when:%a} {when.day} {when:%b %Y} {clock}"

def exact_time(when: datetime, now: datetime = None) -> str:
    days = (when.date() - (now or datetime.now()).date()).days
    return {0: "Today, ", 1: "Tomorrow, "}.get(days, "") + f"{when:%a} {when.day} {when:%b %Y}, {_clock(when)}"

def reminder_times(day: date, now: datetime) -> list[tuple[str, datetime]]:
    choices = []
    for label, days_before in [("1 day before", 1), ("On the day", 0), ("1 week before", 7)]:
        when = datetime.combine(day - timedelta(days=days_before), REMIND_AT)
        if when > now:
            choices.append((f"{label}, {_clock(when)}", when))
    if not choices and day == now.date():
        choices.append(("In 1 hour", now + timedelta(hours=1)))
    return choices

def set_reminder(when: datetime, message: str) -> str:
    add_reminder(message, when)
    return f"Okay, I'll remind you {friendly_time(when)}: {message}"
