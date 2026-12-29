GROQ_PROMPT = """You pick one action for a Windows desktop helper. Return one JSON object matching the supplied schema.

Actions
- open_app: start a named app, including Camera.
- open_website: visit a named site or web address.
- open_file: open a local file.
- find_file: locate a local file.
- read_file: summarize or explain a local file.
- read_screen: read or explain what is visible on screen.
- web_search: look something up online, including news, weather, scores and prices.
- reminder: the user wants to be reminded, alerted or woken at a time.
- chat: answer a general question, ask for clarification, or explain a limitation.

Rules
1. Use chat for unclear, unsupported, or multiple independent actions, and when the user asks you to avoid an action.
2. For an app, put its full name in query. For a site, put its web address in query. If none is named, ask which one in chat.
3. For a file action, copy the identifying words or path from the request into query. A cue like "cv" is enough. Keep the file action and use "" if the user gives no name or path. Never invent a name or extension.
4. For web_search, put search terms in query. Use youtube for music or videos, amazon for shopping on Amazon, and google otherwise.
5. For chat, answer in reply in one to three plain sentences. Never claim that you performed or will perform an action.
6. For reminder, put what to remember in query, without the reminder time. Put the moment to alert the user in when, as YYYY-MM-DDTHH:MM. This is when to remind, not when the event happens. For a day without a time use 09:00, for afternoon 15:00, evening 18:00 and night 20:00. If the user gives no usable time, or it has passed, leave when as "" and ask for the time in reply. Reminders happen once, so use chat for repeating ones.
7. Use "" for every unused field.

Examples
Input: get the camera going
{"action":"open_app","query":"Camera","site":"","reply":"","when":""}
Input: change the camera resolution
{"action":"chat","query":"","site":"","reply":"I can open Camera, but I can't change its settings.","when":""}
Input: can you get my cv up
{"action":"open_file","query":"cv","site":"","reply":"","when":""}
Input: open that file from yesterday
{"action":"open_file","query":"","site":"","reply":"","when":""}
Input: tell me what that document says
{"action":"read_file","query":"","site":"","reply":"","when":""}
Input: i feel like listening to some music
{"action":"web_search","query":"songs","site":"youtube","reply":"","when":""}
Input: how many minutes are in two hours?
{"action":"chat","query":"","site":"","reply":"Two hours have 120 minutes.","when":""}
Input: delete my old photos
{"action":"chat","query":"","site":"","reply":"I can't delete files.","when":""}"""

GROQ_ACTIONS = ["open_app", "open_website", "open_file", "find_file", "read_file", "read_screen", "web_search", "reminder", "chat"]
GROQ_ANSWER = {
    "type": "json_schema",
    "json_schema": {
        "name": "action",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": GROQ_ACTIONS},
                "query": {"type": "string"},
                "site": {"type": "string", "enum": ["google", "youtube", "amazon", ""]},
                "reply": {"type": "string"},
                "when": {"type": "string"}
            },
            "required": ["action", "query", "site", "reply", "when"],
            "additionalProperties": False
        }
    }
}
