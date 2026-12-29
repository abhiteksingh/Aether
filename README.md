# DeskBud (Aether)

A Windows desktop companion. An animated character called Aether sits on your desktop, reads what you show it,
sets reminders, and finds or opens things for you.

Its main job is finding the dates in a snip or a file and turning them into reminders.

## What it does

| Ask for | Example |
| --- | --- |
| Read part of the screen | Press **Alt + Shift + S** and select an area. Then **Copy text** or **Summarize** |
| Open Aether's panel | Click Aether, or press **Alt + Shift + Q** |
| Read a file | Drop it on Aether, or type `summarize report.pdf` and click **Summarize** (PDF, DOCX, TXT or picture) |
| See or cancel reminders | Click Aether. Coming reminders are under **Coming up** |
| Remember a date | Click **Remind me** beside a date Aether found |
| Ask about what you showed | Type in the box on the summary card |
| Set a reminder | `remind me tomorrow at 5 pm to pay the fees`, or your own words. Check the day and time, then click **Save** |
| Find a file | `find report.pdf`, then click **Open** beside the right one |
| Open an app, website, file or folder | `open notepad`, `open github.com`, `open report.pdf`, `open downloads`. Said any other way, such as `please open notepad`, it shows an **Open** button |
| Search the web | `search youtube for python tutorial`, then click **Search** |
| Ask a question | `what is the capital of France?` |

Reminders are saved, and any you miss while Aether is closed show at the next start. To have Aether always running, turn on
**Start Aether when Windows starts** in Settings (installed app only).

## How it works

1. You type a command.
2. "Open" with a real name, and small talk such as "hi", are handled on your PC without the internet.
3. Anything else goes to Groq, which answers or picks one of the tasks above. Nothing it picks opens by itself: you get a button.
4. Reading files, searching and waiting for answers run in background threads.

| Folder | What is in it |
| --- | --- |
| `main.py` | Startup, and the code that connects everything |
| `brain/` | The few basic commands and Groq |
| `tasks/` | One file per action |
| `ui/` | The character, panel, settings and screen snip |
| `memory/` | The SQLite database |
| `utils/` | Settings, shortcuts, text recognition, encryption and fullscreen detection |

## Privacy

- Your Groq key and the words in your reminders and history are encrypted with Windows DPAPI and stored on your PC. Dates and
  the type of each request are not encrypted.
- Files and snips are read on your PC, using the text recognition built into Windows for pictures. Only the text is
  sent to Groq, and a file's text is sent as soon as you drop it.
- What you type goes to Groq too, unless it is one of the few basics. That includes a file name you type, but Aether never sends
  the list of files or apps on your PC.
- Google, YouTube or Amazon gets a search only when you click **Search**.
- A snip stays on your PC until you click **Summarize**. **Copy text** sends nothing.
- The shortcuts use a Windows feature that tells Aether only about those two. It never sees anything else you type.

## Run it

You need Windows 10 or 11, Python 3.13 and a free [Groq](https://console.groq.com/) key.

```
python -m pip install -r requirements.txt
python main.py
```

Click Aether, open Settings and paste your Groq key under **API key**. To run the tests: `python -m unittest discover tests`.

## License

MIT. See `LICENSE`.
